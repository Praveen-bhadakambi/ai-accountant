"""
The single entry point Phase 7 (the Telegram bot) will call. Ties
together: parse the question -> route to a calculation function ->
phrase the result - and catches every expected failure mode so nothing
here ever raises an unhandled exception into the bot layer.
"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.calculations.formatting import format_inr, format_sources_line, format_table
from app.calculations.schemas import CalculationError, CalculationResult
from app.llm.client import LLMClient
from app.llm.context_store import context_to_prompt_note, get_context, save_context
from app.llm.exceptions import ClarificationNeeded, LLMProviderError
from app.llm.intent_parser import parse_intent
from app.llm.responder import phrase_answer
from app.llm.router import execute_intent

# Which intents get a deterministic table appended, and how to build its
# rows from that intent's own result shape. Kept data-driven (one entry
# per intent) rather than a chain of if/elif, so adding a table for a
# future intent is one new entry, not a new branch buried in logic.
_TABLE_BUILDERS = {
    "outlet_performance": lambda r: (
        ["Rank", "Outlet", "Net Sales"],
        [[str(row["rank"]), row["outlet_name"], format_inr(row["net_sales"])] for row in r.result["ranking"]],
    ),
    "aggregator_reconciliation": lambda r: (
        ["Outlet", "Sales", "Settlement", "Gap"],
        [
            [row["outlet_name"], format_inr(row["net_sales"]), format_inr(row["net_order_value"]), format_inr(row["gap"])]
            for row in r.result["by_outlet"]
        ],
    ) if "by_outlet" in r.result else None,
    "vendor_outstanding": lambda r: (
        ["Vendor", "Outstanding", "Status", "Overdue"],
        [
            [v["vendor_name"] or v["vendor_id"], format_inr(v["outstanding"]), v["status"], str(v["overdue"])]
            for v in r.result["vendors"][:10]  # cap to keep the chat message a reasonable length
        ],
    ) if r.result.get("vendor_count", 0) > 1 else None,
    "data_quality_summary": lambda r: (
        ["Issue type", "Count"],
        [[k, str(v)] for k, v in r.result["issues_by_type"].items()],
    ) if r.result["total_issues_found"] else None,
}


def build_deterministic_footer(intent_name: str | None, calc_result: CalculationResult) -> str:
    """Appended after the LLM's prose - built entirely from real computed
    values, so the source citation and any table are guaranteed accurate
    regardless of what the model chose to say (Phase 8 requirement 4/5)."""
    parts = []
    sources_line = format_sources_line(calc_result.sources)
    if sources_line:
        parts.append(sources_line)

    builder = _TABLE_BUILDERS.get(intent_name) if intent_name else None
    if builder:
        built = builder(calc_result)
        if built:
            headers, rows = built
            table = format_table(headers, rows)
            if table:
                parts.append(table)

    return "\n\n".join(parts)


@dataclass
class PipelineResult:
    kind: Literal["answer", "clarification", "error"]
    text: str
    intent_name: str | None = None


def answer_question(
    session: Session, client: LLMClient, question: str, chat_id: str | None = None
) -> PipelineResult:
    """chat_id, if given, enables per-chat conversation context (Phase 7
    requirement 5): the previous question's intent/params for this exact
    chat_id are loaded before parsing and the new ones saved after a
    successful calculation - each chat_id's context is a separate row,
    fully isolated from every other chat_id. Without a chat_id (e.g. a
    one-off call to POST /ask with no user), no context is used or saved."""
    context_note = None
    if chat_id is not None:
        context_note = context_to_prompt_note(get_context(session, chat_id))

    try:
        intent = parse_intent(client, question, context_note=context_note)
    except ClarificationNeeded as e:
        return PipelineResult(kind="clarification", text=e.question)
    except LLMProviderError as e:
        return PipelineResult(
            kind="error",
            text="I'm having trouble reaching the AI service right now. Please try again in a moment.",
        )

    try:
        calc_result = execute_intent(session, intent)
    except ClarificationNeeded as e:
        return PipelineResult(kind="clarification", text=e.question, intent_name=intent.name)
    except CalculationError as e:
        return PipelineResult(
            kind="error",
            text=f"I couldn't find the data to answer that: {e}",
            intent_name=intent.name,
        )

    if chat_id is not None:
        save_context(session, chat_id, intent.name, intent.params.model_dump())

    try:
        answer_text = phrase_answer(client, question, calc_result)
    except LLMProviderError:
        # The calculation already succeeded and is fully trustworthy - if
        # only the phrasing step fails, fall back to a plain rendering of
        # the structured result rather than losing the answer entirely.
        answer_text = _fallback_plain_text(calc_result)

    footer = build_deterministic_footer(intent.name, calc_result)
    full_text = f"{answer_text}\n\n{footer}" if footer else answer_text

    return PipelineResult(kind="answer", text=full_text, intent_name=intent.name)


def _fallback_plain_text(calc_result) -> str:
    lines = [f"{k}: {v}" for k, v in calc_result.result.items()]
    text = "Here's what I found:\n" + "\n".join(lines)
    if calc_result.warnings:
        text += "\n\nNote: " + " ".join(calc_result.warnings)
    return text
