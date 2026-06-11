from sqlalchemy import Column, Integer, String, Text, Float, DateTime, Boolean, Enum as SAEnum
from .base import Base, TimestampMixin
import enum


class CampaignObjective(str, enum.Enum):
    AWARENESS = "AWARENESS"
    TRAFFIC = "TRAFFIC"
    LEADS = "LEAD_GENERATION"
    CONVERSIONS = "CONVERSIONS"


class CampaignStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class AdCampaign(Base, TimestampMixin):
    __tablename__ = "ad_campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    objective = Column(SAEnum(CampaignObjective), nullable=False)
    budget_daily = Column(Float, nullable=True)
    budget_lifetime = Column(Float, nullable=True)
    targeting = Column(Text, nullable=True)  # JSON: geo, age, interests, lookalike
    status = Column(SAEnum(CampaignStatus), default=CampaignStatus.ACTIVE)
    is_ab_test = Column(Boolean, default=False)
    roas_target = Column(Float, nullable=True)
    max_cpa = Column(Float, nullable=True)

    # Meta IDs
    meta_campaign_id = Column(String(255), nullable=True, unique=True)
    meta_adset_id = Column(String(255), nullable=True)
    meta_ad_id = Column(String(255), nullable=True)

    # Performance (cached from API)
    impressions = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    spend = Column(Float, default=0.0)
    leads_count = Column(Integer, default=0)
    cpa = Column(Float, nullable=True)
    roas = Column(Float, nullable=True)
