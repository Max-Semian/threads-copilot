"""
Telegram bot for post review workflow.
- /generate — generate new batch via Gemini
- Shows posts with inline buttons: Approve / Reject / Regenerate
- Sends alerts on errors
"""
import asyncio
import json
import logging
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from db.database import SessionLocal
from models.post import Post, PostStatus
from models.prospect import Prospect, ProspectStatus, IntentLevel
from models.outreach import OutreachAttempt, OutreachStatus
from models.blocklist import BlocklistEntry
from services.content_gen import ContentGenerator
from bot.prospect_review import register_handlers as register_prospect_handlers
from config import settings

logger = logging.getLogger(__name__)

# Callback data prefixes
CB_APPROVE = "approve_"
CB_REJECT = "reject_"
CB_REGENERATE = "regenerate_"
CB_NEXT = "next_"
CB_GENERATE = "gen_"

# Prospect review callback prefixes
CB_PROSPECT_REPLY = "preply_"
CB_PROSPECT_SKIP = "pskip_"
CB_PROSPECT_IGNORE = "pignore_"
CB_PROSPECT_SEND = "psend_"
CB_PROSPECT_NEXT = "pnext_"


class ReviewBot:
    """Telegram bot for post review workflow."""

    def __init__(self):
        self.token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id
        self.app = Application.builder().token(self.token).build()

        # Register handlers
        self.app.add_handler(CommandHandler("start", self.cmd_start))
        self.app.add_handler(CommandHandler("generate", self.cmd_generate))
        self.app.add_handler(CommandHandler("pending", self.cmd_pending))
        self.app.add_handler(CommandHandler("publish", self.cmd_publish))
        self.app.add_handler(CallbackQueryHandler(self.handle_callback))

        # Register prospect handlers
        register_prospect_handlers(self.app)

        # Session storage for pagination
        self._current_page: dict[int, int] = {}  # chat_id -> page

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Welcome message."""
        await update.message.reply_text(
            "🤖 Threads Content Manager\n\n"
            "Commands:\n"
            "/generate — generate 10 new posts via AI\n"
            "/pending — show pending posts for review\n"
            "/publish — publish next approved post\n"
        )

    async def cmd_generate(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Generate a new batch of posts via Gemini."""
        await update.message.reply_text("🔄 Generating posts with Gemini Flash...")
        db = SessionLocal()
        try:
            gen = ContentGenerator(db)
            posts = gen.generate_and_save(count=10)
            await update.message.reply_text(f"✅ Generated {len(posts)} posts! Review them with /pending")
        except Exception as e:
            logger.error(f"Generate failed: {e}")
            await update.message.reply_text(f"❌ Generation failed: {str(e)[:200]}")
        finally:
            db.close()

    async def cmd_pending(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show pending posts with inline buttons."""
        chat_id = update.effective_chat.id
        self._current_page[chat_id] = 0
        await self._send_pending_page(update, context, chat_id, 0)

    async def _send_pending_page(self, update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int, page: int):
        """Send a page of pending posts."""
        db = SessionLocal()
        try:
            pending = (
                db.query(Post)
                .filter(Post.status == PostStatus.PENDING)
                .order_by(Post.created_at.desc())
                .all()
            )

            if not pending:
                msg = "📭 No pending posts. Use /generate to create new ones."
                if update.callback_query:
                    await update.callback_query.edit_message_text(msg)
                else:
                    await update.message.reply_text(msg)
                return

            total = len(pending)
            idx = min(page, total - 1)
            post = pending[idx]

            text = (
                f"📝 *Post {idx + 1}/{total}*\n"
                f"🆔 `{post.id}`\n"
                f"📅 {post.created_at.strftime('%d.%m %H:%M') if post.created_at else '—'}\n\n"
                f"*{post.title or 'Без заголовка'}*\n\n"
                f"{post.text}"
            )
            if post.image_prompt:
                text += f"\n\n🎨 *Image:* {post.image_prompt[:100]}..."

            keyboard = []
            row = []
            row.append(InlineKeyboardButton("✅ Approve", callback_data=f"{CB_APPROVE}{post.id}"))
            row.append(InlineKeyboardButton("❌ Reject", callback_data=f"{CB_REJECT}{post.id}"))
            keyboard.append(row)
            keyboard.append([InlineKeyboardButton("🔄 Regenerate", callback_data=f"{CB_REGENERATE}{post.id}")])

            nav_row = []
            if page > 0:
                nav_row.append(InlineKeyboardButton("◀️ Prev", callback_data=f"{CB_NEXT}{page - 1}"))
            if page < total - 1:
                nav_row.append(InlineKeyboardButton("Next ▶️", callback_data=f"{CB_NEXT}{page + 1}"))
            if nav_row:
                keyboard.append(nav_row)

            reply_markup = InlineKeyboardMarkup(keyboard)

            if update.callback_query:
                await update.callback_query.edit_message_text(
                    text, reply_markup=reply_markup, parse_mode="Markdown"
                )
            else:
                await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")

        finally:
            db.close()

    async def cmd_publish(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Publish next approved post immediately."""
        from services.threads_client import ThreadsClient
        from services.token_manager import TokenManager

        db = SessionLocal()
        try:
            post = (
                db.query(Post)
                .filter(Post.status == PostStatus.APPROVED)
                .order_by(Post.created_at.asc())
                .first()
            )
            if not post:
                await update.message.reply_text("📭 No approved posts to publish.")
                return

            token_mgr = TokenManager(db)
            token = token_mgr.check_and_refresh()
            if not token:
                await update.message.reply_text("❌ No valid access token.")
                return

            await update.message.reply_text(f"🚀 Publishing post #{post.id}...")
            client = ThreadsClient(token)

            try:
                if post.post_type.value == "TEXT":
                    container_id = await client.create_text_container(post.text)
                elif post.post_type.value == "IMAGE":
                    container_id = await client.create_image_container(post.image_url or "", post.text)
                else:
                    container_id = await client.create_text_container(post.text)

                threads_id = await client.publish_container(container_id)
                post.status = PostStatus.PUBLISHED
                post.threads_post_id = threads_id
                from datetime import datetime
                post.published_at = datetime.utcnow()
                db.commit()

                await update.message.reply_text(f"✅ Published!\nThreads ID: `{threads_id}`")
            except Exception as e:
                post.status = PostStatus.FAILED
                db.commit()
                await update.message.reply_text(f"❌ Publish failed: {str(e)[:200]}")
            finally:
                await client.close()

        finally:
            db.close()

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle inline button callbacks."""
        query = update.callback_query
        await query.answer()
        data = query.data
        chat_id = query.message.chat_id

        if data.startswith(CB_APPROVE):
            post_id = int(data[len(CB_APPROVE):])
            db = SessionLocal()
            try:
                post = db.query(Post).filter(Post.id == post_id).first()
                if post:
                    post.status = PostStatus.APPROVED
                    db.commit()
                    await query.edit_message_text(f"✅ Post #{post_id} approved! It will be published by scheduler.")
            finally:
                db.close()

        elif data.startswith(CB_REJECT):
            post_id = int(data[len(CB_REJECT):])
            db = SessionLocal()
            try:
                post = db.query(Post).filter(Post.id == post_id).first()
                if post:
                    post.status = PostStatus.REJECTED
                    db.commit()
                    await query.edit_message_text(f"❌ Post #{post_id} rejected.")
            finally:
                db.close()

        elif data.startswith(CB_REGENERATE):
            post_id = int(data[len(CB_REGENERATE):])
            await query.edit_message_text(f"🔄 Regenerating post #{post_id}...")
            db = SessionLocal()
            try:
                gen = ContentGenerator(db)
                new_post = gen.regenerate_one(post_id)
                if new_post:
                    await query.edit_message_text(
                        f"🔄 Post #{post_id} regenerated:\n\n"
                        f"*{new_post.title}*\n\n{new_post.text[:300]}...\n\n"
                        "Review with /pending",
                        parse_mode="Markdown",
                    )
                else:
                    await query.edit_message_text(f"❌ Regeneration failed for post #{post_id}")
            finally:
                db.close()

        elif data.startswith(CB_NEXT):
            page = int(data[len(CB_NEXT):])
            self._current_page[chat_id] = page
            # We need the original update to edit the message — use callback_query
            await self._send_pending_page(update, context, chat_id, page)

    def run(self):
        """Start polling (blocking)."""
        logger.info("Starting Telegram bot...")
        self.app.run_polling()


def main():
    bot = ReviewBot()
    bot.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()