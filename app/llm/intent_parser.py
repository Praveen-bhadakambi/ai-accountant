"""
Turns a user's natural-language question into exactly one validated
Pydantic object from app.llm.schemas - never a number, never SQL.
"""

from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from app.llm.client import LLMClient
from app.llm.exceptions import ClarificationNeeded, LLMProviderError
from app.llm.prompts import INTENT_SYSTEM_PROMPT
from app.llm.schemas import INTENT_ASK_CLARIFICATION, INTENT_REGISTRY, build_tool_definitions


@dataclass
class ParsedIntent:
    name: str
    params: BaseModel


def parse_intent(client: LLMClient, question: str, context_note: str | None = None) -> ParsedIntent:
    """Raises ClarificationNeeded if the question is ambiguous (the LLM
    said so explicitly, or its tool call failed validation) and
    LLMProviderError if the LLM API call itself failed. Both are expected,
    handled outcomes - callers (app.llm.pipeline) catch them explicitly.

    context_note, if given (app.llm.context_store.context_to_prompt_note),
    is plain text describing the previous question in this chat - it can
    only ever help the LLM fill in an omitted field (e.g. "what about
    November?" -> reuse the previous aggregator/outlet), never bypass
    Pydantic validation, since the LLM's output still goes through the
    exact same validation either way.
    """
    tools = build_tool_definitions()
    user_message = f"{context_note}\n\n{question}" if context_note else question
    response = client.extract_intent(INTENT_SYSTEM_PROMPT, user_message, tools)

    if response.tool_call is None:
        # The model replied with plain text instead of calling a tool.
        # This should not normally happen (tool_choice="required"), but
        # never trust an LLM response blindly - treat it as needing
        # clarification rather than guessing at an answer.
        raise ClarificationNeeded(
            "I wasn't able to understand that as a specific financial question. "
            "Could you rephrase it, mentioning a time period (e.g. 'in October') "
            "and what you want to know (e.g. a vendor, an outlet, or an aggregator)?"
        )

    call = response.tool_call
    if call.name == INTENT_ASK_CLARIFICATION:
        question_text = call.arguments.get("question", "Could you clarify your question?")
        raise ClarificationNeeded(question_text)

    model_cls = INTENT_REGISTRY.get(call.name)
    if model_cls is None:
        # The LLM called a tool name we never defined. Never execute
        # anything on an unrecognized name - treat as needing clarification.
        raise ClarificationNeeded(
            "I couldn't map that question to something I know how to calculate. Could you rephrase it?"
        )

    try:
        params = model_cls.model_validate(call.arguments)
    except ValidationError as e:
        raise ClarificationNeeded(
            f"I understood roughly what you're asking, but couldn't pin down the details "
            f"({_summarize_validation_error(e)}). Could you be more specific, "
            f"e.g. naming the exact month and year?"
        )

    return ParsedIntent(name=call.name, params=params)


def _summarize_validation_error(e: ValidationError) -> str:
    first = e.errors()[0]
    field = ".".join(str(p) for p in first["loc"])
    return f"{field}: {first['msg']}"
