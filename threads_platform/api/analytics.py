import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from datetime import date, timedelta, datetime
from typing import Optional

from db.database import get_db
from models.post import Post, PostStatus
from models.post_metric import PostMetric
from models.ad_campaign import AdCampaign, CampaignStatus
from services.token_manager import TokenManager
from services.threads_client import ThreadsClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.post("/sync", response_model=dict)
async def sync_analytics(db: Session = Depends(get_db)):
    """Fetch insights from Threads API for all published posts and save metrics."""
    posts = db.query(Post).filter(
        Post.status == PostStatus.PUBLISHED,
        Post.threads_post_id.isnot(None),
    ).all()

    token_mgr = TokenManager(db)
    token = token_mgr.get_active_token()
    if not token:
        raise HTTPException(status_code=401, detail="No valid access token")

    client = ThreadsClient(token)
    synced = 0
    errors = 0

    for post in posts:
        try:
            insights = await client.get_insights(post.threads_post_id)
            today = date.today()

            metric = PostMetric(
                post_id=post.id,
                date=today,
                views=insights.get("views", 0),
                likes=insights.get("likes", 0),
                replies=insights.get("replies", 0),
                reposts=insights.get("reposts", 0),
            )
            db.add(metric)
            synced += 1
        except Exception as e:
            logger.warning(f"Failed to sync post {post.id}: {e}")
            errors += 1

    db.commit()
    await client.close()
    return {"synced": synced, "errors": errors}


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
        db.query(PostMetric.post_id, Post.title, Post.text, func.sum(metric_col).label("value"))
        .join(Post, Post.id == PostMetric.post_id)
        .filter(PostMetric.date >= since)
        .group_by(PostMetric.post_id, Post.title, Post.text)
        .order_by(desc(func.sum(metric_col)))
        .limit(limit)
        .all()
    )
    return [
        {"post_id": r.post_id, "title": r.title or "", "text": r.text[:100] if r.text else "", metric: r.value}
        for r in results
    ]


@router.get("/ads", response_model=dict)
async def get_ads_analytics(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
):
    """Get aggregated ad campaign analytics for the period."""
    from sqlalchemy import func as sa_func
    since = date.today() - timedelta(days=days)
    stats = (
        db.query(
            sa_func.sum(AdCampaign.impressions).label("impressions"),
            sa_func.sum(AdCampaign.clicks).label("clicks"),
            sa_func.sum(AdCampaign.spend).label("spend"),
            sa_func.sum(AdCampaign.leads_count).label("leads_count"),
            sa_func.count(AdCampaign.id).label("campaigns"),
        )
        .filter(AdCampaign.created_at >= since)
        .first()
    )
    impressions = stats.impressions or 0
    clicks = stats.clicks or 0
    spend = stats.spend or 0.0
    leads = stats.leads_count or 0
    campaigns = stats.campaigns or 0

    return {
        "period_days": days,
        "campaigns": campaigns,
        "impressions": impressions,
        "clicks": clicks,
        "ctr": round(clicks / impressions * 100, 2) if impressions else 0,
        "spend": round(spend, 2),
        "cpc": round(spend / clicks, 2) if clicks else 0,
        "cpm": round(spend / impressions * 1000, 2) if impressions else 0,
        "leads": leads,
        "cost_per_lead": round(spend / leads, 2) if leads else 0,
    }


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

    total_replies = (
        db.query(func.sum(PostMetric.replies))
        .filter(PostMetric.date >= last_7d)
        .scalar()
        or 0
    )

    total_leads = 0

    return {
        "published_posts": total_posts,
        "pending_posts": pending_posts,
        "views_last_7d": total_views,
        "replies_last_7d": total_replies,
        "total_leads": total_leads,
    }