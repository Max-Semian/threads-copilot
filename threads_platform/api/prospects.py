import csv
import io
import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db
from models.prospect import Prospect, ProspectStatus, IntentLevel
from models.outreach import OutreachAttempt, OutreachStatus
from config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/prospects", tags=["prospects"])


@router.get("/")
async def list_prospects(
    status: Optional[str] = Query(None, description="Filter by status"),
    intent_level: Optional[str] = Query(None, description="Filter by intent level (hot/warm/cold)"),
    score_min: Optional[int] = Query(None, description="Minimum score"),
    search: Optional[str] = Query(None, description="Search by username or keyword"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    query = db.query(Prospect)

    if status:
        query = query.filter(Prospect.status == ProspectStatus(status))
    if intent_level:
        query = query.filter(Prospect.intent_level == IntentLevel(intent_level))
    if score_min is not None:
        query = query.filter(Prospect.score >= score_min)
    if search:
        search_like = f"%{search}%"
        query = query.filter(
            (Prospect.username.ilike(search_like)) | (Prospect.trigger_keyword.ilike(search_like)) | (Prospect.trigger_post_text.ilike(search_like))
        )

    total = query.count()
    query = query.order_by(Prospect.score.desc(), Prospect.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    prospects = query.all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "results": [
            {
                "id": p.id,
                "threads_user_id": p.threads_user_id,
                "username": p.username,
                "bio": p.bio,
                "follower_count": p.follower_count,
                "trigger_keyword": p.trigger_keyword,
                "trigger_keyword_category": p.trigger_keyword_category,
                "trigger_post_text": p.trigger_post_text[:200] if p.trigger_post_text else None,
                "trigger_language": p.trigger_language,
                "score": p.score,
                "intent_level": p.intent_level.value if p.intent_level else None,
                "status": p.status.value if p.status else None,
                "outreach_count": p.outreach_count,
                "last_contacted_at": p.last_contacted_at.isoformat() if p.last_contacted_at else None,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in prospects
        ],
    }


@router.get("/stats")
async def prospect_stats(db: Session = Depends(get_db)):
    """Dashboard stats for prospects."""
    total = db.query(Prospect).count()
    hot = db.query(Prospect).filter(Prospect.intent_level == IntentLevel.HOT).count()
    warm = db.query(Prospect).filter(Prospect.intent_level == IntentLevel.WARM).count()
    cold = db.query(Prospect).filter(Prospect.intent_level == IntentLevel.COLD).count()
    contacted = db.query(Prospect).filter(Prospect.status == ProspectStatus.CONTACTED).count()
    converted = db.query(Prospect).filter(Prospect.status == ProspectStatus.CONVERTED).count()

    return {
        "total": total,
        "hot": hot,
        "warm": warm,
        "cold": cold,
        "contacted": contacted,
        "converted": converted,
    }


@router.get("/{prospect_id}")
async def get_prospect(prospect_id: int, db: Session = Depends(get_db)):
    prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")

    outreach_attempts = (
        db.query(OutreachAttempt)
        .filter(OutreachAttempt.prospect_id == prospect_id)
        .order_by(OutreachAttempt.created_at.desc())
        .all()
    )

    return {
        "prospect": {
            "id": prospect.id,
            "threads_user_id": prospect.threads_user_id,
            "username": prospect.username,
            "bio": prospect.bio,
            "follower_count": prospect.follower_count,
            "trigger_keyword": prospect.trigger_keyword,
            "trigger_keyword_category": prospect.trigger_keyword_category,
            "trigger_post_id": prospect.trigger_post_id,
            "trigger_post_text": prospect.trigger_post_text,
            "trigger_post_replies_count": prospect.trigger_post_replies_count,
            "trigger_language": prospect.trigger_language,
            "score": prospect.score,
            "score_breakdown": json.loads(prospect.score_breakdown) if prospect.score_breakdown else None,
            "intent_level": prospect.intent_level.value if prospect.intent_level else None,
            "status": prospect.status.value if prospect.status else None,
            "outreach_count": prospect.outreach_count,
            "last_contacted_at": prospect.last_contacted_at.isoformat() if prospect.last_contacted_at else None,
            "created_at": prospect.created_at.isoformat() if prospect.created_at else None,
            "updated_at": prospect.updated_at.isoformat() if prospect.updated_at else None,
        },
        "outreach_history": [
            {
                "id": oa.id,
                "post_id": oa.post_id,
                "reply_text": oa.reply_text,
                "status": oa.status.value if oa.status else None,
                "threads_reply_id": oa.threads_reply_id,
                "sent_at": oa.sent_at.isoformat() if oa.sent_at else None,
                "created_at": oa.created_at.isoformat() if oa.created_at else None,
            }
            for oa in outreach_attempts
        ],
    }


@router.patch("/{prospect_id}/status")
async def update_prospect_status(prospect_id: int, body: dict, db: Session = Depends(get_db)):
    prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")

    status_str = body.get("status")
    if status_str:
        prospect.status = ProspectStatus(status_str)

    db.commit()
    return {"status": "ok", "new_status": prospect.status.value if prospect.status else None}


@router.get("/export.csv")
async def export_prospects_csv(
    status: Optional[str] = Query(None),
    intent_level: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(Prospect)
    if status:
        query = query.filter(Prospect.status == ProspectStatus(status))
    if intent_level:
        query = query.filter(Prospect.intent_level == IntentLevel(intent_level))

    prospects = query.order_by(Prospect.score.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "username", "bio", "follower_count", "trigger_keyword", "category", "score", "intent_level", "status", "outreach_count", "created_at"])
    for p in prospects:
        writer.writerow([
            p.id, p.username, p.bio, p.follower_count,
            p.trigger_keyword, p.trigger_keyword_category,
            p.score, p.intent_level.value if p.intent_level else "",
            p.status.value if p.status else "",
            p.outreach_count,
            p.created_at.isoformat() if p.created_at else "",
        ])

    from fastapi.responses import StreamingResponse
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=prospects.csv"},
    )