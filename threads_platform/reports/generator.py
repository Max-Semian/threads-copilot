"""
Report generator for weekly summaries.
Generates JSON and HTML reports with:
- Top posts by reach / engagement
- Weekly metrics (views, likes, replies, clicks)
- Lead funnel
- Plan vs actual posting stats
"""
import json
import logging
from datetime import date, timedelta
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func, desc

from db.database import SessionLocal
from models.post import Post, PostStatus, PostType
from models.post_metric import PostMetric
from models.lead import Lead, LeadSource, LeadStatus

logger = logging.getLogger(__name__)


class ReportGenerator:
    """Generate weekly analytics reports."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db or SessionLocal()

    def generate_weekly(self, period_days: int = 7) -> Dict[str, Any]:
        """Generate a weekly report."""
        since = date.today() - timedelta(days=period_days)

        # 1. Top posts by engagement
        top_reach = self._get_top_posts(since, "reach", 5)
        top_likes = self._get_top_posts(since, "likes", 5)

        # 2. Aggregated metrics
        metrics = self._get_aggregated_metrics(since)

        # 3. Lead funnel
        lead_funnel = self._get_lead_funnel(since)

        # 4. Publishing stats
        pub_stats = self._get_publishing_stats(since)

        report = {
            "period": {
                "from": since.isoformat(),
                "to": date.today().isoformat(),
                "days": period_days,
            },
            "metrics": metrics,
            "top_posts": {
                "by_reach": top_reach,
                "by_likes": top_likes,
            },
            "lead_funnel": lead_funnel,
            "publishing": pub_stats,
            "generated_at": date.today().isoformat(),
        }
        return report

    def generate_html(self, report: Dict[str, Any]) -> str:
        """Render report as HTML."""
        m = report["metrics"]
        p = report["publishing"]
        lf = report["lead_funnel"]

        top_reach_rows = self._post_rows(report["top_posts"]["by_reach"])
        top_likes_rows = self._post_rows(report["top_posts"]["by_likes"])

        return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Weekly Report - Threads Platform</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 800px; margin: 40px auto; padding: 0 20px; color: #333; }}
h1 {{ color: #000; border-bottom: 3px solid #000; padding-bottom: 8px; }}
h2 {{ color: #444; margin-top: 32px; }}
.metric-card {{ background: #f5f5f5; border-radius: 12px; padding: 16px 24px; margin: 12px 0; display: inline-block; }}
.metric-value {{ font-size: 28px; font-weight: 700; }}
.metric-label {{ font-size: 14px; color: #666; }}
table {{ width: 100%; border-collapse: collapse; margin: 16px 0; }}
th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #eee; }}
th {{ font-weight: 600; color: #555; }}
tr:hover {{ background: #fafafa; }}
.badge {{ display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }}
.badge-green {{ background: #e6f7e6; color: #1a7d1a; }}
.badge-red {{ background: #fde8e8; color: #c41e1e; }}
.footer {{ margin-top: 48px; color: #999; font-size: 12px; text-align: center; }}
</style></head>
<body>
<h1>📊 Weekly Report</h1>
<p>Period: {report['period']['from']} → {report['period']['to']}</p>

<h2>📈 Key Metrics</h2>
<div class="metric-card"><div class="metric-value">{m['total_views']:,}</div><div class="metric-label">Views</div></div>
<div class="metric-card"><div class="metric-value">{m['total_likes']:,}</div><div class="metric-label">Likes</div></div>
<div class="metric-card"><div class="metric-value">{m['total_replies']:,}</div><div class="metric-label">Replies</div></div>
<div class="metric-card"><div class="metric-value">{m['total_clicks']:,}</div><div class="metric-label">Clicks</div></div>
<div class="metric-card"><div class="metric-value">{m['total_reach']:,}</div><div class="metric-label">Reach</div></div>

<h2>🏆 Top Posts by Reach</h2>
<table><tr><th>#</th><th>Text</th><th>Reach</th><th>Likes</th></tr>{top_reach_rows}</table>

<h2>❤️ Top Posts by Likes</h2>
<table><tr><th>#</th><th>Text</th><th>Likes</th><th>Reach</th></tr>{top_likes_rows}</table>

<h2>📝 Publishing Activity</h2>
<table>
<tr><td>Published</td><td><strong>{p['published']}</strong></td></tr>
<tr><td>Pending Review</td><td><strong>{p['pending']}</strong></td></tr>
<tr><td>Approved (queue)</td><td><strong>{p['approved']}</strong></td></tr>
<tr><td>Failed</td><td><strong>{p['failed']}</strong></td></tr>
</table>

<h2>👥 Lead Funnel</h2>
<table>
<tr><td>New Leads</td><td><strong>{lf['new']}</strong></td></tr>
<tr><td>Contacted</td><td><strong>{lf['contacted']}</strong></td></tr>
<tr><td>Qualified</td><td><strong>{lf['qualified']}</strong></td></tr>
<tr><td>Won</td><td><strong>{lf['won']}</strong></td></tr>
<tr><td>Lost</td><td><strong>{lf['lost']}</strong></td></tr>
<tr><td>Total</td><td><strong>{lf['total']}</strong></td></tr>
</table>

<div class="footer">Generated by Threads API Platform — {report['generated_at']}</div>
</body></html>"""

    def _get_top_posts(self, since: date, metric: str, limit: int) -> list:
        """Get top posts by a given metric since date."""
        metric_col = getattr(PostMetric, metric, None)
        if not metric_col:
            return []
        results = (
            self.db.query(
                PostMetric.post_id,
                Post.text,
                func.sum(PostMetric.views).label("views"),
                func.sum(PostMetric.likes).label("likes"),
                func.sum(PostMetric.reach).label("reach"),
                func.sum(metric_col).label("value"),
            )
            .join(Post, Post.id == PostMetric.post_id)
            .filter(PostMetric.date >= since)
            .group_by(PostMetric.post_id, Post.text)
            .order_by(desc(func.sum(metric_col)))
            .limit(limit)
            .all()
        )
        return [
            {
                "post_id": r.post_id,
                "text": (r.text or "")[:120],
                "value": r.value,
                "views": r.views,
                "likes": r.likes,
                "reach": r.reach,
            }
            for r in results
        ]

    def _get_aggregated_metrics(self, since: date) -> dict:
        """Get aggregated metrics for the period."""
        m = (
            self.db.query(
                func.sum(PostMetric.views).label("views"),
                func.sum(PostMetric.likes).label("likes"),
                func.sum(PostMetric.replies).label("replies"),
                func.sum(PostMetric.reposts).label("reposts"),
                func.sum(PostMetric.quotes).label("quotes"),
                func.sum(PostMetric.reach).label("reach"),
                func.sum(PostMetric.clicks).label("clicks"),
            )
            .filter(PostMetric.date >= since)
            .first()
        )
        return {
            "total_views": m.views or 0,
            "total_likes": m.likes or 0,
            "total_replies": m.replies or 0,
            "total_reposts": m.reposts or 0,
            "total_quotes": m.quotes or 0,
            "total_reach": m.reach or 0,
            "total_clicks": m.clicks or 0,
        }

    def _get_lead_funnel(self, since: date) -> dict:
        """Get lead counts by status."""
        counts = {}
        for status in LeadStatus:
            count = (
                self.db.query(func.count(Lead.id))
                .filter(Lead.status == status)
                .filter(Lead.created_at >= since)
                .scalar()
            )
            counts[status.value] = count
        counts["total"] = sum(counts.values())
        return counts

    def _get_publishing_stats(self, since: date) -> dict:
        """Get publishing stats."""
        stats = {}
        for status in [PostStatus.PUBLISHED, PostStatus.PENDING, PostStatus.APPROVED, PostStatus.FAILED]:
            count = (
                self.db.query(func.count(Post.id))
                .filter(Post.status == status)
                .scalar()
            )
            stats[status.value] = count
        return stats

    def _post_rows(self, posts: list) -> str:
        """Render top posts as HTML table rows."""
        rows = []
        for i, p in enumerate(posts, 1):
            rows.append(
                f"<tr><td>{i}</td>"
                f"<td>{(p['text'] or '')[:80]}</td>"
                f"<td>{p.get('value', 0):,}</td>"
                f"<td>{p.get('likes', 0):,}</td></tr>"
            )
        return "".join(rows)

    def close(self):
        self.db.close()


def generate_and_send_report():
    """Generate weekly report and send to Telegram."""
    from config import settings

    db = SessionLocal()
    try:
        gen = ReportGenerator(db)
        report = gen.generate_weekly(period_days=7)
        html = gen.generate_html(report)

        # Save to file
        report_path = f"reports/weekly_{date.today().isoformat()}.html"
        with open(report_path, "w") as f:
            f.write(html)
        logger.info(f"Weekly report saved: {report_path}")

        # Send to Telegram
        if settings.telegram_bot_token and settings.telegram_chat_id:
            import asyncio
            from telegram import Bot

            async def send():
                bot = Bot(settings.telegram_bot_token)
                summary = (
                    f"📊 *Weekly Report*\n"
                    f"👁 Views: {report['metrics']['total_views']:,}\n"
                    f"❤️ Likes: {report['metrics']['total_likes']:,}\n"
                    f"💬 Replies: {report['metrics']['total_replies']:,}\n"
                    f"🖱 Clicks: {report['metrics']['total_clicks']:,}\n"
                    f"📈 Reach: {report['metrics']['total_reach']:,}\n"
                    f"👥 New Leads: {report['lead_funnel']['new']}\n"
                    f"📝 Published: {report['publishing']['published']}"
                )
                await bot.send_message(chat_id=settings.telegram_chat_id, text=summary, parse_mode="Markdown")

            asyncio.run(send())

        return report
    except Exception as e:
        logger.error(f"Report generation failed: {e}")
    finally:
        db.close()