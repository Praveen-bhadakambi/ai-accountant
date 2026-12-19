"""
Stores and retrieves the last resolved intent per chat_id, so a follow-up
question ("what about November?") can be resolved against what was just
asked. Each chat_id's row is independent - this is the mechanism behind
"isolated conversation contexts" per Telegram user (Phase 7 requirement 5).
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import ConversationState


@dataclass
class StoredContext:
    intent_name: str
    params: dict


def get_context(session: Session, chat_id: str) -> StoredContext | None:
    row = session.get(ConversationState, chat_id)
    if row is None or row.last_intent is None:
        return None
    try:
        params = json.loads(row.last_params_json) if row.last_params_json else {}
    except json.JSONDecodeError:
        return None
    return StoredContext(intent_name=row.last_intent, params=params)


def save_context(session: Session, chat_id: str, intent_name: str, params: dict) -> None:
    row = session.get(ConversationState, chat_id)
    params_json = json.dumps(params, default=str)  # default=str handles date objects
    if row is None:
        row = ConversationState(
            chat_id=chat_id,
            last_intent=intent_name,
            last_params_json=params_json,
            updated_at=datetime.now(timezone.utc),
        )
        session.add(row)
    else:
        row.last_intent = intent_name
        row.last_params_json = params_json
        row.updated_at = datetime.now(timezone.utc)
    session.commit()


def context_to_prompt_note(context: StoredContext | None) -> str | None:
    """Turns a stored context into a short plain-text note the LLM can use
    to resolve pronouns/omissions in a follow-up question. Kept as plain
    text, not re-injected as a fake tool call, so it can only ever
    influence what the LLM asks about next - never bypass validation."""
    if context is None:
        return None
    readable_params = ", ".join(f"{k}={v}" for k, v in context.params.items() if v is not None)
    return f"(For context, the previous question was about: {context.intent_name} with {readable_params})"
