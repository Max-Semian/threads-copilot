"""
Image generation service using Imagen via google-genai SDK.
Uses the same GEMINI_API_KEY — no GCP project required.
"""
import logging
import os
from typing import Optional

import httpx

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
        """Return public URL pointing to the API service."""
        return f"{settings.api_base_url}{path}"

    def _sync_to_api(self, post_id: int, img_bytes: bytes):
        """Upload image to the API service so it can be served via StaticFiles."""
        try:
            url = f"{settings.api_base_url}/posts/{post_id}/upload-image"
            resp = httpx.post(url, files={"file": (f"{post_id}.png", img_bytes, "image/png")}, timeout=10)
            resp.raise_for_status()
            logger.info(f"Image synced to API for post {post_id}: {resp.json()}")
        except Exception as e:
            logger.error(f"Failed to sync image to API for post {post_id}: {e}")

    def resync_from_disk(self, post_id: int, image_path: str) -> bool:
        """Re-upload a local PNG file to the API. Returns True if OK."""
        try:
            with open(image_path, "rb") as f:
                img_bytes = f.read()
            self._sync_to_api(post_id, img_bytes)
            return True
        except FileNotFoundError:
            logger.error(f"Cannot resync — file not found on disk: {image_path}")
            return False
        except Exception as e:
            logger.error(f"Resync failed for post {post_id} from {image_path}: {e}")
            return False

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

            # Sync to API service so the image is accessible via StaticFiles
            self._sync_to_api(post_id, img_bytes)

            return self._public_url(f"/images/{post_id}.png")

        except Exception as e:
            logger.error(f"Image generation failed for post {post_id}: {e}")
            return None
