"""
Bearer token authentication middleware for API security.
Skips auth for public endpoints (webhooks, health, docs).
"""
import logging
from fastapi import Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from config import settings

logger = logging.getLogger(__name__)

# Public paths that don't require auth
PUBLIC_PATHS = [
    "/health",
    "/auth/login",
    "/webhooks/threads",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/posts/upload-image",
]

security = HTTPBearer(auto_error=False)


def verify_bearer_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> None:
    """Verify Bearer token for protected endpoints."""
    token = settings.api_bearer_token
    if not token or token == "change-me":
        logger.warning("API_BEARER_TOKEN not configured — skipping auth")
        return

    if not credentials:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    if credentials.credentials != token:
        raise HTTPException(status_code=403, detail="Invalid Bearer token")


async def optional_auth_middleware(request: Request, call_next):
    """Middleware: apply auth to all requests except public paths."""
    path = request.url.path

    # Skip auth for public paths
    for public_path in PUBLIC_PATHS:
        if path.startswith(public_path):
            return await call_next(request)

    # Skip auth for image upload (from bot worker)
    if "/upload-image" in path:
        return await call_next(request)

    # Also skip GET requests to webhook verification (hub.challenge)
    if path.startswith("/webhooks") and request.method == "GET":
        return await call_next(request)

    # Skip auth for SPA/static GET requests (not API routes)
    API_PREFIXES = ("/posts", "/analytics", "/leads", "/webhooks", "/reports", "/ads", "/auth", "/health")
    if request.method == "GET" and not path.startswith(API_PREFIXES):
        return await call_next(request)

    # Apply auth
    token = settings.api_bearer_token
    if token and token != "change-me":
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(status_code=401, content={"detail": "Missing or malformed Authorization header"})
        if auth_header[7:] != token:
            return JSONResponse(status_code=403, content={"detail": "Invalid Bearer token"})

    return await call_next(request)
