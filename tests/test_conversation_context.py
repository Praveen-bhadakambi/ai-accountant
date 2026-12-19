"""
Tests requirement 5: isolated conversation contexts per chat_id, and that
a follow-up question's context note actually reaches the LLM call.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion
from app.llm.client import ToolCall
from app.llm.context_store import get_context, save_context
from app.llm.pipeline import answer_question
from tests.fakes import FakeLLMClient

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture
def ingested_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_context_saved_after_successful_answer(ingested_session):
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
    ))
    answer_question(ingested_session, fake, "How much did Zomato pay us in October?", chat_id="user_A")

    stored = get_context(ingested_session, "user_A")
    assert stored.intent_name == "aggregator_reconciliation"
    assert stored.params["month"] == 10


def test_followup_question_includes_previous_context_in_llm_call(ingested_session):
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
    ))
    answer_question(ingested_session, fake, "How much did Zomato pay us in October?", chat_id="user_A")

    fake2 = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 11, "outlet": None},
    ))
    answer_question(ingested_session, fake2, "What about November?", chat_id="user_A")

    extract_call = next(c for c in fake2.calls if c["method"] == "extract_intent")
    assert "aggregator_reconciliation" in extract_call["user_message"]
    assert "What about November?" in extract_call["user_message"]


def test_two_users_have_fully_isolated_contexts(ingested_session):
    fake_a = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
    ))
    answer_question(ingested_session, fake_a, "How much did Zomato pay us in October?", chat_id="user_A")

    fake_b = FakeLLMClient(next_tool_call=ToolCall(
        name="vendor_outstanding", arguments={"as_of": "2026-11-30"},
    ))
    answer_question(ingested_session, fake_b, "Which vendors haven't we paid?", chat_id="user_B")

    # user_B's follow-up must NOT see user_A's aggregator context.
    fake_b2 = FakeLLMClient(next_tool_call=ToolCall(
        name="vendor_outstanding", arguments={"as_of": "2026-11-30", "overdue_only": True},
    ))
    answer_question(ingested_session, fake_b2, "Just the overdue ones", chat_id="user_B")

    extract_call = next(c for c in fake_b2.calls if c["method"] == "extract_intent")
    assert "vendor_outstanding" in extract_call["user_message"]
    assert "aggregator_reconciliation" not in extract_call["user_message"]


def test_no_chat_id_means_no_context_used_or_saved(ingested_session):
    fake = FakeLLMClient(next_tool_call=ToolCall(
        name="aggregator_reconciliation",
        arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
    ))
    answer_question(ingested_session, fake, "How much did Zomato pay us in October?", chat_id=None)

    extract_call = next(c for c in fake.calls if c["method"] == "extract_intent")
    assert extract_call["user_message"] == "How much did Zomato pay us in October?"  # no context prefix
