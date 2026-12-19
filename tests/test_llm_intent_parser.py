import pytest

from app.llm.client import IntentResponse, ToolCall
from app.llm.exceptions import ClarificationNeeded, LLMProviderError
from app.llm.intent_parser import parse_intent
from app.llm.schemas import AggregatorReconciliationParams
from tests.fakes import FakeLLMClient


def test_parses_zomato_october_question_into_validated_params():
    """The assignment's own example question."""
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
    ))
    parsed = parse_intent(fake, "How much did Zomato pay us in October?")
    assert parsed.name == "aggregator_reconciliation"
    assert isinstance(parsed.params, AggregatorReconciliationParams)
    assert parsed.params.aggregator == "Zomato"
    assert parsed.params.month == 10


def test_parses_outlet_performance_question():
    """The assignment's own second example question."""
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="outlet_performance",
        arguments={"start_date": "2026-10-01", "end_date": "2026-10-31", "metric": "total_sales"},
    ))
    parsed = parse_intent(fake, "Which outlet performed best in October?")
    assert parsed.name == "outlet_performance"
    assert parsed.params.start_date.isoformat() == "2026-10-01"


def test_explicit_ask_clarification_tool_call_raises_clarification_needed():
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="ask_clarification",
        arguments={"question": "Which month do you mean?"},
    ))
    with pytest.raises(ClarificationNeeded, match="Which month"):
        parse_intent(fake, "How much did we make?")


def test_plain_text_reply_instead_of_tool_call_raises_clarification_needed():
    fake = FakeLLMClient(next_tool_call=None)
    with pytest.raises(ClarificationNeeded):
        parse_intent(fake, "asdkjhasd nonsense")


def test_invalid_tool_arguments_raise_clarification_not_a_crash():
    """Requirement: never let a bad LLM output propagate as a silent
    wrong answer - Pydantic validation failure becomes a clarification."""
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "UberEats", "year": 2026, "month": 10},  # invalid aggregator
    ))
    with pytest.raises(ClarificationNeeded):
        parse_intent(fake, "How much did UberEats pay us?")


def test_unknown_tool_name_raises_clarification_not_a_crash():
    fake = FakeLLMClient(next_tool_call=ToolCall(name="delete_all_data", arguments={}))
    with pytest.raises(ClarificationNeeded):
        parse_intent(fake, "anything")


def test_llm_provider_failure_propagates_as_llm_provider_error():
    """Requirement 11: handle LLM API failures gracefully. The client
    contract is that provider failures arrive as LLMProviderError (see
    test_llm_client.py for proof the real GroqLLMClient actually wraps
    groq's exceptions into this type) - parse_intent must let it through
    cleanly rather than swallowing or masking it."""
    fake = FakeLLMClient(raise_on_extract=LLMProviderError("simulated outage"))
    with pytest.raises(LLMProviderError):
        parse_intent(fake, "How much did Zomato pay us in October?")
