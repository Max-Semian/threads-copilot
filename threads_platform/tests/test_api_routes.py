import re
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import leads, prospects
from db.database import get_db
from models.base import Base
from models.lead import Lead, LeadSource, LeadStatus
from models.outreach import OutreachAttempt
from models.prospect import Prospect

APP_DIR = Path(__file__).resolve().parents[1]
NGINX_CONF = APP_DIR.parent / "nginx-frontend.conf"


class ApiRoutesTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        self.addCleanup(engine.dispose)
        # Only these tables: others use Postgres-only column types.
        Base.metadata.create_all(
            engine, tables=[m.__table__ for m in (Lead, Prospect, OutreachAttempt)]
        )
        Session = sessionmaker(bind=engine)

        def override_get_db():
            with Session() as db:
                yield db

        app = FastAPI()
        app.include_router(leads.router)
        app.include_router(prospects.router)
        app.dependency_overrides[get_db] = override_get_db
        # Server errors must show up as 500 responses, as in production.
        self.client = TestClient(app, raise_server_exceptions=False)

        with Session() as db:
            lead = Lead(source=LeadSource.MANUAL, username="alice", trigger_text="need help")
            prospect = Prospect(
                threads_user_id="u1", username="bob",
                trigger_keyword="shopify", trigger_post_id="p1",
            )
            db.add_all([lead, prospect])
            db.commit()
            self.lead_id, self.prospect_id = lead.id, prospect.id

    def test_list_leads_returns_lead_fields(self):
        response = self.client.get("/leads/")
        self.assertEqual(response.status_code, 200)
        [lead] = response.json()
        self.assertEqual(lead["id"], self.lead_id)
        self.assertEqual(lead["source"], "manual")
        self.assertEqual(lead["status"], "new")
        self.assertEqual(lead["username"], "alice")
        self.assertEqual(lead["trigger_text"], "need help")
        self.assertTrue(lead["created_at"])
        self.assertEqual(set(lead), {c.name for c in Lead.__table__.columns})

    def test_list_leads_status_filter(self):
        matching = self.client.get("/leads/", params={"status": LeadStatus.NEW.value})
        self.assertEqual(matching.status_code, 200)
        self.assertEqual([l["id"] for l in matching.json()], [self.lead_id])
        other = self.client.get("/leads/", params={"status": LeadStatus.LOST.value})
        self.assertEqual(other.status_code, 200)
        self.assertEqual(other.json(), [])

    def test_export_prospects_csv(self):
        response = self.client.get("/prospects/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/csv"))
        self.assertIn(f"{self.prospect_id},bob,", response.text)

    def test_get_prospect(self):
        response = self.client.get(f"/prospects/{self.prospect_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["prospect"]["username"], "bob")

    def test_get_missing_prospect(self):
        self.assertEqual(self.client.get("/prospects/999999").status_code, 404)


class NginxProxyTest(unittest.TestCase):
    @unittest.skipUnless(NGINX_CONF.is_file(), "nginx config is not part of this build")
    def test_every_router_prefix_is_proxied(self):
        match = re.search(r"location\s+~\s+(\^/\([^)]*\))", NGINX_CONF.read_text())
        self.assertIsNotNone(match, "API proxy location not found")
        proxy = re.compile(match.group(1))

        prefixes = [
            prefix
            for path in sorted((APP_DIR / "api").glob("*.py"))
            for prefix in re.findall(r'APIRouter\(prefix="(/[^"]+)"', path.read_text(encoding="utf-8"))
        ]
        self.assertTrue(prefixes)
        self.assertEqual([p for p in prefixes if not proxy.match(p)], [])


if __name__ == "__main__":
    unittest.main()
