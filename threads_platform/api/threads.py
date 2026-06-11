import logging
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional, List

from db.database import get_db
from services.token_manager import TokenManager
from services.threads_client import ThreadsClient
from services.content_gen import ContentGenerator
from services.retry import retry_with_backoff
from models.post import Post, PostStatus, PostType
from models.post_metric import PostMetric
from config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/posts", tags=["posts"])


class PostCreate(BaseModel):
    text: str = Field(..., max_length=500)
    image_url: Optional[str] = None
    post_type: PostType = PostType.TEXT


class PostResponse(BaseModel):
    id: int
    text: Optional[str]
    status: PostStatus
    threads_post_id: Optional[str]
    scheduled_at: Optional[str]
    published_at: Optional[str]

    class Config:
        from_attributes = True


def get_token_manager(db: Session = Depends(get_db)):
    return TokenManager(db)


class GenerateRequest(BaseModel):
    count: int = Field(10, ge=1, le=25)
    regenerate_id: Optional[int] = None


@router.post("/generate", response_model=dict)
async def generate_posts(req: GenerateRequest, db: Session = Depends(get_db)):
    """Generate a batch of posts via Gemini Flash or regenerate one."""
    gen = ContentGenerator(db)
    try:
        if req.regenerate_id:
            post = gen.regenerate_one(req.regenerate_id)
            if not post:
                raise HTTPException(status_code=404, detail="Post not found for regeneration")
            return {"id": post.id, "title": post.title, "status": "regenerated"}
        else:
            posts = gen.generate_and_save(count=req.count)
            return {
                "count": len(posts),
                "posts": [{"id": p.id, "title": p.title, "status": p.status.value} for p in posts],
            }
    except Exception as e:
        logger.error(f"Generate failed: {e}")
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")
    finally:
        gen.close()


@router.post("/publish", response_model=dict)
async def publish_post(post_data: PostCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Create container and publish immediately."""
    token_mgr = get_token_manager(db)
    token = token_mgr.check_and_refresh()
    if not token:
        raise HTTPException(status_code=401, detail="No valid access token")

    client = ThreadsClient(token)

    try:
        # Step 1: Create container
        if post_data.post_type == PostType.TEXT:
            container_id = await client.create_text_container(post_data.text)
        elif post_data.post_type == PostType.IMAGE:
            if not post_data.image_url:
                raise HTTPException(status_code=400, detail="image_url required for IMAGE post")
            container_id = await client.create_image_container(post_data.image_url, post_data.text)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported post_type: {post_data.post_type}")

        # Step 2: Publish with retry (3 attempts, exponential backoff)
        threads_post_id = await retry_with_backoff(
            client.publish_container, container_id,
            max_retries=3, base_delay=2.0,
        )

        # Save to DB
        post = Post(
            text=post_data.text,
            image_url=post_data.image_url,
            post_type=post_data.post_type,
            status=PostStatus.PUBLISHED,
            threads_post_id=threads_post_id,
            published_at=__import__("datetime").datetime.utcnow(),
        )
        db.add(post)
        db.commit()

        return {"container_id": container_id, "threads_post_id": threads_post_id, "status": "published"}

    except Exception as e:
        logger.error(f"Publish failed after retries: {e}")
        raise HTTPException(status_code=500, detail=f"Publish failed: {str(e)}")
    finally:
        await client.close()


@router.post("/schedule", response_model=dict)
async def schedule_post(post_data: PostCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Create post entry with pending status for later review/approval."""
    post = Post(
        text=post_data.text,
        image_url=post_data.image_url,
        post_type=post_data.post_type,
        status=PostStatus.PENDING,
    )
    db.add(post)
    db.commit()
    return {"id": post.id, "status": "pending"}


@router.get("/pending", response_model=List[PostResponse])
async def get_pending_posts(db: Session = Depends(get_db)):
    posts = db.query(Post).filter(Post.status == PostStatus.PENDING).all()
    return posts


@router.patch("/{post_id}/approve", response_model=dict)
async def approve_post(post_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    post.status = PostStatus.APPROVED
    db.commit()
    return {"id": post.id, "status": "approved"}


@router.patch("/{post_id}/reject", response_model=dict)
async def reject_post(post_id: int, db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    post.status = PostStatus.REJECTED
    db.commit()
    return {"id": post.id, "status": "rejected"}


@router.post("/{post_id}/publish", response_model=dict)
async def publish_post_from_db(post_id: int, db: Session = Depends(get_db)):
    """
    Publish an existing approved post from the database immediately.
    Matches the plan: POST /posts/{id}/publish
    """
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if post.status != PostStatus.APPROVED and post.status != PostStatus.PENDING:
        raise HTTPException(status_code=400, detail=f"Post status is {post.status.value}, expected 'approved' or 'pending'")

    token_mgr = get_token_manager(db)
    token = token_mgr.check_and_refresh()
    if not token:
        raise HTTPException(status_code=401, detail="No valid access token")

    client = ThreadsClient(token)
    try:
        # Step 1: Create container
        if post.post_type == PostType.TEXT:
            container_id = await client.create_text_container(post.text)
        elif post.post_type == PostType.IMAGE:
            container_id = await client.create_image_container(post.image_url, post.text)
        elif post.post_type == PostType.VIDEO:
            container_id = await client.create_video_container(post.image_url, post.text)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported post_type: {post.post_type}")

        # Step 2: Publish with retry (3 attempts, exponential backoff)
        threads_post_id = await retry_with_backoff(
            client.publish_container, container_id,
            max_retries=3, base_delay=2.0,
        )

        post.status = PostStatus.PUBLISHED
        post.threads_post_id = threads_post_id
        post.published_at = __import__("datetime").datetime.utcnow()
        db.commit()

        return {
            "id": post.id,
            "container_id": container_id,
            "threads_post_id": threads_post_id,
            "status": "published",
        }

    except Exception as e:
        post.status = PostStatus.FAILED
        db.commit()
        logger.error(f"Publish post {post_id} failed after retries: {e}")
        raise HTTPException(status_code=500, detail=f"Publish failed: {str(e)}")
    finally:
        await client.close()


@router.get("/{post_id}", response_model=PostResponse)
async def get_post(post_id: int, db: Session = Depends(get_db)):
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return post


@router.get("/", response_model=List[PostResponse])
async def list_posts(status: Optional[PostStatus] = None, db: Session = Depends(get_db)):
    query = db.query(Post)
    if status:
        query = query.filter(Post.status == status)
    return query.order_by(Post.created_at.desc()).limit(50).all()