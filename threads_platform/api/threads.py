import logging
import os
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, UploadFile, File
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
    title: Optional[str] = None
    text: Optional[str] = None
    image_prompt: Optional[str] = None
    image_url: Optional[str] = None
    status: PostStatus
    threads_post_id: Optional[str] = None
    published_at: Optional[str] = None
    created_at: Optional[str] = None

    class Config:
        from_attributes = True


def get_token_manager(db: Session = Depends(get_db)):
    return TokenManager(db)


class PostUpdate(BaseModel):
    text: Optional[str] = None
    image_prompt: Optional[str] = None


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
        if post_data.post_type == PostType.TEXT:
            container_id = await client.create_text_container(post_data.text)
        elif post_data.post_type == PostType.IMAGE:
            if not post_data.image_url:
                raise HTTPException(status_code=400, detail="image_url required for IMAGE post")
            container_id = await client.create_image_container(post_data.image_url, post_data.text)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported post_type: {post_data.post_type}")

        threads_post_id = await retry_with_backoff(
            client.publish_container, container_id,
            max_retries=3, base_delay=2.0,
        )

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
    posts = (
        db.query(Post)
        .filter(Post.status == PostStatus.PENDING)
        .order_by(Post.created_at.desc())
        .all()
    )
    return [_post_to_response(p) for p in posts]


@router.patch("/{post_id}", response_model=PostResponse)
async def update_post(post_id: int, data: PostUpdate, db: Session = Depends(get_db)):
    """Update post text and/or image_prompt."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if data.text is not None:
        post.text = data.text[:settings.text_post_limit]
    if data.image_prompt is not None:
        post.image_prompt = data.image_prompt
    db.commit()
    db.refresh(post)
    return _post_to_response(post)


@router.post("/{post_id}/upload-image")
async def upload_post_image(post_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Receive an image file from the bot worker and save to local disk."""
    images_dir = "/frontend/images"
    os.makedirs(images_dir, exist_ok=True)
    file_path = os.path.join(images_dir, f"{post_id}.png")
    content = await file.read()
    with open(file_path, "wb") as f:
        f.write(content)
    public_url = f"/images/{post_id}.png"
    logger.info(f"Image uploaded for post {post_id}: {file_path}")
    return {"url": public_url}


@router.post("/{post_id}/generate-image", response_model=dict)
async def generate_post_image(post_id: int, db: Session = Depends(get_db)):
    """Generate an image for an existing post using Imagen."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if not post.image_prompt:
        raise HTTPException(status_code=400, detail="Post has no image_prompt")

    from services.image_gen import ImageGenerator
    gen = ImageGenerator()
    url = gen.generate(post.image_prompt, post.id)
    if not url:
        raise HTTPException(status_code=500, detail="Image generation failed")

    post.image_url = url
    post.post_type = PostType.IMAGE
    db.commit()
    return {"id": post.id, "image_url": url, "status": "image_generated"}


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
    """Publish an existing approved/failed post to Threads."""
    post = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    if post.status not in (PostStatus.APPROVED, PostStatus.PENDING, PostStatus.FAILED):
        raise HTTPException(status_code=400, detail=f"Post status is {post.status.value}, expected 'approved' or 'pending'")

    token_mgr = get_token_manager(db)
    token = token_mgr.check_and_refresh()
    if not token:
        raise HTTPException(status_code=401, detail="No valid access token")

    client = ThreadsClient(token)
    try:
        if post.post_type == PostType.TEXT:
            container_id = await client.create_text_container(post.text)
        elif post.post_type == PostType.IMAGE:
            container_id = await client.create_image_container(post.image_url, post.text)
        elif post.post_type == PostType.VIDEO:
            container_id = await client.create_video_container(post.image_url, post.text)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported post_type: {post.post_type}")

        threads_post_id = await retry_with_backoff(
            client.publish_container, container_id,
            max_retries=3, base_delay=2.0,
        )

        post.status = PostStatus.PUBLISHED
        post.threads_post_id = threads_post_id
        post.published_at = __import__("datetime").datetime.utcnow()
        db.commit()

        return {"id": post.id, "container_id": container_id, "threads_post_id": threads_post_id, "status": "published"}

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
    return _post_to_response(post)


@router.get("/", response_model=List[PostResponse])
async def list_posts(status: Optional[PostStatus] = None, db: Session = Depends(get_db)):
    query = db.query(Post)
    if status:
        query = query.filter(Post.status == status)
    posts = query.order_by(Post.created_at.desc()).limit(200).all()
    return [_post_to_response(p) for p in posts]


def _post_to_response(post) -> PostResponse:
    """Convert SQLAlchemy Post to Pydantic PostResponse, handling datetime."""
    return PostResponse(
        id=post.id,
        title=post.title,
        text=post.text,
        image_prompt=post.image_prompt,
        image_url=post.image_url,
        status=post.status,
        threads_post_id=post.threads_post_id,
        published_at=_dt_str(post.published_at),
        created_at=_dt_str(post.created_at),
    )


def _dt_str(dt) -> Optional[str]:
    return dt.isoformat() if dt else None
