import logging
from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from db.database import get_db
from reports.generator import ReportGenerator

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/weekly", response_model=dict)
async def get_weekly_report(
    days: int = Query(7, ge=1, le=90),
    fmt: str = Query("json", regex="^(json|html)$"),
    db: Session = Depends(get_db),
):
    """Get weekly report in JSON or HTML format."""
    gen = ReportGenerator(db)
    try:
        report = gen.generate_weekly(period_days=days)
        if fmt == "html":
            html = gen.generate_html(report)
            return HTMLResponse(content=html)
        return report
    except Exception as e:
        logger.error(f"Report generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        gen.close()


@router.post("/generate-and-send")
async def trigger_report():
    """Generate weekly report and send to Telegram."""
    from reports.generator import generate_and_send_report
    try:
        report = generate_and_send_report()
        if report:
            return {"status": "sent", "period": report["period"]}
        return {"status": "error", "detail": "Report generation failed"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))