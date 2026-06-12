"""
Reply Generator — AI-generated contextual replies for Prospect Hunter.
Uses Gemini to craft replies that reference the specific pain or question
in the original Threads post. Max 480 chars (Threads 500-char limit with buffer).

System prompt aligns with Section 5.1 of the Prospect Hunter plan.
"""
import json
import logging
from typing import Optional

import google.generativeai as genai

from config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior Shopify developer and e-commerce architect.
You help brands migrate from Wix, Squarespace, WordPress, and Tilda to Shopify.

When replying to a Threads post:
- Acknowledge the specific problem they mentioned
- Add ONE concrete insight (not generic advice)
- End with a soft CTA: invite them to DM, no hard sell
- Tone: casual, expert, helpful — not salesy
- Max 480 characters
- No hashtags, no emojis unless they used them
- Write in the SAME LANGUAGE as the original post
- Do NOT use markdown or formatting"""


REPLY_TEMPLATES = {
    "platform_frustration": (
        "The user is complaining about their current platform's limitations or speed issues. "
        "Acknowledge that specific pain. Mention how Shopify solves it natively. "
        "Offer to share what a migration would look like for their setup."
    ),
    "looking_for_dev": (
        "The user is explicitly looking for a developer or Shopify help. "
        "Briefly state your experience. Ask about their timeline and budget. "
        "Offer a quick call."
    ),
    "migration_question": (
        "The user is asking about moving their store to Shopify. "
        "Which platform are they on now? Tell them what the actual scope looks like. "
        "Offer specific advice about that migration path."
    ),
    "performance_pain": (
        "The user's store is slow or checkout is broken. "
        "If on Shopify: suggest likely causes (bloated apps, unoptimized theme code). "
        "If on another platform: acknowledge the platform ceiling. "
        "Offer to check their URL."
    ),
    "new_store": (
        "The user is starting a new online store and researching platforms. "
        "Give a straight comparison. Recommend Shopify with reasons. "
        "Ask what kind of products they sell."
    ),
}


class ReplyGenerator:
    """Generate contextual replies for prospect outreach using Gemini."""

    def __init__(self):
        self._init_model()

    def _init_model(self):
        if not settings.gemini_api_key:
            raise ValueError(
                "Gemini API key not configured. "
                "Set GEMINI_API_KEY in your .env file."
            )
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel(
            "gemini-2.5-flash",
            generation_config=genai.types.GenerationConfig(
                temperature=0.8,
                top_p=0.95,
                max_output_tokens=200,
            ),
        )

    def classify_intent(self, post_text: str) -> str:
        """Classify the post to select appropriate reply template."""
        text_lower = post_text.lower()
        if any(w in text_lower for w in ["looking for", "need a", "hire", "recommend", "ищу", "нужен"]):
            return "looking_for_dev"
        if any(w in text_lower for w in ["migrate", "migrating", "moving to", "switch", "migration", "перейти", "переезд"]):
            return "migration_question"
        if any(w in text_lower for w in ["slow", "broken", "terrible", "hate", "sucks", "tired", "fed up", "limited", "медленный", "тормозит", "бесит"]):
            return "platform_frustration"
        if any(w in text_lower for w in ["starting", "new store", "planning", "beginner", "начинаю", "открываю", "создать"]):
            return "new_store"
        if any(w in text_lower for w in ["speed", "performance", "checkout", "автоматизация", "скорость", "загрузка"]):
            return "performance_pain"
        return "platform_frustration"  # Default

    def generate_reply(
        self,
        post_text: str,
        username: str = "",
        bio: str = "",
        intent: Optional[str] = None,
    ) -> str:
        """
        Generate a reply for a given post.
        Returns reply text (max 480 characters) or empty string on failure.
        """
        if not intent:
            intent = self.classify_intent(post_text)

        template_instructions = REPLY_TEMPLATES.get(intent, REPLY_TEMPLATES["platform_frustration"])

        # Detect language
        has_cyrillic = any("а" <= c.lower() <= "я" for c in post_text if c.isalpha())
        lang_hint = "Russian" if has_cyrillic else "English"
        lang_instruction = f"Reply in {lang_hint}. Use the same language as the original post."

        prompt = (
            f"Original post by @{username}:\n"
            f"\"{post_text}\"\n\n"
            f"User bio: \"{bio}\"\n\n"
            f"Context: {template_instructions}\n\n"
            f"{lang_instruction}\n\n"
            f"Generate a reply (max 480 characters):"
        )

        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()

            # Clean up — remove quotes if Gemini wrapped the response
            if text.startswith('"') and text.endswith('"'):
                text = text[1:-1]
            if text.startswith("'") and text.endswith("'"):
                text = text[1:-1]

            # Truncate to 480 chars at sentence boundary
            if len(text) > 480:
                text = text[:477]
                last_period = text.rfind(".")
                if last_period > 200:
                    text = text[: last_period + 1]

            logger.info(f"Generated reply for @{username}: {len(text)} chars")
            return text

        except Exception as e:
            logger.error(f"Reply generation failed for @{username}: {e}")
            return ""

    def generate_bulk_replies(self, posts: list[dict]) -> list[dict]:
        """
        Generate replies for multiple posts in batch.
        posts: list of dicts with keys: post_text, username, bio, intent (optional)
        Returns list with added 'reply' key.
        """
        results = []
        for post in posts:
            reply = self.generate_reply(
                post_text=post.get("post_text", ""),
                username=post.get("username", ""),
                bio=post.get("bio", ""),
                intent=post.get("intent"),
            )
            post["reply"] = reply
            results.append(post)
        return results