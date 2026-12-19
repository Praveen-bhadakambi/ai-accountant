from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion
from app.llm.exceptions import ClarificationNeeded
from app.llm.intent_parser import ParsedIntent
from app.llm.router import execute_intent
from app.llm.schemas import AggregatorReconciliationParams, VendorOutstandingParams

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("llm_router_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_routes_to_aggregator_reconciliation_with_correct_result(ingested_session):
    intent = ParsedIntent(
        name="aggregator_reconciliation",
        params=AggregatorReconciliationParams(aggregator="Zomato", year=2026, month=10, outlet=None),
    )
    result = execute_intent(ingested_session, intent)
    assert result.result["sales_side"]["net_sales"] == Decimal("2883611.00")


def test_outlet_name_resolves_to_code_and_filters_correctly(ingested_session):
    intent = ParsedIntent(
        name="aggregator_reconciliation",
        params=AggregatorReconciliationParams(aggregator="Zomato", year=2026, month=10, outlet="Koramangala"),
    )
    result = execute_intent(ingested_session, intent)
    assert result.result["outlet_code"] == "BLR01"


def test_unknown_outlet_name_raises_clarification_needed(ingested_session):
    intent = ParsedIntent(
        name="aggregator_reconciliation",
        params=AggregatorReconciliationParams(aggregator="Zomato", year=2026, month=10, outlet="Nonexistent Place"),
    )
    with pytest.raises(ClarificationNeeded):
        execute_intent(ingested_session, intent)


def test_vendor_name_resolves_by_partial_match(ingested_session):
    intent = ParsedIntent(
        name="vendor_outstanding",
        params=VendorOutstandingParams(vendor="Raghavendra Rice Traders", as_of=date(2026, 11, 30)),
    )
    result = execute_intent(ingested_session, intent)
    assert result.result["vendor_count"] == 1
