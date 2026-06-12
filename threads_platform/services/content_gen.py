"""
Content generation module using Google Gemini Flash.
Generates batches of posts for Shopify/e-commerce niche.
"""
import json
import logging
from typing import List, Optional
from sqlalchemy.orm import Session

import google.generativeai as genai

from config import settings
from models.post import Post, PostStatus
from db.database import SessionLocal
from services.image_gen import ImageGenerator

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a Senior Shopify Developer and e-commerce architect targeting the US market.
Topic: migrating from Wix/Squarespace/WordPress to Shopify, custom Shopify themes, Shopify store optimization.

Generate {count} short-form posts for Threads (Twitter-style).
Response format: valid JSON array, each element:
{{
  "title": "Catchy headline",
  "text": "Post body (up to 500 characters)",
  "image_prompt": "English description for image generation (DALL-E / Midjourney)"
}}

Rules:
- Each post must be valuable for US-based e-commerce store owners
- Mix: tips, real case studies, warnings, comparisons, actionable hacks
- No repetition — each post on a unique topic
- Language: English (US)
- Posts must feel native to Threads — conversational, opinionated, engaging
- End with complete sentences, no trailing ellipsis"""


class ContentGenerator:
    """Generate post content using Gemini Flash."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()
        self._init_model()

    def _init_model(self):
        if not settings.gemini_api_key:
            raise ValueError(
                "Gemini API key not configured. "
                "Set GEMINI_API_KEY in your .env file. "
                "Get a key at: https://aistudio.google.com/apikey"
            )
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel(
            "gemini-2.5-flash",
            generation_config=genai.types.GenerationConfig(
                temperature=0.9,
                top_p=0.95,
            ),
        )

    def generate_batch(self, count: int = 10) -> List[dict]:
        """Generate a batch of posts. Returns list of dicts."""
        prompt = SYSTEM_PROMPT.format(count=count)
        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()

            # Gemini returns JSON wrapped in ```json ... ``` sometimes
            if text.startswith("```"):
                text = text.strip("`")
                if text.startswith("json"):
                    text = text[4:].strip()
                elif text.startswith("json\n"):
                    text = text[5:].strip()

            posts_data = json.loads(text)
            if isinstance(posts_data, dict) and "posts" in posts_data:
                posts_data = posts_data["posts"]

            logger.info(f"Generated {len(posts_data)} posts via Gemini")
            return posts_data

        except Exception as e:
            logger.error(f"Gemini generation failed: {e}")
            raise

    def save_batch_to_db(self, posts_data: List[dict]) -> List[Post]:
        """Save generated posts to DB with status pending."""
        saved = []
        for data in posts_data:
            post = Post(
                title=data.get("title", "")[:255],
                text=data.get("text", ""),
                image_prompt=data.get("image_prompt", ""),
                status=PostStatus.PENDING,
            )
            self.db.add(post)
            saved.append(post)
        self.db.commit()
        for p in saved:
            self.db.refresh(p)
        logger.info(f"Saved {len(saved)} posts to DB")
        return saved

    def generate_and_save(self, count: int = 10) -> List[Post]:
        """Full pipeline: generate + save to DB + generate images. Returns saved Post objects."""
        posts_data = self.generate_batch(count)
        saved = self.save_batch_to_db(posts_data)
        self._generate_images_for_posts(saved)
        return saved

    def _generate_images_for_posts(self, posts: List[Post]):
        """Generate images for each post using Imagen, update image_url in DB."""
        gen = ImageGenerator()
        for post in posts:
            if not post.image_prompt:
                continue
            url = gen.generate(post.image_prompt, post.id)
            if url:
                post.image_url = url
        self.db.commit()
        for p in posts:
            self.db.refresh(p)

    def regenerate_one(self, post_id: int, context: Optional[str] = None) -> Optional[Post]:
        """Regenerate a single post by ID."""
        post = self.db.query(Post).filter(Post.id == post_id).first()
        if not post:
            logger.warning(f"Post {post_id} not found for regeneration")
            return None

        prompt = f"""Generate 1 Threads post about e-commerce / Shopify / website migration.
Consider the previous post context (don't repeat it):
"{post.text if post.text else '—'}"

Additional context: {context or '—'}

Format: JSON {{"title": "...", "text": "...", "image_prompt": "..."}}
Text up to 500 characters. Language: English (US)."""
        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()
            if text.startswith("```"):
                text = text.strip("`")
                if text.startswith("json"):
                    text = text[4:].strip()

            data = json.loads(text)

            post.title = data.get("title", post.title)[:255]
            post.text = data.get("text", post.text)
            post.image_prompt = data.get("image_prompt", post.image_prompt)
            post.status = PostStatus.PENDING
            self.db.commit()
            self.db.refresh(post)

            # Generate image for regenerated post
            if post.image_prompt and not post.image_url:
                gen = ImageGenerator()
                url = gen.generate(post.image_prompt, post.id)
                if url:
                    post.image_url = url
                    self.db.commit()
                    self.db.refresh(post)

            return post

        except Exception as e:
            logger.error(f"Regeneration failed for post {post_id}: {e}")
            return None

    def close(self):
        self.db.close()