import enum
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Enum as SAEnum
from sqlalchemy.sql import func
from .base import Base


class KeywordCategory(str, enum.Enum):
    THEMES_PLUGINS = "themes_plugins"
    AUTOMATION = "automation"
    SEO_TOOL = "seo_tool"
    MIGRATION = "migration"


class KeywordLanguage(str, enum.Enum):
    EN = "en"
    RU = "ru"
    MULTI = "multi"


class KeywordPriority(str, enum.Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class KeywordSearch(Base):
    __tablename__ = "keyword_searches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword = Column(String(255), nullable=False, unique=True, index=True)
    category = Column(SAEnum(KeywordCategory), nullable=False)
    language = Column(SAEnum(KeywordLanguage), default=KeywordLanguage.EN)
    priority = Column(SAEnum(KeywordPriority), default=KeywordPriority.MEDIUM)
    enabled = Column(Boolean, default=True)

    # Stats
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    results_count = Column(Integer, default=0)
    next_run_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())