import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db.database import get_db
from models.keyword import KeywordSearch, KeywordCategory, KeywordLanguage, KeywordPriority
from models.blocklist import BlocklistEntry, NegativeKeyword

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/keywords")
async def list_keywords(
    category: Optional[str] = None,
    enabled: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    query = db.query(KeywordSearch)
    if category:
        query = query.filter(KeywordSearch.category == KeywordCategory(category))
    if enabled is not None:
        query = query.filter(KeywordSearch.enabled == enabled)

    keywords = query.order_by(KeywordSearch.priority, KeywordSearch.keyword).all()
    return {
        "results": [
            {
                "id": kw.id,
                "keyword": kw.keyword,
                "category": kw.category.value if kw.category else None,
                "language": kw.language.value if kw.language else None,
                "priority": kw.priority.value if kw.priority else None,
                "enabled": kw.enabled,
                "last_run_at": kw.last_run_at.isoformat() if kw.last_run_at else None,
                "results_count": kw.results_count,
                "next_run_at": kw.next_run_at.isoformat() if kw.next_run_at else None,
                "created_at": kw.created_at.isoformat() if kw.created_at else None,
            }
            for kw in keywords
        ],
    }


@router.post("/run")
async def run_search_cycle(body: dict = {}, db: Session = Depends(get_db)):
    """Manually trigger a prospect search cycle."""
    from services.prospect_hunter import ProspectHunter
    from services.token_manager import TokenManager

    token_mgr = TokenManager(db)
    token = token_mgr.check_and_refresh()
    if not token:
        raise HTTPException(status_code=503, detail="No valid access token")

    hunter = ProspectHunter(db)
    keyword_id = body.get("keyword_id")

    if keyword_id:
        kw = db.query(KeywordSearch).filter(KeywordSearch.id == keyword_id).first()
        if not kw:
            raise HTTPException(status_code=404, detail="Keyword not found")
        saved = hunter.run_keyword_search(kw, token.access_token)
        return {"status": "ok", "keyword": kw.keyword, "saved": saved}
    else:
        summary = hunter.run_pipeline()
        return {"status": "ok", "summary": summary}


@router.patch("/keywords/{keyword_id}")
async def update_keyword(keyword_id: int, body: dict, db: Session = Depends(get_db)):
    kw = db.query(KeywordSearch).filter(KeywordSearch.id == keyword_id).first()
    if not kw:
        raise HTTPException(status_code=404, detail="Keyword not found")

    if "enabled" in body:
        kw.enabled = bool(body["enabled"])
    if "priority" in body:
        kw.priority = KeywordPriority(body["priority"])

    db.commit()
    return {"status": "ok"}


@router.post("/keywords")
async def add_keyword(body: dict, db: Session = Depends(get_db)):
    keyword = body.get("keyword", "").strip().lower()
    if not keyword:
        raise HTTPException(status_code=400, detail="keyword is required")

    existing = db.query(KeywordSearch).filter(KeywordSearch.keyword == keyword).first()
    if existing:
        raise HTTPException(status_code=409, detail="Keyword already exists")

    kw = KeywordSearch(
        keyword=keyword,
        category=KeywordCategory(body.get("category", "themes_plugins")),
        language=KeywordLanguage(body.get("language", "en")),
        priority=KeywordPriority(body.get("priority", "medium")),
        enabled=body.get("enabled", True),
    )
    db.add(kw)
    db.commit()
    db.refresh(kw)
    return {"status": "ok", "id": kw.id}


@router.delete("/keywords/{keyword_id}")
async def delete_keyword(keyword_id: int, db: Session = Depends(get_db)):
    kw = db.query(KeywordSearch).filter(KeywordSearch.id == keyword_id).first()
    if not kw:
        raise HTTPException(status_code=404, detail="Keyword not found")
    db.delete(kw)
    db.commit()
    return {"status": "ok"}


@router.get("/negative")
async def list_negative_keywords(db: Session = Depends(get_db)):
    keywords = db.query(NegativeKeyword).order_by(NegativeKeyword.keyword).all()
    return {
        "results": [
            {"id": nk.id, "keyword": nk.keyword, "created_at": nk.created_at.isoformat() if nk.created_at else None}
            for nk in keywords
        ],
    }


@router.post("/negative")
async def add_negative_keyword(body: dict, db: Session = Depends(get_db)):
    keyword = body.get("keyword", "").strip().lower()
    if not keyword:
        raise HTTPException(status_code=400, detail="keyword is required")
    existing = db.query(NegativeKeyword).filter(NegativeKeyword.keyword == keyword).first()
    if existing:
        raise HTTPException(status_code=409, detail="Negative keyword already exists")
    nk = NegativeKeyword(keyword=keyword)
    db.add(nk)
    db.commit()
    return {"status": "ok"}


@router.delete("/negative/{keyword_id}")
async def delete_negative_keyword(keyword_id: int, db: Session = Depends(get_db)):
    nk = db.query(NegativeKeyword).filter(NegativeKeyword.id == keyword_id).first()
    if not nk:
        raise HTTPException(status_code=404, detail="Negative keyword not found")
    db.delete(nk)
    db.commit()
    return {"status": "ok"}


@router.get("/blocklist")
async def list_blocklist(db: Session = Depends(get_db)):
    entries = db.query(BlocklistEntry).order_by(BlocklistEntry.created_at.desc()).all()
    return {
        "results": [
            {
                "id": e.id,
                "threads_user_id": e.threads_user_id,
                "username": e.username,
                "reason": e.reason,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in entries
        ],
    }


@router.post("/blocklist")
async def add_to_blocklist(body: dict, db: Session = Depends(get_db)):
    threads_user_id = body.get("threads_user_id", "").strip()
    if not threads_user_id:
        raise HTTPException(status_code=400, detail="threads_user_id is required")
    existing = db.query(BlocklistEntry).filter(BlocklistEntry.threads_user_id == threads_user_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="User already in blocklist")
    entry = BlocklistEntry(
        threads_user_id=threads_user_id,
        username=body.get("username"),
        reason=body.get("reason"),
    )
    db.add(entry)
    db.commit()
    return {"status": "ok"}


@router.delete("/blocklist/{entry_id}")
async def remove_from_blocklist(entry_id: int, db: Session = Depends(get_db)):
    entry = db.query(BlocklistEntry).filter(BlocklistEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Blocklist entry not found")
    db.delete(entry)
    db.commit()
    return {"status": "ok"}