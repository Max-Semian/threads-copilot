import logging
import csv
from datetime import datetime
from io import StringIO
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db.database import get_db
from models.lead import Lead, LeadStatus, LeadSource

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/leads", tags=["leads"])


class LeadResponse(BaseModel):
    id: int
    source: LeadSource
    threads_user_id: Optional[str] = None
    username: Optional[str] = None
    post_id: Optional[int] = None
    trigger_text: Optional[str] = None
    status: Optional[LeadStatus] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


@router.get("/", response_model=List[LeadResponse])
async def list_leads(
    status: LeadStatus = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Lead)
    if status:
        query = query.filter(Lead.status == status)
    return query.order_by(Lead.created_at.desc()).limit(limit).all()


@router.patch("/{lead_id}/status")
async def update_lead_status(lead_id: int, new_status: LeadStatus, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.status = new_status
    db.commit()
    return {"id": lead.id, "status": new_status}


@router.get("/export.csv")
async def export_leads_csv(db: Session = Depends(get_db)):
    leads = db.query(Lead).order_by(Lead.created_at.desc()).all()
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "source", "threads_user_id", "username", "trigger_text", "status", "created_at"])
    for l in leads:
        writer.writerow([l.id, l.source.value, l.threads_user_id, l.username, l.trigger_text, l.status.value, l.created_at])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads.csv"},
    )