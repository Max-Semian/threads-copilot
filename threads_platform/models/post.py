from sqlalchemy import Column, Integer, String, Text, DateTime, Enum as SAEnum
from .base import Base, TimestampMixin
import enum


class PostStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    PUBLISHED = "published"
    REJECTED = "rejected"
    FAILED = "failed"


class PostType(str, enum.Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    CAROUSEL = "CAROUSEL"


class Post(Base, TimestampMixin):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(255), nullable=True)
    text = Column(Text, nullable=True)
    image_url = Column(String(512), nullable=True)
    image_prompt = Column(Text, nullable=True)
    post_type = Column(SAEnum(PostType), default=PostType.TEXT)
    status = Column(SAEnum(PostStatus), default=PostStatus.PENDING, index=True)
    scheduled_at = Column(DateTime(timezone=True), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    threads_post_id = Column(String(255), nullable=True, unique=True)