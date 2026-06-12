from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.sql import func
from .base import Base


class BlocklistEntry(Base):
    """Users we should never contact again."""
    __tablename__ = "blocklist"

    id = Column(Integer, primary_key=True, autoincrement=True)
    threads_user_id = Column(String(255), nullable=False, unique=True, index=True)
    username = Column(String(255), nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class NegativeKeyword(Base):
    """Keywords/phrases that disqualify a post from being saved."""
    __tablename__ = "negative_keywords"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword = Column(String(255), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())