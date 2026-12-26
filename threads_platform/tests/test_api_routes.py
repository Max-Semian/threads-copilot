import asyncio
import functools
import re
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import leads, outreach, prospects
from config import settings
from db.database import get_db
from models.base import Base
from models.lead import Lead, LeadSource, LeadStatus
from models.outreach import OutreachAttempt, OutreachStatus
from models.prospect import Prospect, ProspectStatus
from services.threads_client import ThreadsClient
from services.token_manager import TokenManager

APP_DIR = Path(__file__).resolve().parents[1]
NGINX_CONF = APP_DIR.parent / "nginx-frontend.conf"
FAKE_TOKEN = "fake-secret-token"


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
        Session = self.Session = sessionmaker(bind=engine)

        def override_get_db():
            with Session() as db:
                yield db

        app = FastAPI()
        app.include_router(leads.router)
        app.include_router(prospects.router)
        app.include_router(outreach.router)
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

    def mock_meta(self, responses):
        """Serve Meta calls from {path: (status, json)}; return the list of calls."""
        calls, unexpected = [], []

        def handler(request):
            url = request.url
            if url.host != "graph.threads.net" or url.path not in responses:
                unexpected.append(f"{request.method} {url.host}{url.path}")
                return httpx.Response(599)
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            calls.append((request.method, url.path, form))
            status, payload = responses[url.path]
            return httpx.Response(status, json=payload)

        client_class = functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
        for patcher in (
            mock.patch("services.threads_client.httpx.AsyncClient", client_class),
            mock.patch.object(settings, "threads_user_id", "42"),
            mock.patch.object(TokenManager, "check_and_refresh", return_value=FAKE_TOKEN),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # The endpoint swallows exceptions, so unmocked URLs are checked afterwards.
        self.addCleanup(lambda: self.assertEqual(unexpected, []))
        return calls

    def send_reply(self):
        return self.client.post(
            "/outreach/send", json={"prospect_id": self.prospect_id, "reply_text": "Hi there"}
        )

    def test_send_reply(self):
        calls = self.mock_meta({
            "/v1.0/42/threads": (200, {"id": "container-1"}),
            "/v1.0/42/threads_publish": (200, {"id": "reply-1"}),
        })
        response = self.send_reply()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["threads_reply_id"], "reply-1")
        self.assertEqual(calls, [
            ("POST", "/v1.0/42/threads",
             {"media_type": "TEXT", "text": "Hi there", "reply_to_id": "p1"}),
            ("POST", "/v1.0/42/threads_publish", {"creation_id": "container-1"}),
        ])
        with self.Session() as db:
            attempt = db.query(OutreachAttempt).one()
            self.assertEqual(attempt.status, OutreachStatus.SENT)
            self.assertEqual(attempt.threads_reply_id, "reply-1")
            prospect = db.get(Prospect, self.prospect_id)
            self.assertEqual(prospect.status, ProspectStatus.CONTACTED)
            self.assertEqual(prospect.outreach_count, 1)

    def test_send_reply_rejected_by_meta_does_not_leak_token(self):
        calls = self.mock_meta({
            "/v1.0/42/threads": (400, {"error": {"message": "Invalid reply target"}}),
        })
        with self.assertLogs("api.outreach") as api_logs, \
                self.assertLogs("services.threads_client", "DEBUG") as client_logs:
            response = self.send_reply()
        self.assertEqual(response.status_code, 502)
        self.assertEqual([path for _, path, _ in calls], ["/v1.0/42/threads"])
        self.assertIn("Invalid reply target", response.text)
        self.assertNotIn(FAKE_TOKEN, response.text)
        self.assertNotIn(FAKE_TOKEN, "\n".join(api_logs.output + client_logs.output))
        with self.Session() as db:
            self.assertEqual(db.query(OutreachAttempt).one().status, OutreachStatus.REJECTED)
            prospect = db.get(Prospect, self.prospect_id)
            self.assertEqual(prospect.status, ProspectStatus.NEW)
            self.assertEqual(prospect.outreach_count, 0)

    def test_plain_text_container_has_no_reply_to_id(self):
        calls = self.mock_meta({"/v1.0/42/threads": (200, {"id": "container-1"})})

        async def create():
            client = ThreadsClient(FAKE_TOKEN)
            try:
                return await client.create_text_container("Hello")
            finally:
                await client.close()

        self.assertEqual(asyncio.run(create()), "container-1")
        self.assertEqual(calls, [("POST", "/v1.0/42/threads", {"media_type": "TEXT", "text": "Hello"})])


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
