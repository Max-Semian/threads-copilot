import logging
from typing import Optional
from urllib.parse import urlencode
import httpx
from config import settings
from services.http_errors import raise_for_status

logger = logging.getLogger(__name__)

THREADS_GRAPH_URL = "https://graph.threads.net/v1.0"


class ThreadsClient:
    """HTTP client for Threads Graph API operations."""

    def __init__(self, access_token: str, user_id: str = None):
        self.access_token = access_token
        self._user_id = user_id or settings.threads_user_id
        self.client = httpx.AsyncClient(timeout=30.0)

    async def close(self):
        await self.client.aclose()

    @property
    async def user_id(self) -> str:
        """Get user ID — from config or fetch from /me."""
        if not self._user_id:
            try:
                logger.info("Fetching user ID from /me endpoint...")
                resp = await self.client.get(
                    f"{THREADS_GRAPH_URL}/me",
                    params={"access_token": self.access_token},
                )
                raise_for_status(resp)
                data = resp.json()
                self._user_id = data.get("id", "")
                logger.info(f"Resolved user ID: {self._user_id}")
            except Exception as e:
                logger.error(f"Failed to fetch user ID: {e}")
                raise ValueError(
                    "Could not determine Threads user ID. "
                    "Set THREADS_USER_ID in your .env file."
                )
        return self._user_id

    async def _get(self, path: str, params: dict = None) -> dict:
        params = params or {}
        params["access_token"] = self.access_token
        resp = await self.client.get(f"{THREADS_GRAPH_URL}/{path}", params=params)
        raise_for_status(resp)
        return resp.json()

    async def _post(self, path: str, data: dict = None) -> dict:
        data = data or {}
        url = f"{THREADS_GRAPH_URL}/{path}"
        logger.debug("POST %s data=%s", url, data)
        resp = await self.client.post(
            url,
            content=urlencode(data),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            params={"access_token": self.access_token},
        )
        if not resp.is_success:
            logger.error(
                "Meta API %s %s failed: status=%s body=%s",
                resp.request.method, url, resp.status_code, resp.text,
            )
        raise_for_status(resp)
        return resp.json()

    async def create_text_container(self, text: str, reply_to_id: Optional[str] = None) -> str:
        if not text or not text.strip():
            raise ValueError("Text content is empty — cannot create a TEXT container without text.")
        uid = await self.user_id
        data = {
            "media_type": "TEXT",
            "text": text[:settings.text_post_limit],
        }
        if reply_to_id:
            data["reply_to_id"] = reply_to_id
        result = await self._post(f"{uid}/threads", data=data)
        return result.get("id")

    async def create_image_container(self, image_url: str, text: Optional[str] = None) -> str:
        if not image_url:
            raise ValueError("Image URL is empty — cannot create an IMAGE container without a valid image_url.")
        uid = await self.user_id
        data = {
            "media_type": "IMAGE",
            "image_url": image_url,
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{uid}/threads", data=data)
        return result.get("id")

    async def create_video_container(self, video_url: str, text: Optional[str] = None) -> str:
        uid = await self.user_id
        data = {
            "media_type": "VIDEO",
            "video_url": video_url,
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{uid}/threads", data=data)
        return result.get("id")

    async def create_carousel_container(self, children: list[str], text: Optional[str] = None) -> str:
        uid = await self.user_id
        data = {
            "media_type": "CAROUSEL",
            "children": ",".join(children),
        }
        if text:
            data["text"] = text[:settings.text_post_limit]
        result = await self._post(f"{uid}/threads", data=data)
        return result.get("id")

    async def publish_container(self, container_id: str) -> str:
        uid = await self.user_id
        data = {
            "creation_id": container_id,
        }
        result = await self._post(f"{uid}/threads_publish", data=data)
        return result.get("id")

    async def get_container_status(self, container_id: str) -> dict:
        return await self._get(container_id, params={"fields": "status,error_code,error_message"})

    async def get_post(self, threads_post_id: str) -> dict:
        return await self._get(threads_post_id, params={"fields": "id,text,media_type,timestamp,permalink"})

    async def get_user_profile(self, user_id: str = None) -> dict:
        uid = user_id or settings.threads_app_id
        return await self._get(uid, params={"fields": "id,username,name,threads_profile_picture_url"})

    async def get_user_media(self, limit: int = 25) -> list:
        uid = await self.user_id
        result = await self._get(f"{uid}/threads", params={
            "fields": "id,text,media_type,timestamp,permalink", "limit": limit,
        })
        return result.get("data", [])

    async def get_insights(self, threads_post_id: str, metrics: str = "views,likes,replies,reposts") -> dict:
        """Get post insights/metrics. Returns flat dict {views: N, likes: N, ...}."""
        raw = await self._get(f"{threads_post_id}/insights", params={"metric": metrics})
        result = {}
        for item in raw.get("data", []):
            name = item.get("name")
            values = item.get("values", [])
            if name and values:
                result[name] = values[0].get("value", 0)
        return result

    async def reply_to_post(self, post_id: str, message: str) -> str:
        """
        Post a reply to a Threads post: create a text container with
        reply_to_id, then publish it.

        Returns the reply's threads ID.
        """
        container_id = await self.create_text_container(message, reply_to_id=post_id)
        return await self.publish_container(container_id)

    async def search_posts(self, keyword: str, limit: int = 50) -> list[dict]:
        """
        Search public Threads posts by keyword.
        Requires threads_keyword_search permission.

        Returns list of dicts with fields:
          id, text, username, user_id, media_type, timestamp,
          like_count, reply_count, repost_count
        """
        uid = await self.user_id
        result = await self._get(
            f"{uid}/threads_search",
            params={
                "q": keyword,
                "limit": min(limit, 50),
                "fields": "id,text,username,user_id,media_type,timestamp,like_count,reply_count,repost_count",
            },
        )
        return result.get("data", [])
