"""
Runs the Telegram bot in long-polling mode - no public URL/ngrok needed,
the simplest way to test locally. Requires:
1. TELEGRAM_BOT_TOKEN set in .env (from BotFather - see TELEGRAM_SETUP.md)
2. The FastAPI backend already running in another terminal:
       uvicorn app.main:app --reload
3. GROQ_API_KEY set in .env (for POST /ask to actually answer)

Usage:
    python scripts\\run_telegram_bot_polling.py

Then message your bot on Telegram. Ctrl+C to stop.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.logging_config import configure_logging, logger  # noqa: E402
from app.telegram.polling_bot import build_application  # noqa: E402


def main() -> None:
    configure_logging()
    try:
        application = build_application()
    except RuntimeError as e:
        print(f"Cannot start: {e}")
        return

    logger.info("Starting Telegram bot in polling mode. Press Ctrl+C to stop.")
    application.run_polling()


if __name__ == "__main__":
    main()
