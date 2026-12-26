from datetime import datetime, timedelta
import logging
from typing import Optional
from sqlalchemy.orm import Session

from models.token import Token
from db.database import SessionLocal
from config import settings
from services.http_errors import raise_for_status
import httpx

logger = logging.getLogger(__name__)

THREADS_TOKEN_URL = "https://graph.threads.net/access_token"
THREADS_REFRESH_URL = "https://graph.threads.net/refresh_access_token"


class TokenManager:
    """Manage Threads API token lifecycle: exchange, refresh, store."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def get_active_token(self, user_id: str = "default") -> Optional[str]:
        """Get active token from DB, or fallback to env variable."""
        token_record = self.db.query(Token).filter(Token.user_id == user_id).first()
        if token_record and token_record.expires_at > datetime.now(token_record.expires_at.tzinfo):
            return token_record.threads_access_token
        # fallback to env
        env_token = settings.threads_access_token
        if env_token:
            return env_token
        return None

    def exchange_code_for_token(self, code: str, redirect_uri: str) -> dict:
        """Exchange auth code for short-lived token (Step 1 -> Step 2)."""
        params = {
            "client_id": settings.threads_app_id,
            "client_secret": settings.threads_app_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        }
        resp = httpx.post(THREADS_TOKEN_URL, data=params)
        raise_for_status(resp)
        return resp.json()  # {access_token, user_id}

    def exchange_for_long_lived(self, short_lived_token: str) -> dict:
        """Exchange short-lived token for long-lived (60 days)."""
        params = {
            "grant_type": "th_exchange_token",
            "client_secret": settings.threads_app_secret,
            "access_token": short_lived_token,
        }
        resp = httpx.get(THREADS_REFRESH_URL, params=params)
        raise_for_status(resp)
        return resp.json()  # {access_token, expires_in}

    def refresh_token(self, current_token: str) -> dict:
        """Refresh expiring token (use within 60-day window)."""
        params = {
            "grant_type": "th_refresh_token",
            "access_token": current_token,
        }
        resp = httpx.get(THREADS_REFRESH_URL, params=params)
        raise_for_status(resp)
        return resp.json()  # {access_token, expires_in}

    def save_token(self, access_token: str, expires_in: int, user_id: str = "default", scopes: list = None):
        """Save or update token in DB."""
        expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
        refresh_at = expires_at - timedelta(days=7)

        record = self.db.query(Token).filter(Token.user_id == user_id).first()
        if record:
            record.threads_access_token = access_token
            record.expires_at = expires_at
            record.refresh_at = refresh_at
            if scopes:
                record.scopes = scopes
        else:
            record = Token(
                user_id=user_id,
                threads_access_token=access_token,
                expires_at=expires_at,
                refresh_at=refresh_at,
                scopes=scopes or [],
            )
            self.db.add(record)
        self.db.commit()

    def check_and_refresh(self, user_id: str = "default") -> Optional[str]:
        """Auto-refresh if token is expiring within 7 days."""
        now = datetime.utcnow()
        record = self.db.query(Token).filter(Token.user_id == user_id).first()
        if not record:
            return self.get_active_token(user_id)

        if record.expires_at and record.expires_at < now + timedelta(days=7):
            logger.info(f"Refreshing token for {user_id}")
            try:
                data = self.refresh_token(record.threads_access_token)
                new_token = data.get("access_token")
                expires_in = data.get("expires_in", 5184000)  # default 60 days
                self.save_token(new_token, expires_in, user_id)
                return new_token
            except Exception as e:
                logger.error(f"Token refresh failed: {e}")
                return record.threads_access_token

        return record.threads_access_token

    def close(self):
        self.db.close()