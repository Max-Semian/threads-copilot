"""
Authentication endpoints — login with password to get Bearer token.
"""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


class LoginResponse(BaseModel):
    token: str
    status: str = "ok"


@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest):
    """Login with API_BEARER_TOKEN password. Returns the token for Bearer auth."""
    expected = settings.api_bearer_token
    if not expected or expected == "change-me":
        logger.warning("API_BEARER_TOKEN not configured — login disabled")
        raise HTTPException(status_code=503, detail="Auth not configured on server")

    if req.password != expected:
        raise HTTPException(status_code=403, detail="Invalid password")

    return LoginResponse(token=expected)