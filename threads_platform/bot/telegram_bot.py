"""
Telegram bot for post review workflow.
- /generate — generate new batch via Gemini
- /pending — shows pending posts with inline buttons: Approve / Reject / Regenerate / Edit
- /posts — shows ALL posts with status filter (Pending/Approved/Published/Rejected/All)
- /post <id> — view single post details with Edit button
- /settings — view/edit bot settings (e.g. generate count)
- Edit inline: change title and/or text right in the bot
- Sends alerts on errors
"""
import asyncio
import json
import logging
import os
from typing import Optional
import httpx

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
    ConversationHandler,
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

# ──────────────────────────────────────────────────────────
# Helper: escape Markdown special chars for parse_mode="Markdown"
# ──────────────────────────────────────────────────────────

def escape_md(text: str) -> str:
    """Escape special characters for Telegram legacy Markdown (parse_mode='Markdown').
    Escapes: _, *, `, [, ]  — these break parsing when unbalanced in user content.
    """
    if not text:
        return ""
    for ch in ("_", "*", "`", "[", "]"):
        text = text.replace(ch, f"\\{ch}")
    return text


# Callback data prefixes
CB_APPROVE = "approve_"
CB_REJECT = "reject_"
CB_REGENERATE = "regenerate_"
CB_NEXT = "next_"
CB_GENERATE = "gen_"
CB_POST = "post_"
CB_BACK = "back_"
CB_FILTER = "filter_"
CB_EDIT = "edit_"          # edit_title_<id> or edit_text_<id>
CB_CANCELEDIT = "canceledit_"
CB_BACKTOLIST = "backtolist_"

# Prospect review callback prefixes
CB_PROSPECT_REPLY = "preply_"
CB_PROSPECT_SKIP = "pskip_"
CB_PROSPECT_IGNORE = "pignore_"
CB_PROSPECT_SEND = "psend_"
CB_PROSPECT_NEXT = "pnext_"

# Conversation states
EDITING_TITLE, EDITING_TEXT, EDITING_SETTINGS = range(3)

# Status filter map
FILTER_MAP = {
    "all": None,
    "pending": PostStatus.PENDING,
    "approved": PostStatus.APPROVED,
    "published": PostStatus.PUBLISHED,
    "rejected": PostStatus.REJECTED,
}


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
        self.app.add_handler(CommandHandler("posts", self.cmd_posts))
        self.app.add_handler(CommandHandler("post", self.cmd_view_post))
        self.app.add_handler(CommandHandler("publish", self.cmd_publish))

        # Conversation handler for editing posts
        conv_handler = ConversationHandler(
            entry_points=[CallbackQueryHandler(self.start_edit, pattern=f"^{CB_EDIT}")],
            states={
                EDITING_TITLE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.receive_edit_title),
                    CallbackQueryHandler(self.cancel_edit, pattern=f"^{CB_CANCELEDIT}"),
                ],
                EDITING_TEXT: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.receive_edit_text),
                    CallbackQueryHandler(self.cancel_edit, pattern=f"^{CB_CANCELEDIT}"),
                ],
            },
            fallbacks=[CallbackQueryHandler(self.cancel_edit, pattern=f"^{CB_CANCELEDIT}")],
        )
        self.app.add_handler(conv_handler)

        # Conversation handler for settings (entry via /settings command)
        settings_conv = ConversationHandler(
            entry_points=[CommandHandler("settings", self.handle_settings)],
            states={
                EDITING_SETTINGS: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, self.receive_settings_count),
                ],
            },
            fallbacks=[CommandHandler("cancel", self.cancel_settings)],
        )
        self.app.add_handler(settings_conv)

        # General callback handler (all non-edit callbacks)
        self.app.add_handler(CallbackQueryHandler(self.handle_callback))

        # Register prospect handlers
        register_prospect_handlers(self.app)

        # Session storage for pagination
        self._current_page: dict[int, int] = {}  # chat_id -> page
        self._current_filter: dict[int, str] = {}  # chat_id -> filter name

    # ──────────────────────────────────────────────────────────
    # Helper: get generate count from context.bot_data
    # ──────────────────────────────────────────────────────────

    def _get_generate_count(self, context: ContextTypes.DEFAULT_TYPE) -> int:
        """Get the configured generate count, falling back to default."""
        return context.bot_data.get("generate_count", 10)

    # ──────────────────────────────────────────────────────────
    # Commands menu
    # ──────────────────────────────────────────────────────────

    async def _set_commands(self):
        """Register bot commands in Telegram menu."""
        commands = [
            BotCommand("start", "🏠 Главное меню"),
            BotCommand("generate", "🤖 Сгенерировать N постов (Gemini AI)"),
            BotCommand("pending", "📝 Просмотр PENDING постов"),
            BotCommand("posts", "📋 Все посты (с фильтром по статусу)"),
            BotCommand("post", "👤 Просмотр поста по ID: /post <id>"),
            BotCommand("publish", "🚀 Опубликовать следующий пост"),
            BotCommand("settings", "⚙️ Настройки бота"),
            BotCommand("prospects", "🔍 Горячие prospects"),
            BotCommand("prospect_stats", "📊 Статистика поиска"),
            BotCommand("prospect", "👤 Детали prospect по ID"),
        ]
        await self.app.bot.set_my_commands(commands)

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Welcome message."""
        await self._set_commands()
        gen_count = self._get_generate_count(context)
        await update.message.reply_text(
            "🤖 *Threads Content Manager*\n\n"
            "📝 *Posts:*\n"
            f"/generate — создать {gen_count} постов (Gemini AI)\n"
            "/pending — просмотр PENDING постов (Approve/Reject/Edit)\n"
            "/posts — все посты с фильтром по статусу\n"
            "/post `<id>` — просмотр/редактирование поста по ID\n"
            "/publish — опубликовать следующий одобренный пост\n"
            "/settings — настройки бота\n\n"
            "🔍 *Prospect Hunter:*\n"
            "/prospects — список hot/warm prospects\n"
            "/prospect\\_stats — статистика поиска\n"
            "/prospect `<id>` — детали prospect\n\n"
            "Выберите команду из меню 👇",
            parse_mode="Markdown",
        )

    async def cmd_generate(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Generate a new batch of posts via Gemini."""
        count = self._get_generate_count(context)
        await update.message.reply_text(f"🔄 Generating {count} posts with Gemini Flash...")
        db = SessionLocal()
        try:
            gen = ContentGenerator(db)
            posts = gen.generate_and_save(count=count)
            await update.message.reply_text(f"✅ Generated {len(posts)} posts! Review them with /pending")
        except Exception as e:
            logger.error(f"Generate failed: {e}")
            await update.message.reply_text(f"❌ Generation failed: {str(e)[:200]}")
        finally:
            db.close()

    # ──────────────────────────────────────────────────────────
    # /settings — view and edit settings
    # ──────────────────────────────────────────────────────────

    async def handle_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show current settings and prompt for edit."""
        gen_count = self._get_generate_count(context)
        await update.message.reply_text(
            "⚙️ *Bot Settings*\n\n"
            f"📝 *Posts per generation:* `{gen_count}`\n\n"
            "To change, send a new number (1-50).\n"
            "Or /cancel to abort.",
            parse_mode="Markdown",
        )
        return EDITING_SETTINGS

    async def receive_settings_count(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Receive new generate count from user."""
        text = update.message.text.strip()
        try:
            new_count = int(text)
            if new_count < 1 or new_count > 50:
                await update.message.reply_text(
                    "❌ Number must be between 1 and 50.\n"
                    "Please send a valid number, or /cancel to abort."
                )
                return EDITING_SETTINGS
        except ValueError:
            await update.message.reply_text(
                "❌ Please send a valid number (1-50), or /cancel to abort."
            )
            return EDITING_SETTINGS

        context.bot_data["generate_count"] = new_count
        await update.message.reply_text(
            f"✅ *Settings updated!*\n"
            f"Posts per generation: `{new_count}`\n\n"
            f"Use /generate to try it.",
            parse_mode="Markdown",
        )
        return ConversationHandler.END

    async def cancel_settings(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Cancel settings editing."""
        await update.message.reply_text("❌ Settings editing cancelled.")
        return ConversationHandler.END

    # ──────────────────────────────────────────────────────────
    # /pending — existing pending-only view, now with Edit btn
    # ──────────────────────────────────────────────────────────

    async def cmd_pending(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show pending posts with inline buttons."""
        chat_id = update.effective_chat.id
        self._current_page[chat_id] = 0
        await self._send_pending_page(update, context, chat_id, 0)

    async def _send_pending_page(self, update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int, page: int):
        """Send a page of pending posts. Sends photo if image_url available, otherwise text."""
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

            safe_title = escape_md(post.title or "Без заголовка")
            safe_text = escape_md(post.text or "")
            text = (
                f"📝 *Post {idx + 1}/{total}*  ⏳ PENDING\n"
                f"🆔 `{post.id}`\n"
                f"📅 {post.created_at.strftime('%d.%m %H:%M') if post.created_at else '—'}\n\n"
                f"*{safe_title}*\n\n"
                f"{safe_text}"
            )
            if post.image_prompt:
                safe_prompt = escape_md(post.image_prompt[:100])
                text += f"\n\n🎨 *Image:* {safe_prompt}..."

            keyboard = []
            row = []
            row.append(InlineKeyboardButton("✅ Approve", callback_data=f"{CB_APPROVE}{post.id}"))
            row.append(InlineKeyboardButton("❌ Reject", callback_data=f"{CB_REJECT}{post.id}"))
            keyboard.append(row)
            keyboard.append([
                InlineKeyboardButton("🔄 Regenerate", callback_data=f"{CB_REGENERATE}{post.id}"),
                InlineKeyboardButton("✏️ Edit", callback_data=f"{CB_EDIT}title_{post.id}"),
            ])

            nav_row = []
            if page > 0:
                nav_row.append(InlineKeyboardButton("◀️ Prev", callback_data=f"{CB_NEXT}{page - 1}"))
            if page < total - 1:
                nav_row.append(InlineKeyboardButton("Next ▶️", callback_data=f"{CB_NEXT}{page + 1}"))
            if nav_row:
                keyboard.append(nav_row)

            reply_markup = InlineKeyboardMarkup(keyboard)

            # Determine if we should send as photo
            has_photo = bool(post.image_url)
            photo_url = None
            if has_photo:
                photo_url = post.image_url
                if photo_url.startswith("/"):
                    photo_url = f"{settings.api_base_url}{photo_url}"

            if update.callback_query:
                # We're navigating — delete old message and send new one
                # (this handles switching between photo and text posts)
                await update.callback_query.delete_message()
                if has_photo:
                    try:
                        await context.bot.send_photo(
                            chat_id=chat_id,
                            photo=photo_url,
                            caption=text,
                            reply_markup=reply_markup,
                            parse_mode="Markdown",
                        )
                    except Exception as e:
                        logger.warning(f"Failed to send photo in pending page for post {post.id}: {e}. Sending text.")
                        await context.bot.send_message(
                            chat_id=chat_id,
                            text=text,
                            reply_markup=reply_markup,
                            parse_mode="Markdown",
                        )
                else:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=text,
                        reply_markup=reply_markup,
                        parse_mode="Markdown",
                    )
            else:
                # First invocation from /pending command
                if has_photo:
                    try:
                        await context.bot.send_photo(
                            chat_id=chat_id,
                            photo=photo_url,
                            caption=text,
                            reply_markup=reply_markup,
                            parse_mode="Markdown",
                        )
                    except Exception as e:
                        logger.warning(f"Failed to send photo in pending page for post {post.id}: {e}. Sending text.")
                        await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")
                else:
                    await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")

        finally:
            db.close()

    # ──────────────────────────────────────────────────────────
    # /posts — all posts list with status filter
    # ──────────────────────────────────────────────────────────

    async def cmd_posts(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show all posts with status filter."""
        chat_id = update.effective_chat.id
        self._current_page[chat_id] = 0
        self._current_filter[chat_id] = "all"
        await self._send_posts_page(update, context, chat_id, 0, "all")

    async def _send_posts_page(self, update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int, page: int, filter_name: str):
        """Send a page of the posts list."""
        db = SessionLocal()
        try:
            q = db.query(Post)
            status_filter = FILTER_MAP.get(filter_name)
            if status_filter is not None:
                q = q.filter(Post.status == status_filter)
            posts = q.order_by(Post.created_at.desc()).all()

            total = len(posts)
            if total == 0:
                msg = "📭 No posts found."
                if update.callback_query:
                    await update.callback_query.edit_message_text(msg)
                else:
                    await update.message.reply_text(msg)
                return

            per_page = 5
            total_pages = (total + per_page - 1) // per_page
            page = min(page, total_pages - 1) if total_pages > 0 else 0
            start = page * per_page
            end = min(start + per_page, total)
            page_posts = posts[start:end]

            status_icons = {
                PostStatus.PENDING: "⏳",
                PostStatus.APPROVED: "✅",
                PostStatus.PUBLISHED: "🚀",
                PostStatus.REJECTED: "❌",
                PostStatus.FAILED: "💥",
            }

            lines = [f"📋 *All Posts*  ({total} total, filter: {filter_name})"]
            lines.append(f"Page {page + 1}/{total_pages}")
            lines.append("")
            for p in page_posts:
                icon = status_icons.get(p.status, "📄")
                title_short = escape_md((p.title or "Без заголовка")[:50])
                text_preview = escape_md((p.text or "")[:100].replace("\n", " "))
                dt = p.created_at.strftime("%d.%m %H:%M") if p.created_at else "—"
                lines.append(f"{icon} `{p.id}` *{title_short}*")
                lines.append(f"   _{text_preview}..._  ─ {dt}")
                lines.append("")

            text = "\n".join(lines)

            keyboard = []

            # Filter buttons row
            filter_row = []
            filter_buttons = [
                ("📋 All", "all"),
                ("⏳ Pend", "pending"),
                ("✅ Appr", "approved"),
                ("🚀 Pub", "published"),
                ("❌ Rej", "rejected"),
            ]
            for label, fname in filter_buttons:
                if fname == filter_name:
                    filter_row.append(InlineKeyboardButton(f"▸{label}◂", callback_data=f"{CB_FILTER}{fname}"))
                else:
                    filter_row.append(InlineKeyboardButton(label, callback_data=f"{CB_FILTER}{fname}"))
            keyboard.append(filter_row)

            # Post view buttons
            for p in page_posts:
                title_short = (p.title or f"Post #{p.id}")[:30]
                keyboard.append([
                    InlineKeyboardButton(f"👁 {title_short}", callback_data=f"{CB_POST}{p.id}")
                ])

            # Navigation
            nav_row = []
            if page > 0:
                nav_row.append(InlineKeyboardButton("◀️ Prev", callback_data=f"{CB_NEXT}{page - 1}_{filter_name}"))
            if page < total_pages - 1:
                nav_row.append(InlineKeyboardButton("Next ▶️", callback_data=f"{CB_NEXT}{page + 1}_{filter_name}"))
            if nav_row:
                keyboard.append(nav_row)

            reply_markup = InlineKeyboardMarkup(keyboard)

            if update.callback_query:
                try:
                    await update.callback_query.edit_message_text(
                        text, reply_markup=reply_markup, parse_mode="Markdown"
                    )
                except Exception:
                    # Message may be a photo (no text to edit) — send new instead
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=text,
                        reply_markup=reply_markup,
                        parse_mode="Markdown",
                    )
            else:
                await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")

        finally:
            db.close()

    # ──────────────────────────────────────────────────────────
    # /post <id> — view single post
    # ──────────────────────────────────────────────────────────

    async def cmd_view_post(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """View a single post by ID."""
        if not context.args:
            await update.message.reply_text("Usage: /post `<id>`\nExample: /post 42")
            return

        try:
            post_id = int(context.args[0])
        except ValueError:
            await update.message.reply_text("❌ Invalid ID. Please provide a numeric post ID.")
            return

        db = SessionLocal()
        try:
            post = db.query(Post).filter(Post.id == post_id).first()
            if not post:
                await update.message.reply_text(f"❌ Post #{post_id} not found.")
                return

            await self._send_post_detail(update, context, post, from_list=False)
        finally:
            db.close()

    async def _send_post_detail(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        post: Post,
        from_list: bool = False,
    ):
        """Show full post details with edit/action buttons. Sends image as photo if available."""
        status_icons = {
            PostStatus.PENDING: "⏳ PENDING",
            PostStatus.APPROVED: "✅ APPROVED",
            PostStatus.PUBLISHED: "🚀 PUBLISHED",
            PostStatus.REJECTED: "❌ REJECTED",
            PostStatus.FAILED: "💥 FAILED",
        }
        status_str = status_icons.get(post.status, str(post.status.value))

        safe_title = escape_md(post.title or "—")
        safe_text = escape_md(post.text or "—")
        safe_prompt = escape_md(post.image_prompt or "")

        text = (
            f"📝 *Post #{post.id}*  {status_str}\n"
            f"📅 Created: {post.created_at.strftime('%d.%m.%Y %H:%M') if post.created_at else '—'}\n"
        )
        if post.published_at:
            text += f"📅 Published: {post.published_at.strftime('%d.%m.%Y %H:%M')}\n"
        if post.threads_post_id:
            text += f"🔗 Threads ID: `{post.threads_post_id}`\n"
        text += f"\n*Title:* {safe_title}\n"
        text += f"\n*Text:*\n{safe_text}\n"
        if safe_prompt:
            text += f"\n🎨 *Image prompt:* {safe_prompt}"

        keyboard = []

        # Edit buttons row (use CB_EDIT which is caught by ConversationHandler)
        edit_row = [
            InlineKeyboardButton("✏️ Edit Title", callback_data=f"{CB_EDIT}title_{post.id}"),
            InlineKeyboardButton("📄 Edit Text", callback_data=f"{CB_EDIT}text_{post.id}"),
        ]
        keyboard.append(edit_row)

        # Action buttons for pending posts
        if post.status == PostStatus.PENDING:
            action_row = [
                InlineKeyboardButton("✅ Approve", callback_data=f"{CB_APPROVE}{post.id}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"{CB_REJECT}{post.id}"),
                InlineKeyboardButton("🔄 Regenerate", callback_data=f"{CB_REGENERATE}{post.id}"),
            ]
            keyboard.append(action_row)

        if from_list:
            keyboard.append([InlineKeyboardButton("◀️ Back to list", callback_data=f"{CB_BACKTOLIST}1")])
        else:
            keyboard.append([InlineKeyboardButton("📋 All posts", callback_data=f"{CB_BACKTOLIST}1")])

        reply_markup = InlineKeyboardMarkup(keyboard)
        chat_id = update.effective_chat.id

        if post.image_url:
            # Make sure URL is absolute (for old posts with relative paths)
            photo_url = post.image_url
            if photo_url.startswith("/"):
                photo_url = f"{settings.api_base_url}{photo_url}"

            # Check if the file exists on the API server; if not, sync from local disk
            try:
                async with httpx.AsyncClient(timeout=5.0) as hc:
                    head = await hc.head(photo_url, follow_redirects=True)
                if head.status_code == 404:
                    # File missing on API — try to re-upload from local bot disk
                    local_path = f"/frontend/images/{post.id}.png"
                    if os.path.isfile(local_path):
                        logger.info(f"Image {post.id}.png missing on API, re-syncing from {local_path}")
                        from services.image_gen import ImageGenerator
                        ok = ImageGenerator().resync_from_disk(post.id, local_path)
                        if ok:
                            logger.info(f"Resync successful for post {post.id}")
                        else:
                            logger.warning(f"Resync failed for post {post.id}, will fall back to text")
                    else:
                        logger.warning(f"Local image not found: {local_path}")
            except Exception as e:
                logger.warning(f"Image check/resync failed for post {post.id}: {e}")

            # Try sending as photo; fall back to text if it fails
            try:
                await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=photo_url,
                    caption=text,
                    reply_markup=reply_markup,
                    parse_mode="Markdown",
                )
                # Only delete the callback message AFTER successful photo send
                if update.callback_query:
                    await update.callback_query.delete_message()
                return
            except Exception as e:
                logger.warning(f"Failed to send photo for post {post.id}: {e}. Falling back to text.")
                # Fall through to text mode — send new message

        if update.callback_query:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )
        else:
            await update.message.reply_text(text, reply_markup=reply_markup, parse_mode="Markdown")

    # ──────────────────────────────────────────────────────────
    # Edit conversation handlers
    # ──────────────────────────────────────────────────────────

    async def start_edit(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Entry point for editing — figure out what to edit."""
        query = update.callback_query
        await query.answer()
        data = query.data

        # data = "edit_title_42" or "edit_text_42"
        if not data.startswith(CB_EDIT):
            await query.edit_message_text("❌ Invalid edit request.")
            return ConversationHandler.END

        rest = data[len(CB_EDIT):]  # "title_42" or "text_42"
        sub_parts = rest.split("_", 1)
        if len(sub_parts) < 2:
            await query.edit_message_text("❌ Invalid edit request.")
            return ConversationHandler.END

        sub_action = sub_parts[0]  # "title" or "text"
        try:
            post_id = int(sub_parts[1])
        except ValueError:
            await query.edit_message_text("❌ Invalid post ID.")
            return ConversationHandler.END

        context.user_data["editing_post_id"] = post_id

        if sub_action == "title":
            await query.edit_message_text(
                f"✏️ *Editing title of Post #{post_id}*\n\n"
                "Please send the new title as a plain text message.\n"
                "Or send /cancel to abort.",
                parse_mode="Markdown",
            )
            return EDITING_TITLE
        elif sub_action == "text":
            await query.edit_message_text(
                f"✏️ *Editing text of Post #{post_id}*\n\n"
                "Please send the new text as a plain text message.\n"
                "Or send /cancel to abort.",
                parse_mode="Markdown",
            )
            return EDITING_TEXT
        else:
            await query.edit_message_text("❌ Unknown edit action.")
            return ConversationHandler.END

    async def receive_edit_title(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Receive new title from user."""
        post_id = context.user_data.get("editing_post_id")
        if not post_id:
            await update.message.reply_text("❌ Edit session expired. Use /post <id> to try again.")
            return ConversationHandler.END

        new_title = update.message.text.strip()
        if not new_title:
            await update.message.reply_text("❌ Title cannot be empty. Please send a non-empty title.\nOr /cancel to abort.")
            return EDITING_TITLE

        db = SessionLocal()
        try:
            post = db.query(Post).filter(Post.id == post_id).first()
            if not post:
                await update.message.reply_text(f"❌ Post #{post_id} not found.")
                return ConversationHandler.END

            old_title = post.title
            post.title = new_title
            db.commit()

            await update.message.reply_text(
                f"✅ *Title updated!*\n\n"
                f"*Old:* {old_title}\n"
                f"*New:* {new_title}\n\n"
                f"Use /post {post_id} to view the full post.",
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Edit title failed: {e}")
            await update.message.reply_text(f"❌ Failed to update title: {str(e)[:200]}")
        finally:
            db.close()

        return ConversationHandler.END

    async def receive_edit_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Receive new text from user."""
        post_id = context.user_data.get("editing_post_id")
        if not post_id:
            await update.message.reply_text("❌ Edit session expired. Use /post <id> to try again.")
            return ConversationHandler.END

        new_text = update.message.text.strip()
        if not new_text:
            await update.message.reply_text("❌ Text cannot be empty. Please send non-empty text.\nOr /cancel to abort.")
            return EDITING_TEXT

        db = SessionLocal()
        try:
            post = db.query(Post).filter(Post.id == post_id).first()
            if not post:
                await update.message.reply_text(f"❌ Post #{post_id} not found.")
                return ConversationHandler.END

            post.text = new_text
            db.commit()

            text_preview = (new_text[:200] + "...") if len(new_text) > 200 else new_text
            await update.message.reply_text(
                f"✅ *Text updated!*\n\n"
                f"{text_preview}\n\n"
                f"Use /post {post_id} to view the full post.",
                parse_mode="Markdown",
            )
        except Exception as e:
            logger.error(f"Edit text failed: {e}")
            await update.message.reply_text(f"❌ Failed to update text: {str(e)[:200]}")
        finally:
            db.close()

        return ConversationHandler.END

    async def cancel_edit(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Cancel editing."""
        query = update.callback_query
        if query:
            await query.answer()
            await query.edit_message_text("❌ Editing cancelled.")
        else:
            await update.message.reply_text("❌ Editing cancelled.")
        return ConversationHandler.END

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

            # --- Pre-validation ---
            if post.post_type.value == "TEXT":
                if not post.text or not post.text.strip():
                    await update.message.reply_text(
                        "❌ Post #{} has empty text — cannot publish a TEXT post without content.".format(post.id)
                    )
                    return
            elif post.post_type.value in ("IMAGE", "VIDEO"):
                if not post.image_url:
                    await update.message.reply_text(
                        "❌ Post #{} has no image_url — cannot publish an {} post.".format(post.id, post.post_type.value)
                    )
                    return
                if not post.text or not post.text.strip():
                    await update.message.reply_text(
                        "⚠️ Post #{} has no text — publishing IMAGE without caption.".format(post.id)
                    )

            # Make image_url absolute for Meta API (it needs to download the file)
            image_url = post.image_url
            if image_url and image_url.startswith("/"):
                image_url = f"{settings.api_base_url}{image_url}"

            # For IMAGE posts, verify the file actually exists before publishing
            if post.post_type.value == "IMAGE" and image_url:
                import httpx
                try:
                    head_resp = await httpx.AsyncClient(timeout=5.0).head(image_url, follow_redirects=True)
                    if head_resp.status_code != 200:
                        await update.message.reply_text(
                            "❌ Post #{} has image_url `{}` but the file returns HTTP {} — "
                            "image file does not exist. Try regenerating the post.".format(
                                post.id, image_url, head_resp.status_code
                            )
                        )
                        return
                except Exception as e:
                    await update.message.reply_text(
                        "❌ Could not verify image URL for post #{}: {}".format(post.id, str(e)[:100])
                    )
                    return

            await update.message.reply_text(f"🚀 Publishing post #{post.id}...")
            client = ThreadsClient(token)

            try:
                if post.post_type.value == "TEXT":
                    container_id = await client.create_text_container(post.text)
                elif post.post_type.value == "IMAGE":
                    container_id = await client.create_image_container(image_url, post.text)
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
        """Handle inline button callbacks (non-edit ones)."""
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
            rest = data[len(CB_NEXT):]
            if "_" in rest:
                page_str, filter_name = rest.split("_", 1)
            else:
                page_str = rest
                filter_name = self._current_filter.get(chat_id, "all")
            page = int(page_str)
            self._current_page[chat_id] = page
            self._current_filter[chat_id] = filter_name

            # If we have a filter that exists in FILTER_MAP, it's the posts list view
            if filter_name in FILTER_MAP:
                await self._send_posts_page(update, context, chat_id, page, filter_name)
            else:
                await self._send_pending_page(update, context, chat_id, page)

        elif data.startswith(CB_FILTER):
            filter_name = data[len(CB_FILTER):]
            self._current_filter[chat_id] = filter_name
            self._current_page[chat_id] = 0
            await self._send_posts_page(update, context, chat_id, 0, filter_name)

        elif data.startswith(CB_POST):
            post_id = int(data[len(CB_POST):])
            db = SessionLocal()
            try:
                post = db.query(Post).filter(Post.id == post_id).first()
                if post:
                    await self._send_post_detail(update, context, post, from_list=True)
                else:
                    await query.edit_message_text(f"❌ Post #{post_id} not found.")
            finally:
                db.close()

        elif data.startswith(CB_BACKTOLIST):
            filter_name = self._current_filter.get(chat_id, "all")
            page = self._current_page.get(chat_id, 0)
            await self._send_posts_page(update, context, chat_id, page, filter_name)

        elif data.startswith(CB_CANCELEDIT):
            await query.edit_message_text("❌ Editing cancelled.")

    def run(self):
        """Start polling (blocking)."""
        logger.info("Starting Telegram bot...")
        self.app.run_polling()


def main():
    """Initialize DB tables and start the bot."""
    from db.database import init_db
    init_db()
    bot = ReviewBot()
    bot.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
