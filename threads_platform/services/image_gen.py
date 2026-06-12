"""
Image generation service using Gemini 2.5 Flash native image output.
No GCP project needed — uses the same GEMINI_API_KEY as content gen.
"""
import logging
import os
from typing import Optional

import google.generativeai as genai

from config import settings

logger = logging.getLogger(__name__)

IMAGES_DIR = "/frontend/images"


class ImageGenerator:
    """Generate images via Gemini 2.5 Flash and save to disk."""

    def __init__(self):
        self._model = None
        self._ensure_images_dir()

    def _ensure_images_dir(self):
        os.makedirs(IMAGES_DIR, exist_ok=True)

    def generate(self, prompt: str, post_id: int) -> Optional[str]:
        """
        Generate an image from prompt using Gemini native image output.
        Saves as {post_id}.png. Returns relative URL or None on failure.
        """
        if not prompt:
            logger.warning(f"Empty prompt for post {post_id}, skipping image gen")
            return None

        try:
            genai.configure(api_key=settings.gemini_api_key)
            model = genai.GenerativeModel(
                "gemini-2.5-flash",
                generation_config=genai.types.GenerationConfig(
                    temperature=0.4,
                    response_modalities=["TEXT", "IMAGE"],
                ),
            )

            logger.info(f"Generating image for post {post_id}: {prompt[:80]}...")
            response = model.generate_content(
                f"Generate a square image for a social media post. "
                f"Style: modern, clean, professional, suitable for Threads. {prompt}"
            )

            # Extract image from response parts
            image_data = None
            for part in response.candidates[0].content.parts:
                if part.inline_data and part.inline_data.mime_type.startswith("image/"):
                    image_data = part.inline_data.data
                    break

            if not image_data:
                logger.warning(f"Gemini returned no image data for post {post_id}, response: {response.text[:200] if response.text else 'empty'}")
                return None

            file_path = os.path.join(IMAGES_DIR, f"{post_id}.png")
            with open(file_path, "wb") as f:
                f.write(image_data)

            logger.info(f"Image saved: {file_path}")
            return f"/images/{post_id}.png"

        except Exception as e:
            logger.error(f"Image generation failed for post {post_id}: {e}")
            return None