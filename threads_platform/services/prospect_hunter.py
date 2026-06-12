"""
Prospect Hunter — core search + scoring engine.

Pipeline:
1. Load enabled keyword from DB
2. Call ThreadsClient.search_posts(keyword)
3. Deduplicate by (threads_user_id, trigger_post_id)
4. Check negative keywords & blocklist → discard
5. Calculate score (0-100)
6. Route: hot/warm/cold or discard (< min_score)
7. Save to DB + notify Telegram for hot
"""
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session

from db.database import SessionLocal
from config import settings
from models.prospect import Prospect, ProspectStatus, IntentLevel
from models.keyword import KeywordSearch
from models.blocklist import BlocklistEntry, NegativeKeyword
from services.threads_client import ThreadsClient
from services.token_manager import TokenManager

logger = logging.getLogger(__name__)

# --- Score signals ---
# Positive signals
EXPLICIT_HIRE_PATTERNS = [
    r"need\s+a\s+(shopify|developer|dev|expert|freelancer)",
    r"looking\s+(for|to\s+hire)\s+(a\s+)?(shopify|developer|dev)",
    r"hire\s+(a\s+)?(shopify|developer|dev|expert)",
    r"taking\s+quotes",
    r"who\s+can\s+(build|develop|fix|help)",
    r"recommend\s+(a\s+)?(shopify|developer|dev)",
    r"know\s+(any|someone)",
    r"ищу\s+(разработчика|плагин|тему|специалиста)",
    r"нужен\s+(разработчик|специалист|помощник)",
]

PLATFORM_PAIN_PATTERNS = [
    r"(hate|terrible|awful|worst|bad|sucks|broken|slow|limited|sucks|frustrating)",
    r"(wix|squarespace|wordpress|tilda)\s+(is\s+)?(terrible|slow|broken|limited|bad|sucks)",
    r"(done|fed\s+up|tired)\s+(with|of)",
    r"(заколебал|достал|бесит|медленный|тормозит|ужасный|сломан)",
]

MIGRATION_PATTERNS = [
    r"(migrate|migrating|moving|switching|transfer|migration|перейти|переезд|миграция)",
    r"(from\s+\w+\s+to\s+(shopify|woocommerce))",
    r"(shopify|woocommerce)\s+migration",
]

HAS_QUESTION_PATTERN = r"\?$"
BUSINESS_BIO_PATTERNS = [
    r"(store|shop|brand|business|founder|owner|ceo|ecommerce|e-comm)",
    r"(магазин|бренд|основатель|владелец|ecommerce|e-comm)",
]

MANUAL_TASK_PATTERNS = [
    r"(manual|manually|by\s+hand|automate|automation|ручной|вручную|автоматизация)",
    r"(import|export|sync|sync\s+with|integration|интеграция|выгрузка|загрузка)",
    r"(сео|seo|трафик|traffic|индексация|indexing|canonical|robots)",
]

NEGATIVE_PATTERNS = [  # These patterns discount score significantly
    r"(course|masterclass|webinar|guru|coach|training|курс|вебинар|обучение)",
    r"(dropshipping|make\s+money\s+fast|get\s+rich|дропшиппинг|заработок)",
    r"(sign\s+up|subscribe|follow\s+for|free\s+guide|бесплатный\s+гид)",
]


def _check_patterns(text: str, patterns: List[str]) -> bool:
    """Check if text matches any of the regex patterns."""
    if not text:
        return False
    text_lower = text.lower()
    for p in patterns:
        if re.search(p, text_lower):
            return True
    return False


def score_prospect(
    post_text: str,
    bio: str,
    follower_count: int,
    reply_count: int,
    language: str,
) -> Dict[str, Any]:
    """
    Calculate prospect score (0-100) with breakdown.

    Returns:
        dict with 'score' (int) and 'breakdown' (dict signal_name -> points)
    """
    signals = {}
    score = 0

    # --- Positive signals ---

    # 1. Explicit hire intent (+35)
    if _check_patterns(post_text, EXPLICIT_HIRE_PATTERNS):
        signals["explicit_hire"] = 35
        score += 35

    # 2. Platform pain (+30)
    if _check_patterns(post_text, PLATFORM_PAIN_PATTERNS):
        signals["platform_pain"] = 30
        score += 30

    # 3. Migration keyword (+25)
    if _check_patterns(post_text, MIGRATION_PATTERNS):
        signals["migration"] = 25
        score += 25

    # 4. Manual task / automation need (+20)
    if _check_patterns(post_text, MANUAL_TASK_PATTERNS):
        signals["manual_task"] = 20
        score += 20

    # 5. Has business bio (+15)
    if bio and _check_patterns(bio, BUSINESS_BIO_PATTERNS):
        signals["has_business_bio"] = 15
        score += 15

    # 6. Follower count 500-10k (+10)
    if 500 <= follower_count <= 10000:
        signals["follower_count_ok"] = 10
        score += 10

    # 7. Post has question (+15)
    if post_text and post_text.strip().endswith("?"):
        signals["has_question"] = 15
        score += 15

    # 8. Recent post bonus (if we can determine — assume +5 base)
    signals["recent_post"] = 5
    score += 5

    # 9. Post has replies (engagement) (+5 per 5 replies, max +15)
    if reply_count > 0:
        engagement_bonus = min(reply_count // 5 * 5, 15)
        signals["engagement"] = engagement_bonus
        score += engagement_bonus

    # 10. Russian language bonus (+5)
    if language == "ru":
        signals["russian_market"] = 5
        score += 5

    # --- Negative signals ---

    # 11. Negative keywords in post (-50, disqualifying)
    if _check_patterns(post_text, NEGATIVE_PATTERNS):
        signals["negative_keyword"] = -50
        score -= 50

    # 12. Too many followers (-20, likely brand/influencer not ICP)
    if follower_count > 100000:
        signals["too_many_followers"] = -20
        score -= 20

    # 13. Too few followers (likely bot, -10)
    if 0 < follower_count < 50:
        signals["too_few_followers"] = -10
        score -= 10

    # Clamp to 0-100
    score = max(0, min(100, score))

    return {
        "score": score,
        "breakdown": signals,
    }


class ProspectHunter:
    """Keyword search + scoring + routing engine."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def is_in_blocklist(self, threads_user_id: str) -> bool:
        """Check if user is in blocklist."""
        return (
            self.db.query(BlocklistEntry)
            .filter(BlocklistEntry.threads_user_id == threads_user_id)
            .first()
            is not None
        )

    def has_negative_keywords(self, text: str) -> bool:
        """Check if text contains any negative keywords."""
        negative_kws = self.db.query(NegativeKeyword).all()
        text_lower = text.lower()
        for nk in negative_kws:
            if nk.keyword in text_lower:
                return True
        return False

    def is_duplicate(self, threads_user_id: str, trigger_post_id: str) -> bool:
        """Check if we've already seen this prospect+post combination."""
        return (
            self.db.query(Prospect)
            .filter(
                Prospect.threads_user_id == threads_user_id,
                Prospect.trigger_post_id == trigger_post_id,
            )
            .first()
            is not None
        )

    def cooldown_active(self, threads_user_id: str) -> bool:
        """Check if user is in cooldown period (contacted within N days)."""
        recent = (
            self.db.query(Prospect)
            .filter(
                Prospect.threads_user_id == threads_user_id,
                Prospect.last_contacted_at
                >= datetime.utcnow() - timedelta(days=settings.prospect_cooldown_days),
            )
            .first()
        )
        return recent is not None

    def max_outreach_reached(self, threads_user_id: str) -> bool:
        """Check if we've already maxed out outreach attempts."""
        total = (
            self.db.query(Prospect)
            .filter(Prospect.threads_user_id == threads_user_id)
            .first()
        )
        if total and total.outreach_count >= settings.prospect_max_outreach:
            return True
        return False

    def save_prospect(self, post_data: dict, keyword: str, keyword_category: str, language: str) -> Optional[Prospect]:
        """Process a single search result: score, route, save."""
        threads_user_id = str(post_data.get("user_id", ""))
        trigger_post_id = str(post_data.get("id", ""))
        post_text = post_data.get("text", "") or ""
        username = post_data.get("username", "")
        reply_count = post_data.get("reply_count", 0) or 0

        # Filters
        if self.is_in_blocklist(threads_user_id):
            logger.debug(f"Blocklisted: {threads_user_id}")
            return None

        if self.is_duplicate(threads_user_id, trigger_post_id):
            logger.debug(f"Duplicate: {threads_user_id} / {trigger_post_id}")
            return None

        if self.cooldown_active(threads_user_id):
            logger.debug(f"Cooldown active for: {threads_user_id}")
            return None

        if self.max_outreach_reached(threads_user_id):
            logger.debug(f"Max outreach reached for: {threads_user_id}")
            return None

        if self.has_negative_keywords(post_text):
            logger.debug(f"Negative keywords in post: {trigger_post_id}")
            return None

        # Scoring
        bio = post_data.get("bio", "") or ""
        result = score_prospect(
            post_text=post_text,
            bio=bio,
            follower_count=post_data.get("follower_count", 0) or 0,
            reply_count=reply_count,
            language=language,
        )

        score = result["score"]
        breakdown_json = json.dumps(result["breakdown"])

        # Minimum score filter
        if score < settings.prospect_min_score:
            logger.debug(f"Score {score} below min {settings.prospect_min_score}, discarding")
            return None

        # Determine intent level
        if score >= settings.prospect_hot_threshold:
            intent = IntentLevel.HOT
        elif score >= settings.prospect_min_score + 10:
            intent = IntentLevel.WARM
        else:
            intent = IntentLevel.COLD

        # Save
        prospect = Prospect(
            threads_user_id=threads_user_id,
            username=username,
            bio=bio,
            follower_count=post_data.get("follower_count", 0) or 0,
            trigger_keyword=keyword,
            trigger_keyword_category=keyword_category,
            trigger_post_id=trigger_post_id,
            trigger_post_text=post_text,
            trigger_post_replies_count=reply_count,
            trigger_language=language,
            score=score,
            score_breakdown=breakdown_json,
            intent_level=intent,
            status=ProspectStatus.NEW,
        )
        self.db.add(prospect)
        self.db.commit()
        self.db.refresh(prospect)

        logger.info(
            f"Prospect saved: @{username} score={score} intent={intent.value} "
            f"keyword='{keyword}' cat='{keyword_category}'"
        )
        return prospect

    def run_keyword_search(self, kw: KeywordSearch, access_token: str) -> int:
        """
        Run search for a single keyword. Returns number of new prospects saved.
        """
        client = ThreadsClient(access_token)
        import asyncio

        async def _search():
            try:
                results = await client.search_posts(kw.keyword, limit=50)
                logger.info(
                    f"Keyword '{kw.keyword}' ({kw.category.value}) -> {len(results)} results"
                )

                saved_count = 0
                for post_data in results:
                    language = kw.language.value if kw.language else "en"
                    prospect = self.save_prospect(
                        post_data=post_data,
                        keyword=kw.keyword,
                        keyword_category=kw.category.value if kw.category else None,
                        language=language,
                    )
                    if prospect:
                        saved_count += 1
                        if prospect.intent_level == IntentLevel.HOT:
                            self._notify_hot_prospect(prospect)

                # Update keyword stats
                kw.last_run_at = datetime.utcnow()
                kw.results_count = len(results)

                # Schedule next run based on priority
                interval_hours = {
                    "high": 2,
                    "medium": 6,
                    "low": 24,
                }
                kw.next_run_at = datetime.utcnow() + timedelta(
                    hours=interval_hours.get(kw.priority.value if kw.priority else "medium", 6)
                )
                self.db.commit()

                return saved_count

            except Exception as e:
                logger.error(f"Search failed for '{kw.keyword}': {e}")
                return 0
            finally:
                await client.close()

        return asyncio.run(_search())

    def run_pipeline(self) -> Dict[str, int]:
        """
        Run a full pipeline cycle: search all enabled keywords that are due.
        Returns summary dict {keyword: saved_count}.
        """
        if not settings.prospect_search_enabled:
            logger.info("Prospect search disabled via config")
            return {}

        # Get tokens
        token_mgr = TokenManager(self.db)
        token = token_mgr.check_and_refresh()
        if not token:
            logger.warning("No valid token for prospect search")
            return {}

        # Get due keywords
        now = datetime.utcnow()
        due_keywords = (
            self.db.query(KeywordSearch)
            .filter(
                KeywordSearch.enabled == True,
                (KeywordSearch.next_run_at.is_(None)) | (KeywordSearch.next_run_at <= now),
            )
            .order_by(KeywordSearch.priority)
            .limit(5)  # Max 5 keywords per cycle to stay within rate limits
            .all()
        )

        if not due_keywords:
            logger.info("No keywords due for search")
            return {}

        summary = {}
        total_saved = 0
        for kw in due_keywords[:3]:  # Process max 3 per cycle
            saved = self.run_keyword_search(kw, token.access_token)
            summary[kw.keyword] = saved
            total_saved += saved

        logger.info(f"Pipeline complete: {total_saved} new prospects, summary: {summary}")
        return summary

    def _notify_hot_prospect(self, prospect: Prospect):
        """Send Telegram notification for hot prospects."""
        if not settings.telegram_bot_token or not settings.telegram_chat_id:
            return

        try:
            import asyncio
            from telegram import Bot

            async def send():
                bot = Bot(settings.telegram_bot_token)
                post_snippet = (prospect.trigger_post_text or "")[:200]
                score_breakdown = json.loads(prospect.score_breakdown) if prospect.score_breakdown else {}

                # Build signal badges
                signals = ", ".join(
                    f"{k}: {v}" for k, v in score_breakdown.items()
                )

                msg = (
                    f"🔥 HOT PROSPECT (Score: {prospect.score}/100)\n\n"
                    f"👤 @{prospect.username or 'unknown'} · {prospect.follower_count or 0} followers\n"
                    f"🏷️ Bio: {prospect.bio or '—'}\n"
                    f"🔑 Trigger: {prospect.trigger_keyword} ({prospect.trigger_keyword_category})\n"
                    f"📊 Signals: {signals}\n\n"
                    f"📌 Their post:\n"
                    f"\"{post_snippet}\"\n\n"
                    f"Reply with /reply_{prospect.id} <your text> to send a reply.\n"
                    f"Skip: /skip_{prospect.id}\n"
                    f"Ignore: /ignore_{prospect.id}"
                )
                await bot.send_message(chat_id=settings.telegram_chat_id, text=msg)

            asyncio.run(send())
        except Exception as e:
            logger.warning(f"Failed to send Telegram hot prospect alert: {e}")

    def close(self):
        self.db.close()