from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.aggregator import get_aggregator_reconciliation_by_outlet
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion
from app.llm.client import ToolCall
from app.llm.pipeline import answer_question
from tests.fakes import FakeLLMClient

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("phase8_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


class TestBiggestGapExplanation:
    def test_explanation_cites_real_numbers_not_invented_ones(self, ingested_session):
        r = get_aggregator_reconciliation_by_outlet(ingested_session, "Zomato", 2026, 10)
        biggest = r.result["by_outlet"][0]  # already sorted by gap size, largest first
        explanation = r.result["biggest_gap_explanation"]
        # The explanation must contain the SAME numbers as the structured
        # result, not a paraphrase the LLM could later misquote.
        assert str(biggest["commission"]) in explanation
        assert str(biggest["gst_on_commission"]) in explanation
        assert str(biggest["penalties"]) in explanation
        assert biggest["outlet_name"] in explanation

    def test_per_outlet_rows_include_contributing_figures(self, ingested_session):
        r = get_aggregator_reconciliation_by_outlet(ingested_session, "Zomato", 2026, 10)
        for row in r.result["by_outlet"]:
            assert "commission" in row
            assert "gst_on_commission" in row
            assert "penalties" in row


class TestDeterministicFooter:
    def test_outlet_performance_answer_includes_table_and_source(self, ingested_session):
        fake = FakeLLMClient(next_tool_call=ToolCall(
            name="outlet_performance",
            arguments={"start_date": "2026-11-01", "end_date": "2026-11-30", "metric": "total_sales"},
        ))
        result = answer_question(ingested_session, fake, "Which outlet did best last month?")
        assert "Source: daily_sales" in result.text
        assert "Koramangala" in result.text
        assert "₹2,401,319.00" in result.text  # deterministic INR formatting, not LLM-generated

    def test_aggregator_by_outlet_answer_includes_table(self, ingested_session):
        fake = FakeLLMClient(next_tool_call=ToolCall(
            name="aggregator_reconciliation",
            arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None, "by_outlet": True},
        ))
        result = answer_question(ingested_session, fake, "Compare Zomato payouts to sales for each outlet in October")
        assert "Indiranagar" in result.text
        assert "₹" in result.text

    def test_single_outlet_aggregator_answer_has_no_table(self, ingested_session):
        """Only the by_outlet breakdown gets a table - a single-outlet/
        combined result has nothing tabular to show."""
        fake = FakeLLMClient(next_tool_call=ToolCall(
            name="aggregator_reconciliation",
            arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
        ))
        result = answer_question(ingested_session, fake, "How much did Zomato pay us in October?")
        assert "Source: daily_sales" in result.text
        lines = result.text.split("\n")
        assert not any(line.startswith("Outlet") and "Sales" in line for line in lines)

    def test_data_quality_summary_answer_works_end_to_end(self, ingested_session):
        fake = FakeLLMClient(next_tool_call=ToolCall(name="data_quality_summary", arguments={}))
        result = answer_question(ingested_session, fake, "Are there any data quality issues?")
        assert result.kind == "answer"
        assert "Source: data_quality_log" in result.text
