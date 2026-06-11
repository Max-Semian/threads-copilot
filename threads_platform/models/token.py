from sqlalchemy import Column, Integer, String, DateTime, ARRAY
from .base import Base, TimestampMixin


class Token(Base, TimestampMixin):
    __tablename__ = "tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(255), unique=True, nullable=False, index=True)
    threads_access_token = Column(String(512), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    refresh_at = Column(DateTime(timezone=True), nullable=True)
    scopes = Column(ARRAY(String), default=[])