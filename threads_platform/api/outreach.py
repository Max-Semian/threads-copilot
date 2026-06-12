"""
Outreach API — send manual replies, manage outreach attempts.
"""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db
from models.prospect import Prospect, ProspectStatus
from models.outreach import OutreachAttempt, OutreachStatus
from services.threads_client import ThreadsClient
from services.token_manager import TokenManager
from services.prospect_hunter import ProspectHunter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/outreach", tags=["outreach"])


@router.post("/send")
async def send_reply(body: dict, db: Session = Depends(get_db)):
    """
    Send a manual reply to a prospect's post.
    Body: { prospect_id: int, reply_text: str }
    """
    prospect_id = body.get("prospect_id")
    reply_text = body.get("reply_text", "").strip()

    if not prospect_id or not reply_text:
        raise HTTPException(status_code=400, detail="prospect_id and reply_text are required")

    if len(reply_text) > 500:
        raise HTTPException(status_code=400, detail="Reply text must be 500 characters or less")

    prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect not found")

    # Get token
    token_mgr = TokenManager(db)
    token = token_mgr.check_and_refresh()
    if not token:
        raise HTTPException(status_code=503, detail="No valid access token")

    # Create outreach attempt
    outreach = OutreachAttempt(
        prospect_id=prospect.id,
        post_id=prospect.trigger_post_id,
        reply_text=reply_text,
        status=OutreachStatus.APPROVED,
    )
    db.add(outreach)
    db.commit()
    db.refresh(outreach)

    # Post reply via Threads API
    client = ThreadsClient(token)
    try:
        import asyncio
        async def _post():
            return await client.reply_to_post(prospect.trigger_post_id, reply_text)

        threads_reply_id = asyncio.run(_post())

        # Update records
        outreach.status = OutreachStatus.SENT
        outreach.threads_reply_id = threads_reply_id
        outreach.sent_at = datetime.utcnow()

        prospect.status = ProspectStatus.CONTACTED
        prospect.outreach_count = (prospect.outreach_count or 0) + 1
        prospect.last_contacted_at = datetime.utcnow()

        db.commit()

        return {
            "status": "sent",
            "threads_reply_id": threads_reply_id,
            "prospect_id": prospect.id,
        }
    except Exception as e:
        logger.error(f"Failed to post reply for prospect {prospect_id}: {e}")
        outreach.status = OutreachStatus.REJECTED
        db.commit()
        raise HTTPException(status_code=502, detail=f"Failed to send reply: {str(e)[:200]}")
    finally:
        await client.close()


@router.get("/")
async def list_outreach(
    prospect_id: int = None,
    status: str = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    query = db.query(OutreachAttempt)
    if prospect_id:
        query = query.filter(OutreachAttempt.prospect_id == prospect_id)
    if status:
        query = query.filter(OutreachAttempt.status == OutreachStatus(status))

    total = query.count()
    query = query.order_by(OutreachAttempt.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "results": [
            {
                "id": oa.id,
                "prospect_id": oa.prospect_id,
                "post_id": oa.post_id,
                "reply_text": oa.reply_text,
                "status": oa.status.value if oa.status else None,
                "threads_reply_id": oa.threads_reply_id,
                "sent_at": oa.sent_at.isoformat() if oa.sent_at else None,
                "created_at": oa.created_at.isoformat() if oa.created_at else None,
            }
            for oa in query.all()
        ],
    }