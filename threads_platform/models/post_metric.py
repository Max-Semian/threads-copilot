from sqlalchemy import Column, Integer, String, Date, BigInteger
from .base import Base, TimestampMixin


class PostMetric(Base, TimestampMixin):
    __tablename__ = "post_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column(Integer, nullable=False, index=True)
    date = Column(Date, nullable=False)
    views = Column(BigInteger, default=0)
    likes = Column(BigInteger, default=0)
    replies = Column(BigInteger, default=0)
    reposts = Column(BigInteger, default=0)
    quotes = Column(BigInteger, default=0)
    reach = Column(BigInteger, default=0)
    clicks = Column(BigInteger, default=0)