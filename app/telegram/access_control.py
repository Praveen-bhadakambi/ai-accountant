"""
Basic access protection (Phase 7 requirement 6): an explicit allow-list of
Telegram numeric user IDs. Deliberately simple - no OAuth, no per-user
roles - appropriate for a single restaurant chain's internal finance bot,
not a public multi-tenant product.
"""

from app.config import TELEGRAM_ALLOWED_USER_IDS

ACCESS_DENIED_MESSAGE = (
    "Sorry, you're not authorized to use this bot. Ask the administrator "
    "to add your Telegram user ID to TELEGRAM_ALLOWED_USER_IDS."
)


def is_user_allowed(user_id: int | str) -> bool:
    """If TELEGRAM_ALLOWED_USER_IDS is empty/unset, the bot is open to
    anyone - a deliberate default for local testing (requirement: message
    the bot and get a real answer, with zero setup friction), documented
    clearly as something to lock down before any public deployment."""
    if not TELEGRAM_ALLOWED_USER_IDS:
        return True
    return str(user_id) in TELEGRAM_ALLOWED_USER_IDS
