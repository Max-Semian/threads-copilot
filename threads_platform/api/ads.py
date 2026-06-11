import logging
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional, List

from db.database import get_db
from services.ads_manager import AdsManager
from models.ad_campaign import AdCampaign, CampaignObjective, CampaignStatus
from config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ads", tags=["ads"])


class CampaignCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    objective: CampaignObjective
    budget_daily: float = Field(..., ge=5.0)
    targeting: Optional[dict] = None
    is_ab_test: bool = False
    roas_target: Optional[float] = None
    max_cpa: Optional[float] = None


class CampaignResponse(BaseModel):
    id: int
    name: str
    objective: CampaignObjective
    status: CampaignStatus
    budget_daily: Optional[float]
    is_ab_test: bool
    impressions: int
    clicks: int
    spend: float
    leads_count: int
    cpa: Optional[float]
    roas: Optional[float]
    meta_campaign_id: Optional[str]

    class Config:
        from_attributes = True


class StatusUpdate(BaseModel):
    status: CampaignStatus


def get_ads_manager(db: Session = Depends(get_db)):
    return AdsManager(db)


@router.post("/campaigns", response_model=CampaignResponse)
async def create_campaign(data: CampaignCreate, db: Session = Depends(get_db)):
    """Create a new ad campaign (campaign + ad set + ad) via Meta Marketing API."""
    if not settings.meta_access_token or not settings.meta_ad_account_id:
        raise HTTPException(status_code=400, detail="Meta Marketing API not configured")

    mgr = AdsManager(db)
    try:
        campaign = mgr.create_campaign(
            name=data.name,
            objective=data.objective,
            budget_daily=data.budget_daily,
            targeting=data.targeting,
            is_ab_test=data.is_ab_test,
            roas_target=data.roas_target,
            max_cpa=data.max_cpa,
        )
        return campaign
    except Exception as e:
        logger.error(f"Campaign creation failed: {e}")
        raise HTTPException(status_code=500, detail=f"Campaign creation failed: {str(e)[:200]}")
    finally:
        mgr.close()


@router.get("/campaigns", response_model=List[CampaignResponse])
async def list_campaigns(
    status: Optional[CampaignStatus] = None,
    db: Session = Depends(get_db),
):
    """List all ad campaigns."""
    mgr = AdsManager(db)
    try:
        return mgr.list_campaigns(status)
    finally:
        mgr.close()


@router.get("/campaigns/{campaign_id}", response_model=CampaignResponse)
async def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    """Get a single campaign by ID."""
    campaign = db.query(AdCampaign).filter(AdCampaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.patch("/campaigns/{campaign_id}/status", response_model=CampaignResponse)
async def update_campaign_status(campaign_id: int, data: StatusUpdate, db: Session = Depends(get_db)):
    """Pause or activate a campaign."""
    mgr = AdsManager(db)
    try:
        campaign = mgr.update_status(campaign_id, data.status)
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found")
        return campaign
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)[:200])
    finally:
        mgr.close()


@router.get("/campaigns/{campaign_id}/insights")
async def get_campaign_insights(campaign_id: int, db: Session = Depends(get_db)):
    """Get performance insights for a campaign from Meta API."""
    mgr = AdsManager(db)
    try:
        insights = mgr.get_insights(campaign_id)
        if insights is None:
            campaign = db.query(AdCampaign).filter(AdCampaign.id == campaign_id).first()
            if not campaign:
                raise HTTPException(status_code=404, detail="Campaign not found")
            return {"detail": "No insights available yet"}
        return insights
    finally:
        mgr.close()


@router.post("/optimize")
async def run_auto_optimize(db: Session = Depends(get_db)):
    """Manually trigger auto-optimization (pause high CPA, scale good ROAS)."""
    mgr = AdsManager(db)
    try:
        mgr.auto_optimize()
        return {"status": "optimization complete"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)[:200])
    finally:
        mgr.close()