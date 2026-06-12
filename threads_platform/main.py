import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from db.database import init_db
from config import settings
from services.auth import optional_auth_middleware
from services.scheduler import seed_keywords

from api.threads import router as posts_router
from api.analytics import router as analytics_router
from api.leads import router as leads_router
from api.webhooks import router as webhooks_router
from api.reports import router as reports_router
from api.ads import router as ads_router
from api.auth import router as auth_router
from api.prospects import router as prospects_router
from api.search import router as search_router
from api.outreach import router as outreach_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Rate limiter
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


def notify_telegram_5xx(method: str, path: str, status_code: int, detail: str, elapsed: float):
    """Send 5xx alert to Telegram."""
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return
    try:
        from telegram import Bot
        import asyncio

        msg = (
            f"🔴 *5xx Error Alert*\n"
            f"`{method} {path}`\n"
            f"Status: {status_code}\n"
            f"Time: {elapsed:.2f}s\n"
            f"Details: {detail[:300]}"
        )

        async def send():
            bot = Bot(settings.telegram_bot_token)
            await bot.send_message(chat_id=settings.telegram_chat_id, text=msg, parse_mode="Markdown")

        asyncio.run(send())
    except Exception as e:
        logger.warning(f"Failed to send 5xx alert to Telegram: {e}")


async def catch_5xx_middleware(request: Request, call_next: Callable):
    """Middleware: catch 5xx errors, log them, and notify Telegram."""
    start = time.time()
    try:
        response = await call_next(request)
        elapsed = time.time() - start
        if response.status_code >= 500:
            detail = "Internal server error"
            try:
                body = await request.json()
                if isinstance(body, dict):
                    detail = body.get("detail", body.get("message", str(body)[:200]))
            except Exception:
                pass
            logger.error(f"5xx: {request.method} {request.url.path} -> {response.status_code} ({elapsed:.2f}s)")
            notify_telegram_5xx(request.method, request.url.path, response.status_code, detail, elapsed)
        return response
    except Exception as exc:
        elapsed = time.time() - start
        logger.exception(f"Unhandled exception: {request.method} {request.url.path} ({elapsed:.2f}s)")
        notify_telegram_5xx(request.method, request.url.path, 500, str(exc)[:300], elapsed)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: init DB, start background tasks."""
    logger.info("Starting Threads API Platform...")
    init_db()
    logger.info("Database tables ready.")
    seed_keywords()
    logger.info("Keywords seeded.")
    yield
    logger.info("Shutting down...")


app = FastAPI(
    title="Threads API Platform",
    description="Automation platform for Threads — auto-posting, analytics, lead gen, ads",
    version="1.0.0",
    lifespan=lifespan,
)

# --- Middleware stack (order matters: outer first) ---

# 1. CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 2. Rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# 3. Auth middleware
app.middleware("http")(optional_auth_middleware)

# 4. 5xx catch & notify
app.middleware("http")(catch_5xx_middleware)

# 5. SPA middleware — serve static files for non-API GET requests
FRONTEND_DIR = "/frontend"
FRONTEND_HTML = os.path.join(FRONTEND_DIR, "index.html")
HAS_FRONTEND = os.path.isdir(FRONTEND_DIR)

API_PREFIXES = ("/posts", "/analytics", "/leads", "/webhooks", "/reports", "/ads", "/auth", "/prospects", "/outreach", "/search", "/health", "/docs", "/redoc", "/openapi.json")


async def spa_middleware(request: Request, call_next):
    """Middleware: serve frontend SPA for non-API GET requests."""
    if request.method != "GET" or not HAS_FRONTEND:
        return await call_next(request)

    path = request.url.path

    # Let API routes pass through
    if path.startswith(API_PREFIXES):
        return await call_next(request)

    # Already handled by StaticFiles mounts
    if path.startswith(("/css/", "/js/", "/images/")):
        return await call_next(request)

    # Serve file if it exists, otherwise index.html (SPA)
    file_path = os.path.join(FRONTEND_DIR, path.lstrip("/"))
    if os.path.isfile(file_path):
        return FileResponse(file_path)
    return FileResponse(FRONTEND_HTML)


app.middleware("http")(spa_middleware)

# Static assets (css/js/images) — mounted before routers so they take priority
if HAS_FRONTEND:
    css_path = os.path.join(FRONTEND_DIR, "css")
    if os.path.isdir(css_path):
        app.mount("/css", StaticFiles(directory=css_path), name="css")
    js_path = os.path.join(FRONTEND_DIR, "js")
    if os.path.isdir(js_path):
        app.mount("/js", StaticFiles(directory=js_path), name="js")
    images_path = os.path.join(FRONTEND_DIR, "images")
    os.makedirs(images_path, exist_ok=True)
    app.mount("/images", StaticFiles(directory=images_path), name="images")
    logger.info(f"Frontend SPA serving from {FRONTEND_DIR}")
else:
    logger.warning(f"Frontend directory not found at {FRONTEND_DIR} — serving API only")

# Register routers
app.include_router(posts_router)
app.include_router(analytics_router)
app.include_router(leads_router)
app.include_router(webhooks_router)
app.include_router(reports_router)
app.include_router(ads_router)
app.include_router(auth_router)
app.include_router(prospects_router)
app.include_router(search_router)
app.include_router(outreach_router)


@app.get("/health")
async def health():
    return {"status": "ok"}