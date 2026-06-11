from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SAEnum
from .base import Base, TimestampMixin
import enum


class LeadStatus(str, enum.Enum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    WON = "won"
    LOST = "lost"


class LeadSource(str, enum.Enum):
    WEBHOOK = "webhook"
    LEAD_FORM = "lead_form"
    MANUAL = "manual"


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(SAEnum(LeadSource), nullable=False)
    threads_user_id = Column(String(255), nullable=True)
    username = Column(String(255), nullable=True)
    post_id = Column(Integer, nullable=True)
    trigger_text = Column(Text, nullable=True)
    status = Column(SAEnum(LeadStatus), default=LeadStatus.NEW)
    notes = Column(Text, nullable=True)