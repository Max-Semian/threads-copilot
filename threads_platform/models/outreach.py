import enum
from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SAEnum, ForeignKey
from sqlalchemy.sql import func
from .base import Base


class OutreachStatus(str, enum.Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    SENT = "sent"
    REJECTED = "rejected"


class OutreachAttempt(Base):
    __tablename__ = "outreach_attempts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    prospect_id = Column(Integer, ForeignKey("prospects.id"), nullable=False, index=True)
    post_id = Column(String(255), nullable=False, comment="Target Threads post ID")

    # Reply content (manual human input)
    reply_text = Column(Text, nullable=True)

    # Status tracking
    status = Column(SAEnum(OutreachStatus), default=OutreachStatus.DRAFT, index=True)
    threads_reply_id = Column(String(255), nullable=True, comment="Threads API reply ID after sent")

    # Timestamps
    sent_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())