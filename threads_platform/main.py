import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db.database import init_db
from config import settings

from api.threads import router as posts_router
from api.analytics import router as analytics_router
from api.leads import router as leads_router
from api.webhooks import router as webhooks_router
from api.reports import router as reports_router
from api.ads import router as ads_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: init DB, start background tasks."""
    logger.info("Starting Threads API Platform...")
    init_db()
    logger.info("Database tables ready.")
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title="Threads API Platform",
    description="Automation platform for Threads — auto-posting, analytics, lead gen, ads",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(posts_router)
app.include_router(analytics_router)
app.include_router(leads_router)
app.include_router(webhooks_router)
app.include_router(reports_router)
app.include_router(ads_router)


@app.get("/")
async def root():
    return {
        "service": "Threads API Platform",
        "version": "1.0.0",
        "endpoints": {
            "posts": "/posts/*",
            "analytics": "/analytics/*",
            "leads": "/leads/*",
            "webhooks": "/webhooks/*",
            "reports": "/reports/*",
            "ads": "/ads/*",
        },
    }


@app.get("/health")
async def health():
    return {"status": "ok"}