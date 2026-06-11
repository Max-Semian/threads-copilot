"""
Lead capture module — processes webhook events, detects buying intent,
creates leads, sends Telegram notifications.

Keywords: buying intent + Shopify-specific (US market).
"""
import json
import logging
import re
from typing import Optional, List, Dict
from sqlalchemy.orm import Session
from datetime import datetime

from db.database import SessionLocal
from models.lead import Lead, LeadSource, LeadStatus
from models.webhook_event import WebhookEvent
from config import settings

logger = logging.getLogger(__name__)

# Buying intent keywords (US market)
BUYING_KEYWORDS = [
    "price", "cost", "order", "how much", "pricing", "buy", "purchase",
    "quote", "invoice", "checkout", "payment", "shipping", "total",
    "afford", "budget", "expensive", "cheap", "deal", "offer",
]

# Shopify / e-commerce specific keywords
SHOPIFY_KEYWORDS = [
    "shopify", "store", "migration", "setup", "theme", "development",
    "developer", "custom store", "ecommerce", "online store", "shop",
    "inventory", "products", "catalog", "cart", "fulfillment",
    "abandoned cart", "conversion", "sales", "revenue", "checkout flow",
    "liquid", "theme customization", "app", "plugin", "integration",
]

# All keywords combined with weights
ALL_KEYWORDS = {
    "buying": BUYING_KEYWORDS,
    "shopify": SHOPIFY_KEYWORDS,
}


def match_keywords(text: str) -> Dict[str, List[str]]:
    """Match text against keyword groups. Returns matched keywords per group."""
    text_lower = text.lower()
    matched = {}
    for group, keywords in ALL_KEYWORDS.items():
        found = [kw for kw in keywords if kw in text_lower]
        if found:
            matched[group] = found
    return matched


def calculate_priority(matched: Dict[str, List[str]]) -> bool:
    """Return True if this lead should be marked high priority."""
    score = sum(len(kws) for kws in matched.values())
    # High priority: ≥ 2 matches total, or at least 1 buying + 1 shopify
    if score >= 2:
        return True
    if matched.get("buying") and matched.get("shopify"):
        return True
    return False


class LeadCapture:
    """Process incoming webhook events and create leads."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def process_event(self, event: WebhookEvent) -> Optional[Lead]:
        """Process a single webhook event. Returns created Lead or None."""
        try:
            payload = json.loads(event.payload) if isinstance(event.payload, str) else event.payload
        except (json.JSONDecodeError, TypeError):
            logger.warning(f"Cannot parse payload for event {event.id}")
            return None

        # Extract text from different event types
        text = self._extract_text(event.event_type, payload)
        if not text:
            return None

        # Match keywords
        matched = match_keywords(text)
        if not matched:
            return None

        is_high_priority = calculate_priority(matched)
        username = self._extract_username(payload)
        threads_user_id = self._extract_user_id(payload)

        lead = Lead(
            source=LeadSource.WEBHOOK,
            threads_user_id=threads_user_id,
            username=username,
            trigger_text=text[:1000],
            status=LeadStatus.NEW,
            notes=json.dumps({
                "matched_keywords": matched,
                "high_priority": is_high_priority,
                "event_id": event.id,
                "event_type": event.event_type,
            }),
        )
        self.db.add(lead)
        self.db.commit()
        self.db.refresh(lead)

        logger.info(f"Lead created: #{lead.id} from @{username} (priority={is_high_priority})")

        # Mark event as processed
        event.processed = True
        self.db.commit()

        # Send Telegram notification
        self._notify_telegram(lead)

        return lead

    def process_unprocessed_events(self, limit: int = 10) -> List[Lead]:
        """Process all unprocessed webhook events."""
        events = (
            self.db.query(WebhookEvent)
            .filter(WebhookEvent.processed == False)
            .order_by(WebhookEvent.created_at.asc())
            .limit(limit)
            .all()
        )
        leads = []
        for event in events:
            lead = self.process_event(event)
            if lead:
                leads.append(lead)
        return leads

    def _extract_text(self, event_type: str, payload: dict) -> Optional[str]:
        """Extract text from webhook payload based on event type."""
        # Try common fields
        text = None
        if isinstance(payload, dict):
            text = (
                payload.get("text")
                or payload.get("message")
                or payload.get("comment")
                or payload.get("content")
                or (payload.get("value") if isinstance(payload.get("value"), str) else None)
            )
            # Try nested fields
            if not text and "post" in payload:
                text = payload["post"].get("text") or payload["post"].get("message")
        return text

    def _extract_username(self, payload: dict) -> Optional[str]:
        """Extract username from payload."""
        user = payload.get("user") or payload.get("from") or payload.get("author") or {}
        if isinstance(user, dict):
            return user.get("username") or user.get("name") or user.get("id")
        return None

    def _extract_user_id(self, payload: dict) -> Optional[str]:
        """Extract user ID from payload."""
        user = payload.get("user") or payload.get("from") or payload.get("author") or {}
        if isinstance(user, dict):
            return str(user.get("id", ""))
        return str(payload.get("user_id", "")) or None

    def _notify_telegram(self, lead: Lead):
        """Send lead notification to Telegram."""
        if not settings.telegram_bot_token or not settings.telegram_chat_id:
            return

        try:
            import asyncio
            from telegram import Bot

            async def send():
                bot = Bot(settings.telegram_bot_token)
                notes = json.loads(lead.notes) if lead.notes else {}
                keywords_str = ", ".join(
                    kw for kws in notes.get("matched_keywords", {}).values() for kw in kws
                )
                priority_badge = "🔴 HIGH PRIORITY" if notes.get("high_priority") else "⚪ Lead"

                msg = (
                    f"{priority_badge}\n"
                    f"🆕 New Lead #{lead.id}\n"
                    f"👤 @{lead.username or 'unknown'}\n"
                    f"📝 \"{(lead.trigger_text or '')[:200]}...\"\n"
                    f"🏷 Keywords: {keywords_str}\n"
                    f"🔗 Source: {lead.source.value}"
                )
                await bot.send_message(chat_id=settings.telegram_chat_id, text=msg)

            asyncio.run(send())
        except Exception as e:
            logger.error(f"Telegram notification failed for lead {lead.id}: {e}")

    def close(self):
        self.db.close()