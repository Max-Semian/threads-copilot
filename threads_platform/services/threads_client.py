import logging
from typing import Optional
import httpx
from config import settings

logger = logging.getLogger(__name__)

THREADS_GRAPH_URL = "https://graph.threads.net/v1.0"


class ThreadsClient:
    """HTTP client for Threads Graph API operations."""

    def __init__(self, access_token: str, user_id: str = None):
        self.access_token = access_token
        self.user_id = user_id or settings.threads_app_id
        self.client = httpx.AsyncClient(timeout=30.0)

    async def close(self):
        await self.client.aclose()

    async def _get(self, path: str, params: dict = None) -> dict:
        params = params or {}
        params["access_token"] = self.access_token
        resp = await self.client.get(f"{THREADS_GRAPH_URL}/{path}", params=params)
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, data: dict = None) -> dict:
        data = data or {}
        resp = await self.client.post(
            f"{THREADS_GRAPH_URL}/{path}",
            data=data,
            params={"access_token": self.access_token},
        )
        resp.raise_for_status()
        return resp.json()

    async def create_text_container(self, text: str) -> str:
        """
        Step 1: Create a media container for a text post.
        Returns container_id.
        """
        data = {
            "media_type": "TEXT",
            "text": text[:settings.text_post_limit],
        }
        result = await self._post(f"{self.user_id}/threads", data=data)
        return result.get("id")

    async def create_image_container(self, image_url: str, text: Optional[str] = None) -> str:
        """
        Step 1: Create a media container for an image post.
        image_url must be a publicly accessible URL.
        Returns container_id.
        """
        data = {
            "media_type": "IMAGE",
            "image_url": image_url,
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{self.user_id}/threads", data=data)
        return result.get("id")

    async def create_video_container(self, video_url: str, text: Optional[str] = None) -> str:
        """
        Step 1: Create a media container for a video post.
        video_url must be a publicly accessible mp4 URL.
        Returns container_id.
        """
        data = {
            "media_type": "VIDEO",
            "video_url": video_url,
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{self.user_id}/threads", data=data)
        return result.get("id")

    async def create_carousel_container(self, children: list[str], text: Optional[str] = None) -> str:
        """
        Step 1: Create a carousel container.
        children: list of up to 20 container IDs (IMAGE or VIDEO).
        Returns container_id.
        """
        data = {
            "media_type": "CAROUSEL",
            "children": ",".join(children),
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{self.user_id}/threads", data=data)
        return result.get("id")

    async def publish_container(self, container_id: str) -> str:
        """
        Step 2: Publish a container.
        Returns threads_post_id (media ID on Threads).
        """
        data = {
            "creation_id": container_id,
        }
        result = await self._post(f"{self.user_id}/threads_publish", data=data)
        return result.get("id")

    async def get_container_status(self, container_id: str) -> dict:
        """Check container publish status."""
        return await self._get(container_id, params={"fields": "status,error_code,error_message"})

    async def get_post(self, threads_post_id: str) -> dict:
        """Get post details."""
        return await self._get(threads_post_id, params={"fields": "id,text,media_type,timestamp,permalink"})

    async def get_user_profile(self, user_id: str = None) -> dict:
        """Get user profile info."""
        uid = user_id or settings.threads_app_id
        return await self._get(uid, params={"fields": "id,username,name,threads_profile_picture_url"})

    async def get_user_media(self, limit: int = 25) -> list:
        """Get user's recent media."""
        result = await self._get(f"{self.user_id}/threads", params={"fields": "id,text,media_type,timestamp,permalink", "limit": limit})
        return result.get("data", [])

    async def get_insights(self, threads_post_id: str, metrics: str = "views,likes,replies,reposts,quotes,reach,clicks") -> dict:
        """Get post insights/metrics."""
        return await self._get(f"{threads_post_id}/insights", params={"metric": metrics})