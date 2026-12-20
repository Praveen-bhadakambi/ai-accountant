"""
Production Telegram integration: runs as part of the FastAPI process
itself (app/api/routers/telegram_webhook.py calls into this), so unlike
the local polling bot (app/telegram/polling_bot.py, a separate process
that must go over HTTP to reach FastAPI), this one calls the pipeline
directly - it already has everything FastAPI has, in the same process.
Duplicating an HTTP round-trip to itself would add latency and failure
modes for no benefit.
"""

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from app.db.session import SessionLocal
from app.llm.client import GroqLLMClient
from app.llm.exceptions import LLMProviderError
from app.llm.pipeline import answer_question
from app.logging_config import logger
from app.telegram.access_control import ACCESS_DENIED_MESSAGE, is_user_allowed
from app.telegram.polling_bot import START_MESSAGE


async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(START_MESSAGE)


async def handle_non_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "I can only understand text questions right now - try typing your question instead."
    )


async def handle_text_message_direct(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    question = update.message.text

    if not is_user_allowed(user_id):
        logger.warning("Access denied for Telegram user_id=%s", user_id)
        await update.message.reply_text(ACCESS_DENIED_MESSAGE)
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    logger.info("Telegram webhook message from chat_id=%s: %r", chat_id, question)

    try:
        llm_client = GroqLLMClient()
    except LLMProviderError as e:
        logger.error("LLM client unavailable for webhook request: %s", e)
        await update.message.reply_text("The AI service is temporarily unavailable. Please try again in a moment.")
        return

    db = SessionLocal()
    try:
        result = answer_question(db, llm_client, question, chat_id=str(chat_id))
    finally:
        db.close()

    await update.message.reply_text(result.text)


def build_webhook_application(token: str) -> Application:
    application = Application.builder().token(token).build()
    application.add_handler(CommandHandler("start", handle_start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message_direct))
    application.add_handler(MessageHandler(~filters.COMMAND & ~filters.TEXT, handle_non_text_message))
    return application
