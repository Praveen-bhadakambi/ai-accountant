"""
POST /telegram/webhook - the production integration path (Phase 7
requirement 8: support webhook deployment). Not yet activated against a
real Telegram webhook URL (that needs the public HTTPS URL from Phase 10's
deployment); this endpoint is ready and tested now so Phase 10 only needs
to call Bot.set_webhook(url=..., secret_token=...) against it.

Local testing uses polling instead (scripts/run_telegram_bot_polling.py) -
no public URL needed. Both paths share the same access control and the
same underlying answer_question() pipeline; only how they reach FastAPI
differs (see app/telegram/polling_bot.py vs app/telegram/webhook_bot.py
docstrings).
"""

import asyncio

from fastapi import APIRouter, Header, HTTPException, Request
from telegram import Update
from telegram.ext import Application

from app.config import TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET
from app.logging_config import logger
from app.telegram.webhook_bot import build_webhook_application

router = APIRouter(tags=["telegram"])

_application: Application | None = None
_init_lock = asyncio.Lock()


async def _get_application() -> Application:
    global _application
    if _application is not None:
        return _application
    async with _init_lock:
        if _application is None:  # re-check inside the lock
            if not TELEGRAM_BOT_TOKEN:
                raise HTTPException(status_code=503, detail="TELEGRAM_BOT_TOKEN is not configured.")
            app_instance = build_webhook_application(TELEGRAM_BOT_TOKEN)
            await app_instance.initialize()
            _application = app_instance
    return _application


@router.post("/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict:
    if TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        logger.warning("Telegram webhook called with missing/incorrect secret token.")
        raise HTTPException(status_code=401, detail="Invalid webhook secret.")

    try:
        data = await request.json()
    except Exception as e:
        logger.warning("Telegram webhook received malformed JSON: %s", e)
        raise HTTPException(status_code=400, detail="Malformed request body.")

    application = await _get_application()
    try:
        update = Update.de_json(data, application.bot)
    except Exception as e:
        logger.warning("Telegram webhook received a body that isn't a valid Update: %s", e)
        raise HTTPException(status_code=400, detail="Not a valid Telegram update.")

    await application.process_update(update)
    return {"ok": True}
