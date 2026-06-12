"""
Prospect review module for Telegram bot.
Handles hot prospect alerts, manual reply input, skip/ignore actions.

Commands added to main bot:
- /prospects — list hot/warm prospects with pagination
- /prospect_stats — show discovery stats
- /reply_{id} <text> — send a manual reply to a prospect's post
- /skip_{id} — skip this prospect
- /ignore_{id} — add user to blocklist
"""
import json
import logging
from datetime import datetime
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters

from db.database import SessionLocal
from config import settings
from models.prospect import Prospect, ProspectStatus, IntentLevel
from models.outreach import OutreachAttempt, OutreachStatus
from models.blocklist import BlocklistEntry
from services.threads_client import ThreadsClient
from services.token_manager import TokenManager

logger = logging.getLogger(__name__)

# Callback prefixes
CB_PROSPECT_NEXT = "pnext_"
CB_PROSPECT_REPLY = "preply_"
CB_PROSPECT_SKIP = "pskip_"
CB_PROSPECT_IGNORE = "pignore_"
CB_PROSPECT_SEND = "psend_"
CB_PROSPECT_CANCEL = "pcancel_"


def register_handlers(app):
    """Register prospect-related handlers to the existing Application."""
    app.add_handler(CommandHandler("prospects", cmd_prospects))
    app.add_handler(CommandHandler("prospect_stats", cmd_prospect_stats))
    app.add_handler(CommandHandler("prospect", cmd_prospect_detail))
    app.add_handler(CallbackQueryHandler(handle_prospect_callback, pattern="^(pnext_|preply_|pskip_|pignore_|psend_|pcancel_)"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_reply_text))


# In-memory store for pending reply inputs
_pending_reply: dict[int, int] = {}  # chat_id -> prospect_id


async def cmd_prospects(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show list of hot/warm prospects with pagination."""
    chat_id = update.effective_chat.id
    context.user_data["prospect_page"] = 0
    await _send_prospects_page(update, context, chat_id, 0)


async def cmd_prospect_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show prospect discovery stats."""
    db = SessionLocal()
    try:
        total = db.query(Prospect).count()
        hot = db.query(Prospect).filter(Prospect.intent_level == IntentLevel.HOT).count()
        warm = db.query(Prospect).filter(Prospect.intent_level == IntentLevel.WARM).count()
        contacted = db.query(Prospect).filter(Prospect.status == ProspectStatus.CONTACTED).count()
        converted = db.query(Prospect).filter(Prospect.status == ProspectStatus.CONVERTED).count()

        msg = (
            f"📊 *Prospect Hunter Stats*\n\n"
            f"🔍 Total discovered: {total}\n"
            f"🔥 Hot: {hot}\n"
            f"🟡 Warm: {warm}\n"
            f"💬 Contacted: {contacted}\n"
            f"✅ Converted: {converted}"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
    finally:
        db.close()


async def cmd_prospect_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show detailed info about a specific prospect by ID."""
    args = context.args
    if not args:
        await update.message.reply_text("Usage: /prospect <id>")
        return

    try:
        prospect_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Invalid prospect ID")
        return

    db = SessionLocal()
    try:
        prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
        if not prospect:
            await update.message.reply_text("❌ Prospect not found")
            return

        score_breakdown = json.loads(prospect.score_breakdown) if prospect.score_breakdown else {}
        signals = "\n".join(f"  • {k}: {v}" for k, v in score_breakdown.items())

        msg = (
            f"🔍 *Prospect #{prospect.id}*\n"
            f"👤 @{prospect.username or 'unknown'} · {prospect.follower_count} followers\n"
            f"🏷️ Bio: {prospect.bio or '—'}\n"
            f"📊 Score: {prospect.score}/100 ({prospect.intent_level.value if prospect.intent_level else '?'})\n"
            f"🔑 Trigger: '{prospect.trigger_keyword}' ({prospect.trigger_keyword_category})\n"
            f"📌 Post: \"{(prospect.trigger_post_text or '')[:200]}...\"\n"
            f"📈 Signals:\n{signals}\n"
            f"🔄 Outreach: {prospect.outreach_count}x | Status: {prospect.status.value if prospect.status else '?'}"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
    finally:
        db.close()


async def _send_prospects_page(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int, page: int):
    """Send a paginated list of hot/warm prospects."""
    db = SessionLocal()
    try:
        prospects = (
            db.query(Prospect)
            .filter(Prospect.intent_level.in_([IntentLevel.HOT, IntentLevel.WARM]))
            .filter(Prospect.status.notin_([ProspectStatus.IGNORED, ProspectStatus.CONVERTED]))
            .order_by(Prospect.score.desc(), Prospect.created_at.desc())
            .all()
        )

        if not prospects:
            msg = "✅ No hot or warm prospects to review."
            if update.callback_query:
                await update.callback_query.edit_message_text(msg)
            else:
                await update.message.reply_text(msg)
            return

        total = len(prospects)
        idx = min(page, total - 1)
        p = prospects[idx]
        post_snippet = (p.trigger_post_text or "")[:150]

        score_breakdown = json.loads(p.score_breakdown) if p.score_breakdown else {}
        signals = ", ".join(f"{k}+{v}" for k, v in score_breakdown.items())

        badge = "🔥" if p.intent_level == IntentLevel.HOT else "🟡"
        text = (
            f"{badge} *Prospect {idx + 1}/{total}* | Score: {p.score}\n"
            f"👤 @{p.username or 'unknown'} · {p.follower_count} followers\n"
            f"🔑 '{p.trigger_keyword}' ({p.trigger_keyword_category})\n"
            f"📊 *{signals[:200]}*\n\n"
            f"📌 \"{post_snippet}\"\n\n"
            f"Status: {p.status.value} | Replies: {p.outreach_count}x"
        )

        keyboard = []
        row = []
        row.append(InlineKeyboardButton("📝 Reply", callback_data=f"{CB_PROSPECT_REPLY}{p.id}"))
        row.append(InlineKeyboardButton("❌ Skip", callback_data=f"{CB_PROSPECT_SKIP}{p.id}"))
        keyboard.append(row)
        keyboard.append([InlineKeyboardButton("🚫 Ignore", callback_data=f"{CB_PROSPECT_IGNORE}{p.id}")])

        nav_row = []
        if page > 0:
            nav_row.append(InlineKeyboardButton("◀️ Prev", callback_data=f"{CB_PROSPECT_NEXT}{page - 1}"))
        if page < total - 1:
            nav_row.append(InlineKeyboardButton("Next ▶️", callback_data=f"{CB_PROSPECT_NEXT}{page + 1}"))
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


async def handle_prospect_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle prospect inline button callbacks."""
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = query.message.chat_id

    if data.startswith(CB_PROSPECT_NEXT):
        page = int(data[len(CB_PROSPECT_NEXT):])
        context.user_data["prospect_page"] = page
        await _send_prospects_page(update, context, chat_id, page)

    elif data.startswith(CB_PROSPECT_SKIP):
        prospect_id = int(data[len(CB_PROSPECT_SKIP):])
        db = SessionLocal()
        try:
            prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
            if prospect:
                prospect.status = ProspectStatus.IGNORED
                db.commit()
                await query.edit_message_text(f"✅ Skipped prospect #{prospect_id}")
        finally:
            db.close()

    elif data.startswith(CB_PROSPECT_IGNORE):
        prospect_id = int(data[len(CB_PROSPECT_IGNORE):])
        db = SessionLocal()
        try:
            prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
            if prospect:
                # Add to blocklist
                existing = db.query(BlocklistEntry).filter(
                    BlocklistEntry.threads_user_id == prospect.threads_user_id
                ).first()
                if not existing:
                    entry = BlocklistEntry(
                        threads_user_id=prospect.threads_user_id,
                        username=prospect.username,
                        reason="Ignored via Telegram bot",
                    )
                    db.add(entry)
                prospect.status = ProspectStatus.IGNORED
                db.commit()
                await query.edit_message_text(f"🚫 User @{prospect.username} added to blocklist")
        finally:
            db.close()

    elif data.startswith(CB_PROSPECT_REPLY):
        prospect_id = int(data[len(CB_PROSPECT_REPLY):])
        _pending_reply[chat_id] = prospect_id
        await query.edit_message_text(
            f"✏️ Type your reply for prospect #{prospect_id}:\n"
            f"(max 500 characters, or type /cancel to abort)"
        )

    elif data.startswith(CB_PROSPECT_SEND):
        # Confirm send — reply text was stored in user_data
        prospect_id = context.user_data.get("send_prospect_id")
        reply_text = context.user_data.get("send_reply_text")
        if not prospect_id or not reply_text:
            await query.edit_message_text("❌ Reply data lost. Please start over.")
            return

        await _send_reply(query, prospect_id, reply_text, context)

    elif data.startswith(CB_PROSPECT_CANCEL):
        prospect_id = int(data[len(CB_PROSPECT_CANCEL):])
        _pending_reply.pop(chat_id, None)
        context.user_data.pop("send_prospect_id", None)
        context.user_data.pop("send_reply_text", None)
        await query.edit_message_text(f"✖️ Reply cancelled for prospect #{prospect_id}")


async def handle_reply_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text input when user is replying to a prospect."""
    chat_id = update.effective_chat.id
    prospect_id = _pending_reply.get(chat_id)
    if not prospect_id:
        return  # Not in reply mode

    text = update.message.text.strip()
    if not text or len(text) > 500:
        await update.message.reply_text(f"❌ Reply must be 1-500 characters. You entered {len(text)}.")
        return

    # Store reply and ask for confirmation
    context.user_data["send_prospect_id"] = prospect_id
    context.user_data["send_reply_text"] = text

    # Show preview
    preview = f"📝 Your reply to prospect #{prospect_id}:\n\n\"{text}\"\n\nSend this reply to Threads?"
    keyboard = [
        [
            InlineKeyboardButton("✅ Send", callback_data=f"{CB_PROSPECT_SEND}{prospect_id}"),
            InlineKeyboardButton("✖️ Cancel", callback_data=f"{CB_PROSPECT_CANCEL}{prospect_id}"),
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(preview, reply_markup=reply_markup, parse_mode="Markdown")

    _pending_reply.pop(chat_id, None)


async def _send_reply(query, prospect_id: int, reply_text: str, context: ContextTypes.DEFAULT_TYPE):
    """Post a reply to Threads and update records."""
    db = SessionLocal()
    try:
        prospect = db.query(Prospect).filter(Prospect.id == prospect_id).first()
        if not prospect:
            await query.edit_message_text("❌ Prospect not found")
            return

        # Get token
        token_mgr = TokenManager(db)
        token = token_mgr.check_and_refresh()
        if not token:
            await query.edit_message_text("❌ No valid access token")
            return

        # Create outreach attempt record
        outreach = OutreachAttempt(
            prospect_id=prospect.id,
            post_id=prospect.trigger_post_id,
            reply_text=reply_text,
            status=OutreachStatus.APPROVED,
        )
        db.add(outreach)
        db.commit()
        db.refresh(outreach)

        # Post reply via Threads API
        client = ThreadsClient(token)
        try:
            async def _post():
                reply_id = await client.reply_to_post(prospect.trigger_post_id, reply_text)
                return reply_id

            import asyncio
            threads_reply_id = await asyncio.ensure_future(_post())

            # Update records on success
            outreach.status = OutreachStatus.SENT
            outreach.threads_reply_id = threads_reply_id
            outreach.sent_at = datetime.utcnow()

            prospect.status = ProspectStatus.CONTACTED
            prospect.outreach_count = (prospect.outreach_count or 0) + 1
            prospect.last_contacted_at = datetime.utcnow()

            db.commit()

            await query.edit_message_text(
                f"✅ Reply sent to @{prospect.username}!\n"
                f"Threads reply ID: `{threads_reply_id}`"
            )

        except Exception as e:
            logger.error(f"Failed to post reply for prospect {prospect_id}: {e}")
            outreach.status = OutreachStatus.REJECTED
            db.commit()
            await query.edit_message_text(f"❌ Failed to send reply: {str(e)[:200]}")

        finally:
            await client.close()

    finally:
        db.close()