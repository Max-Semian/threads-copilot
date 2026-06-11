from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime
from .base import Base, TimestampMixin


class WebhookEvent(Base, TimestampMixin):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_type = Column(String(50), nullable=False, index=True)
    payload = Column(Text, nullable=True)
    processed = Column(Boolean, default=False)