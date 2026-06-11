import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from datetime import date, timedelta
from typing import Optional

from db.database import get_db
from models.post import Post, PostStatus
from models.post_metric import PostMetric
from services.token_manager import TokenManager
from services.threads_client import ThreadsClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/posts", response_model=list)
async def get_post_metrics(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
):
    """Get aggregated metrics for all published posts."""
    since = date.today() - timedelta(days=days)
    metrics = (
        db.query(
            PostMetric.post_id,
            Post.text,
            func.sum(PostMetric.views).label("views"),
            func.sum(PostMetric.likes).label("likes"),
            func.sum(PostMetric.replies).label("replies"),
            func.sum(PostMetric.reposts).label("reposts"),
            func.sum(PostMetric.quotes).label("quotes"),
            func.sum(PostMetric.reach).label("reach"),
            func.sum(PostMetric.clicks).label("clicks"),
        )
        .join(Post, Post.id == PostMetric.post_id)
        .filter(PostMetric.date >= since)
        .group_by(PostMetric.post_id, Post.text)
        .order_by(desc(func.sum(PostMetric.views)))
        .limit(20)
        .all()
    )
    return [
        {
            "post_id": m.post_id,
            "text": m.text[:100] if m.text else "",
            "views": m.views,
            "likes": m.likes,
            "replies": m.replies,
            "reposts": m.reposts,
            "quotes": m.quotes,
            "reach": m.reach,
            "clicks": m.clicks,
        }
        for m in metrics
    ]


@router.get("/top")
async def get_top_posts(
    metric: str = Query("views", regex="^(views|likes|replies|reposts|clicks)$"),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Get top posts by specified metric."""
    since = date.today() - timedelta(days=30)
    metric_col = getattr(PostMetric, metric)
    results = (
        db.query(PostMetric.post_id, Post.text, func.sum(metric_col).label("value"))
        .join(Post, Post.id == PostMetric.post_id)
        .filter(PostMetric.date >= since)
        .group_by(PostMetric.post_id, Post.text)
        .order_by(desc(func.sum(metric_col)))
        .limit(limit)
        .all()
    )
    return [
        {"post_id": r.post_id, "text": r.text[:100] if r.text else "", metric: r.value}
        for r in results
    ]


@router.get("/summary")
async def get_summary(db: Session = Depends(get_db)):
    """Quick summary dashboard data."""
    total_posts = db.query(func.count(Post.id)).filter(Post.status == PostStatus.PUBLISHED).scalar()
    pending_posts = db.query(func.count(Post.id)).filter(Post.status == PostStatus.PENDING).scalar()

    last_7d = date.today() - timedelta(days=7)
    total_views = (
        db.query(func.sum(PostMetric.views))
        .filter(PostMetric.date >= last_7d)
        .scalar()
        or 0
    )

    total_leads = 0  # will be replaced by actual lead count

    return {
        "published_posts": total_posts,
        "pending_posts": pending_posts,
        "views_last_7d": total_views,
        "total_leads": total_leads,
    }