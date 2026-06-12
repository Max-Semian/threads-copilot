"""
Image generation service using Imagen via google-genai SDK.
Uses the same GEMINI_API_KEY — no GCP project required.
"""
import logging
import os
from typing import Optional

from config import settings

logger = logging.getLogger(__name__)

IMAGES_DIR = "/frontend/images"


class ImageGenerator:
    """Generate images via Imagen and save to disk."""

    def __init__(self):
        self._ensure_images_dir()

    def _ensure_images_dir(self):
        os.makedirs(IMAGES_DIR, exist_ok=True)

    def _public_url(self, path: str) -> str:
        """Convert local path to public URL using RAILWAY_PUBLIC_DOMAIN if available."""
        domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
        if domain:
            return f"https://{domain}{path}"
        return path

    def generate(self, prompt: str, post_id: int) -> Optional[str]:
        """
        Generate an image from prompt using Imagen via google-genai.
        Saves as {post_id}.png. Returns full public URL or None on failure.
        """
        if not prompt:
            logger.warning(f"Empty prompt for post {post_id}, skipping image gen")
            return None

        try:
            from google import genai

            client = genai.Client(api_key=settings.gemini_api_key)

            logger.info(f"Generating image for post {post_id}: {prompt[:80]}...")
            response = client.models.generate_images(
                model=settings.imagen_model,
                prompt=prompt,
                config={
                    "number_of_images": 1,
                    "aspect_ratio": "1:1",
                },
            )

            if not response.generated_images:
                logger.warning(f"Imagen returned no images for post {post_id}")
                return None

            img_bytes = response.generated_images[0].image.image_bytes

            file_path = os.path.join(IMAGES_DIR, f"{post_id}.png")
            with open(file_path, "wb") as f:
                f.write(img_bytes)

            logger.info(f"Image saved: {file_path}")
            return self._public_url(f"/images/{post_id}.png")

        except Exception as e:
            logger.error(f"Image generation failed for post {post_id}: {e}")
            return None