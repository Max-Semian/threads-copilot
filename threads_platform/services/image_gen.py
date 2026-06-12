"""
Image generation service using Vertex AI Imagen 3.0.
Generates images from text prompts and saves them locally.
"""
import logging
import os
from typing import Optional

from config import settings

logger = logging.getLogger(__name__)

IMAGES_DIR = "/frontend/images"


class ImageGenerator:
    """Generate images via Imagen 3.0 and save to disk."""

    def __init__(self):
        self._model = None
        self._initialized = False
        self._ensure_images_dir()

    def _ensure_images_dir(self):
        os.makedirs(IMAGES_DIR, exist_ok=True)

    def _init_client(self):
        """Lazy-init Vertex AI SDK."""
        if self._initialized:
            return
        try:
            import vertexai
            from vertexai.preview.vision_models import ImageGenerationModel

            vertexai.init(
                project=settings.imagen_project_id,
                location=settings.imagen_location,
            )
            self._model = ImageGenerationModel.from_pretrained(settings.imagen_model)
            self._initialized = True
            logger.info(
                f"Imagen initialized: project={settings.imagen_project_id}, "
                f"location={settings.imagen_location}, model={settings.imagen_model}"
            )
        except Exception as e:
            logger.error(f"Failed to init Imagen: {e}")
            raise

    def generate(self, prompt: str, post_id: int) -> Optional[str]:
        """
        Generate an image from prompt, save as {post_id}.png.
        Returns relative URL like /images/{post_id}.png, or None on failure.
        """
        if not prompt:
            logger.warning(f"Empty prompt for post {post_id}, skipping image gen")
            return None

        if not settings.imagen_project_id:
            logger.warning("GOOGLE_CLOUD_PROJECT not set, skipping image generation")
            return None

        try:
            self._init_client()

            logger.info(f"Generating image for post {post_id}: {prompt[:80]}...")
            images = self._model.generate_images(
                prompt=prompt,
                number_of_images=1,
                aspect_ratio="1:1",
                safety_filter_level="block_some",
                person_generation="dont_allow",
            )

            if not images or not images[0]:
                logger.warning(f"Imagen returned no images for post {post_id}")
                return None

            image = images[0]
            file_path = os.path.join(IMAGES_DIR, f"{post_id}.png")
            image.save(file_path)
            logger.info(f"Image saved: {file_path}")

            return f"/images/{post_id}.png"

        except Exception as e:
            logger.error(f"Image generation failed for post {post_id}: {e}")
            return None