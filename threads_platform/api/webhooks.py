import logging
import hashlib
import hmac
import json
from fastapi import APIRouter, Request, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db, SessionLocal
from models.webhook_event import WebhookEvent
from config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def verify_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Verify HMAC-SHA256 signature from Meta."""
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature)


@router.get("/threads")
async def verify_webhook(hub_mode: str = None, hub_challenge: str = None, hub_verify_token: str = None):
    """Meta webhook verification endpoint."""
    if hub_mode == "subscribe" and hub_verify_token == "threads_verify_token":
        return int(hub_challenge)
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/threads")
async def receive_webhook(request: Request):
    """Receive incoming webhook events from Meta."""
    payload = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")

    # Verify signature (use your app secret)
    app_secret = settings.threads_app_secret
    if app_secret and not verify_signature(payload, signature, app_secret):
        logger.warning("Invalid webhook signature")
        raise HTTPException(status_code=403, detail="Invalid signature")

    data = json.loads(payload)
    entry = data.get("entry", [])
    db = SessionLocal()
    try:
        for e in entry:
            changes = e.get("changes", [])
            for change in changes:
                event = WebhookEvent(
                    event_type=change.get("field", "unknown"),
                    payload=json.dumps(change.get("value", {})),
                    processed=False,
                )
                db.add(event)
                logger.info(f"Webhook event received: {event.event_type}")
        db.commit()
    finally:
        db.close()

    return {"status": "ok"}