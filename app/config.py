"""
Central place for reading configuration from environment variables / .env.
Nothing here should ever be hardcoded with a real secret.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env if present (local dev). In production (Render etc.) real
# environment variables are already set and this is a no-op.
load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_WORKBOOK_PATH = DATA_DIR / "Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx"

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{PROJECT_ROOT / 'ai_accountant.db'}")

# Not used yet in Phase 3 (ingestion only) - reserved for the LLM/Telegram phases.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")
LLM_API_KEY = os.getenv("LLM_API_KEY")
# Current Groq production model as of Dec 2026 (verified at console.groq.com/docs/models
# and console.groq.com/docs/deprecations - llama-3.3-70b-versatile was retired 16 Aug 2026).
# Kept as its own env var, separate from LLM_API_KEY, so a future Groq model deprecation
# is a one-line .env change, not a code change.
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Basic access protection (Phase 7 requirement 6): comma-separated Telegram
# numeric user IDs allowed to use the bot. Empty/unset = open to anyone who
# finds the bot - fine for local testing, but set this before any public
# deployment (Phase 10). Get your own numeric ID by messaging @userinfobot.
_allowed_ids_raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "")
TELEGRAM_ALLOWED_USER_IDS: set[str] = {
    uid.strip() for uid in _allowed_ids_raw.split(",") if uid.strip()
}

# Where the local polling bot (scripts/run_telegram_bot_polling.py) sends
# questions - the FastAPI backend, per Phase 7 requirement 3. Not used by
# the webhook route (app/api/routers/telegram_webhook.py), which runs
# inside the FastAPI process itself and calls the pipeline directly.
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")

# Verifies incoming webhook POSTs actually came from Telegram (Telegram
# echoes this back in the X-Telegram-Bot-Api-Secret-Token header on every
# webhook call, once set via setWebhook - see TELEGRAM_SETUP.md). Only
# relevant for the production webhook path (Phase 10); polling mode
# doesn't use it at all.
TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")
