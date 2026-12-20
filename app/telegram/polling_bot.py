"""
Local-development Telegram bot, run via long polling (no public URL
needed - scripts/run_telegram_bot_polling.py). Talks to the already-running
FastAPI backend over HTTP (Phase 7 requirement 3: "send questions to
FastAPI and return real answers"), exactly like any other API client
would - it has no special access to the database or the LLM client.

The production path (Phase 10) is the webhook route in
app/api/routers/telegram_webhook.py, which runs inside the FastAPI
process itself and so calls the pipeline directly rather than over HTTP -
see that file's docstring for why that's the right design in that case.
"""

import httpx
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from app.config import API_BASE_URL, TELEGRAM_BOT_TOKEN
from app.logging_config import logger
from app.telegram.access_control import ACCESS_DENIED_MESSAGE, is_user_allowed

START_MESSAGE = (
    "Hi! I'm the AI Accountant for your restaurant chain. Ask me things like:\n"
    "- How much did Zomato pay us in October?\n"
    "- Which vendors haven't we paid?\n"
    "- Which outlet did best last month?"
)


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(START_MESSAGE)


async def handle_non_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Invalid-input handling (Phase 9): a photo, sticker, voice note, etc.
    - anything that isn't plain text - previously got silently ignored (no
    handler was registered for it at all). Now gets a clear reply instead
    of looking like the bot is broken or offline."""
    await update.message.reply_text(
        "I can only understand text questions right now - try typing your question instead."
    )


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    question = update.message.text

    if not is_user_allowed(user_id):
        logger.warning("Access denied for Telegram user_id=%s", user_id)
        await update.message.reply_text(ACCESS_DENIED_MESSAGE)
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    logger.info("Telegram message from chat_id=%s: %r", chat_id, question)

    try:
        async with httpx.AsyncClient(timeout=30.0) as http_client:
            response = await http_client.post(
                f"{API_BASE_URL}/ask",
                json={"question": question, "chat_id": str(chat_id)},
            )
    except httpx.RequestError as e:
        logger.error("Could not reach FastAPI backend at %s: %s", API_BASE_URL, e)
        await update.message.reply_text(
            "I can't reach the backend right now. Make sure the FastAPI server "
            "(uvicorn app.main:app) is running, then try again."
        )
        return

    if response.status_code == 503:
        await update.message.reply_text(
            "The AI service is temporarily unavailable. Please try again in a moment."
        )
        return
    if response.status_code == 422:
        await update.message.reply_text(
            "I couldn't understand that as a question - try rephrasing it, "
            "mentioning a time period, outlet, vendor or aggregator."
        )
        return
    if response.status_code != 200:
        logger.error("Unexpected FastAPI response %s: %s", response.status_code, response.text)
        await update.message.reply_text("Something went wrong answering that. Please try again.")
        return

    body = response.json()
    await update.message.reply_text(body["text"])


def build_application() -> Application:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set. Add it to your .env file.")
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", handle_start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    # Catches anything that reaches a chat but isn't text or /start (photos,
    # stickers, voice notes, etc.) - must be registered AFTER the text
    # handler above, since PTB tries handlers in registration order and
    # stops at the first one whose filter matches.
    application.add_handler(MessageHandler(~filters.COMMAND & ~filters.TEXT, handle_non_text_message))
    return application
