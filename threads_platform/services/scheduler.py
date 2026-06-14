"""
APScheduler worker — runs scheduled jobs:
- Daily token refresh check (03:00)
- Publish approved posts every 30 min
- Collect metrics from Threads Insights API every 6 hours
- Process unprocessed webhook events for lead capture every 15 min
- Generate weekly report (Monday 09:00)
- Weekly content generation (Monday 06:00)
"""
import asyncio
import logging
from datetime import datetime, timedelta, date

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from db.database import SessionLocal, init_db
from services.token_manager import TokenManager
from services.retry import retry_with_backoff
from config import settings

logger = logging.getLogger(__name__)


def refresh_tokens():
    """Check and refresh all expiring tokens."""
    logger.info("Running token refresh check...")
    db = SessionLocal()
    try:
        mgr = TokenManager(db)
        mgr.check_and_refresh()
    finally:
        db.close()


def publish_queued_posts():
    """Publish next approved post from queue."""
    logger.info("Checking for approved posts to publish...")
    from models.post import Post, PostStatus
    from services.threads_client import ThreadsClient

    db = SessionLocal()
    try:
        token_mgr = TokenManager(db)
        token = token_mgr.check_and_refresh()
        if not token:
            logger.warning("No valid token for publishing")
            return

        post = (
            db.query(Post)
            .filter(Post.status == PostStatus.APPROVED)
            .filter((Post.scheduled_at.is_(None)) | (Post.scheduled_at <= datetime.utcnow()))
            .order_by(Post.created_at.asc())
            .first()
        )
        if not post:
            logger.info("No approved posts to publish")
            return

        async def publish():
            client = ThreadsClient(token)
            try:
                # Make image_url absolute for Meta API (it needs to download the file)
                image_url = post.image_url
                if image_url and image_url.startswith("/"):
                    image_url = f"{settings.api_base_url}{image_url}"

                if post.post_type.value == "TEXT":
                    container_id = await client.create_text_container(post.text)
                elif post.post_type.value == "IMAGE":
                    container_id = await client.create_image_container(image_url, post.text)
                else:
                    logger.error(f"Unsupported type: {post.post_type}")
                    return

                threads_id = await retry_with_backoff(
                    client.publish_container, container_id,
                    max_retries=3, base_delay=2.0,
                )
                post.status = PostStatus.PUBLISHED
                post.threads_post_id = threads_id
                post.published_at = datetime.utcnow()
                db.commit()
                logger.info(f"Published post {post.id} -> {threads_id}")
            except Exception as e:
                logger.error(f"Failed to publish post {post.id}: {e}")
                post.status = PostStatus.FAILED
                db.commit()
            finally:
                await client.close()

        asyncio.run(publish())
    except Exception as e:
        logger.error(f"Scheduler publish error: {e}")
    finally:
        db.close()


def collect_metrics():
    """Collect metrics for recent published posts from Threads Insights API."""
    logger.info("Collecting post metrics...")
    from models.post import Post, PostStatus
    from models.post_metric import PostMetric
    from services.threads_client import ThreadsClient

    db = SessionLocal()
    try:
        token_mgr = TokenManager(db)
        token = token_mgr.check_and_refresh()
        if not token:
            logger.warning("No valid token for metrics collection")
            return

        # Get published posts from last 7 days that we haven't fetched metrics for yet
        seven_days_ago = date.today() - timedelta(days=7)
        posts = (
            db.query(Post)
            .filter(Post.status == PostStatus.PUBLISHED)
            .filter(Post.threads_post_id.isnot(None))
            .filter(Post.published_at >= seven_days_ago)
            .all()
        )

        if not posts:
            logger.info("No published posts to collect metrics for")
            return

        async def fetch_metrics():
            client = ThreadsClient(token)
            try:
                for post in posts:
                    try:
                        insights = await client.get_insights(post.threads_post_id)
                        metrics_data = insights.get("data", [])

                        # Parse metrics from Insights API response
                        metric_values = {}
                        for item in metrics_data:
                            name = item.get("name", "")
                            value = item.get("values", [{}])[0].get("value", 0) if item.get("values") else 0
                            metric_values[name] = value

                        today = date.today()
                        existing = (
                            db.query(PostMetric)
                            .filter(PostMetric.post_id == post.id, PostMetric.date == today)
                            .first()
                        )
                        if existing:
                            existing.views = metric_values.get("views", existing.views)
                            existing.likes = metric_values.get("likes", existing.likes)
                            existing.replies = metric_values.get("replies", existing.replies)
                            existing.reposts = metric_values.get("reposts", existing.reposts)
                            existing.quotes = metric_values.get("quotes", existing.quotes)
                            existing.reach = metric_values.get("reach", existing.reach)
                            existing.clicks = metric_values.get("clicks", existing.clicks)
                        else:
                            metric = PostMetric(
                                post_id=post.id,
                                date=today,
                                views=metric_values.get("views", 0),
                                likes=metric_values.get("likes", 0),
                                replies=metric_values.get("replies", 0),
                                reposts=metric_values.get("reposts", 0),
                                quotes=metric_values.get("quotes", 0),
                                reach=metric_values.get("reach", 0),
                                clicks=metric_values.get("clicks", 0),
                            )
                            db.add(metric)
                        db.commit()
                        logger.info(f"Metrics collected for post {post.id} ({post.threads_post_id})")
                    except Exception as e:
                        logger.warning(f"Failed to get metrics for post {post.id}: {e}")
            finally:
                await client.close()

        asyncio.run(fetch_metrics())
    except Exception as e:
        logger.error(f"Metrics collection error: {e}")
    finally:
        db.close()


def process_leads():
    """Process unprocessed webhook events for lead capture."""
    logger.info("Processing webhook events for leads...")
    from services.lead_capture import LeadCapture
    db = SessionLocal()
    try:
        capture = LeadCapture(db)
        leads = capture.process_unprocessed_events(limit=20)
        if leads:
            logger.info(f"Captured {len(leads)} new leads")
        else:
            logger.info("No new leads captured")
    except Exception as e:
        logger.error(f"Lead processing error: {e}")
    finally:
        db.close()


def weekly_report():
    """Generate and send weekly report."""
    logger.info("Generating weekly report...")
    from reports.generator import generate_and_send_report
    try:
        generate_and_send_report()
    except Exception as e:
        logger.error(f"Weekly report generation failed: {e}")


def weekly_generation():
    """Auto-generate a batch of posts every Monday at 06:00."""
    logger.info("Running weekly post generation...")
    from services.content_gen import ContentGenerator
    db = SessionLocal()
    try:
        gen = ContentGenerator(db)
        posts = gen.generate_and_save(count=10)
        logger.info(f"Weekly generation: {len(posts)} posts created")
    except Exception as e:
        logger.error(f"Weekly generation failed: {e}")
    finally:
        db.close()


def prospect_search_cycle():
    """Run prospect hunter pipeline — search due keywords."""
    logger.info("Running prospect search cycle...")
    from services.prospect_hunter import ProspectHunter
    db = SessionLocal()
    try:
        hunter = ProspectHunter(db)
        summary = hunter.run_pipeline()
        logger.info(f"Prospect search complete: {summary}")
    except Exception as e:
        logger.error(f"Prospect search failed: {e}")
    finally:
        db.close()


def seed_keywords():
    """Seed default keywords into the database if empty."""
    from models.keyword import KeywordSearch, KeywordCategory, KeywordLanguage, KeywordPriority
    db = SessionLocal()
    try:
        existing = db.query(KeywordSearch).count()
        if existing > 0:
            logger.info(f"Keywords already seeded ({existing} exist), skipping")
            return

        keywords = [
            # --- Themes & Plugins (EN) ---
            ("shopify speed slow", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("shopify theme sucks", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("optimize shopify store", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("need a new shopify theme", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("custom shopify design", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify liquid help", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("need shopify app recommendation", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify app replacement", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("custom shopify features", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("how to add custom section shopify", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            # --- Themes & Plugins (RU) ---
            ("рекомендации по теме shopify", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.RU, KeywordPriority.MEDIUM),
            ("разработчик shopify темы", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.RU, KeywordPriority.HIGH),
            ("ищу плагин для shopify", KeywordCategory.THEMES_PLUGINS, KeywordLanguage.RU, KeywordPriority.HIGH),
            # --- Automation (EN) ---
            ("shopify manual tasks", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("automate shopify", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("shopify inventory sync", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify wholesale automation", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify webhooks issue", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify graphql api help", KeywordCategory.AUTOMATION, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            # --- Automation (RU) ---
            ("автоматизация shopify", KeywordCategory.AUTOMATION, KeywordLanguage.RU, KeywordPriority.HIGH),
            ("выгрузка товаров shopify", KeywordCategory.AUTOMATION, KeywordLanguage.RU, KeywordPriority.HIGH),
            # --- SEO Tool (EN) ---
            ("shopify seo drop", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("shopify canonical issue", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("shopify robots.txt template", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify apps slowing down seo", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("shopify indexing issue", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("shopify google search console errors", KeywordCategory.SEO_TOOL, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            # --- SEO Tool (RU) ---
            ("seo для shopify", KeywordCategory.SEO_TOOL, KeywordLanguage.RU, KeywordPriority.HIGH),
            ("просадка трафика shopify", KeywordCategory.SEO_TOOL, KeywordLanguage.RU, KeywordPriority.HIGH),
            # --- Migration (EN) — from original plan ---
            ("need a Shopify developer", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("Shopify migration", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("moving from Wix to Shopify", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("Squarespace to Shopify", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("WordPress to Shopify", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("hire Shopify expert", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("my online store is slow", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.MEDIUM),
            ("Wix site is terrible", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
            ("hate my Squarespace site", KeywordCategory.MIGRATION, KeywordLanguage.EN, KeywordPriority.HIGH),
        ]

        for kw_text, category, lang, priority in keywords:
            kw = KeywordSearch(
                keyword=kw_text,
                category=category,
                language=lang,
                priority=priority,
                enabled=True,
            )
            db.add(kw)

        # Also seed negative keywords
        from models.blocklist import NegativeKeyword
        negative_keywords = [
            "course", "course sale", "dropshipping guide", "make money fast",
            "sign up for my masterclass", "webinar", "free training", "get rich",
            "курс", "вебинар", "дропшиппинг обучение", "заработок без вложений",
            "guru", "coach", "follow for more", "subscribe now",
        ]
        for nk_text in negative_keywords:
            nk = NegativeKeyword(keyword=nk_text.lower())
            db.add(nk)

        db.commit()
        logger.info(f"Seeded {len(keywords)} keywords and {len(negative_keywords)} negative keywords")

    except Exception as e:
        logger.error(f"Keyword seeding failed: {e}")
    finally:
        db.close()


def main():
    init_db()
    logger.info("Starting Threads Scheduler Worker...")

    # Seed keywords on first run
    seed_keywords()

    scheduler = BlockingScheduler()

    # Token refresh daily at 03:00
    scheduler.add_job(refresh_tokens, CronTrigger(hour=3, minute=0), id="refresh_tokens")

    # Publish approved posts every 30 minutes
    scheduler.add_job(publish_queued_posts, IntervalTrigger(minutes=30), id="publish_posts")

    # Collect metrics every 6 hours
    scheduler.add_job(collect_metrics, IntervalTrigger(hours=6), id="collect_metrics")

    # Process webhook events for lead capture every 15 minutes
    scheduler.add_job(process_leads, IntervalTrigger(minutes=15), id="process_leads")

    # Weekly content generation (Monday 06:00)
    scheduler.add_job(weekly_generation, CronTrigger(day_of_week="mon", hour=6, minute=0), id="weekly_generation")

    # Weekly report (Monday 09:00)
    scheduler.add_job(weekly_report, CronTrigger(day_of_week="mon", hour=9, minute=0), id="weekly_report")

    # Prospect Hunter — run every 30 minutes (rotates through due keywords)
    scheduler.add_job(prospect_search_cycle, IntervalTrigger(minutes=30), id="prospect_search")

    try:
        scheduler.start()
    except KeyboardInterrupt:
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
