import enum
from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SAEnum, Boolean
from sqlalchemy.sql import func
from .base import Base


class ProspectStatus(str, enum.Enum):
    NEW = "new"
    REVIEW = "review"
    APPROVED = "approved"
    CONTACTED = "contacted"
    CONVERTED = "converted"
    IGNORED = "ignored"


class IntentLevel(str, enum.Enum):
    HOT = "hot"
    WARM = "warm"
    COLD = "cold"


class Prospect(Base):
    __tablename__ = "prospects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    threads_user_id = Column(String(255), nullable=False, index=True)
    username = Column(String(255), nullable=True)
    bio = Column(Text, nullable=True)
    follower_count = Column(Integer, default=0)

    # Trigger info
    trigger_keyword = Column(String(255), nullable=False)
    trigger_keyword_category = Column(String(50), nullable=True)
    trigger_post_id = Column(String(255), nullable=False)
    trigger_post_text = Column(Text, nullable=True)
    trigger_post_replies_count = Column(Integer, default=0)
    trigger_language = Column(String(10), default="en")

    # Scoring
    score = Column(Integer, default=0)
    score_breakdown = Column(Text, nullable=True)  # JSON: {"explicit_hire": 35, "platform_pain": 30, ...}
    intent_level = Column(SAEnum(IntentLevel), default=IntentLevel.COLD)

    # Status & tracking
    status = Column(SAEnum(ProspectStatus), default=ProspectStatus.NEW, index=True)
    outreach_count = Column(Integer, default=0)
    last_contacted_at = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())