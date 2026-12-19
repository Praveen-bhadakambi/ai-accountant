"""
Demonstrates each of the three mandatory assignment questions flowing all
the way through: question text -> (fake) LLM intent extraction -> Pydantic
validation -> routing -> real calculation against the real ingested data
-> (fake) LLM phrasing. The intent extraction is faked (no network access
in this environment; a live version against the real Groq API is in
scripts/demo_llm_live.py, requires a real GROQ_API_KEY to run) - but the
Pydantic validation, routing, calculation, and result-passing are all real
and run against the actual database, exactly as they would in production.
"""

from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion
from app.llm.client import ToolCall
from app.llm.exceptions import LLMProviderError
from app.llm.pipeline import answer_question
from tests.fakes import FakeLLMClient

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("llm_pipeline_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_mandatory_question_1_zomato_payout(ingested_session):
    """"How much did Zomato pay us in October?" """
    fake = FakeLLMClient(
        next_tool_call=ToolCall(
            name="aggregator_reconciliation",
            arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
        ),
        next_text_reply="Zomato paid out roughly 23 lakh in October across 38 settlements...",
    )
    result = answer_question(ingested_session, fake, "How much did Zomato pay us in October?")

    assert result.kind == "answer"
    assert result.intent_name == "aggregator_reconciliation"
    # Prove the phrasing step was given the REAL computed numbers, not placeholders:
    generate_call = next(c for c in fake.calls if c["method"] == "generate_text")
    assert "2883611.00" in generate_call["user_message"]  # real Net sales figure
    assert "2300066.65" in generate_call["user_message"]  # real Amount received figure


def test_mandatory_question_2_vendor_outstanding(ingested_session):
    """"Which vendors haven't we paid, and how much do we owe them?" """
    fake = FakeLLMClient(
        next_tool_call=ToolCall(name="vendor_outstanding", arguments={"as_of": "2026-11-30"}),
        next_text_reply="41 vendors have outstanding balances totaling about 42 lakh...",
    )
    result = answer_question(ingested_session, fake, "Which vendors haven't we paid, and how much do we owe them?")

    assert result.kind == "answer"
    generate_call = next(c for c in fake.calls if c["method"] == "generate_text")
    assert "4211215.50" in generate_call["user_message"]  # real total_outstanding


def test_mandatory_question_3_best_outlet(ingested_session):
    """"Which outlet did best last month?" - the assignment's own second
    example format (start_date/end_date)."""
    fake = FakeLLMClient(
        next_tool_call=ToolCall(
            name="outlet_performance",
            arguments={"start_date": "2026-11-01", "end_date": "2026-11-30", "metric": "total_sales"},
        ),
        next_text_reply="Koramangala was the top performer last month...",
    )
    result = answer_question(ingested_session, fake, "Which outlet did best last month?")

    assert result.kind == "answer"
    generate_call = next(c for c in fake.calls if c["method"] == "generate_text")
    assert "Koramangala" in generate_call["user_message"]
    assert "2401319.00" in generate_call["user_message"]


def test_ambiguous_question_asks_for_clarification_instead_of_guessing(ingested_session):
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="ask_clarification",
        arguments={"question": "Which time period did you mean?"},
    ))
    result = answer_question(ingested_session, fake, "How much did we make?")
    assert result.kind == "clarification"
    assert "time period" in result.text


def test_llm_outage_is_handled_gracefully_not_a_crash(ingested_session):
    fake = FakeLLMClient(raise_on_extract=LLMProviderError("simulated outage"))
    result = answer_question(ingested_session, fake, "How much did Zomato pay us in October?")
    assert result.kind == "error"
    assert "trouble reaching" in result.text


def test_phrasing_failure_falls_back_to_plain_text_not_a_lost_answer(ingested_session):
    """Even if the LLM phrasing call fails, a calculation that already
    succeeded must still reach the user - just less eloquently."""
    fake = FakeLLMClient(
        next_tool_call=ToolCall(
            name="aggregator_reconciliation",
            arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
        ),
        raise_on_generate=LLMProviderError("simulated outage during phrasing"),
    )
    result = answer_question(ingested_session, fake, "How much did Zomato pay us in October?")
    assert result.kind == "answer"
    assert "2883611.00" in result.text or "2883611" in result.text
