"""
Tests for app/calculations/aggregator.py, verified against both the raw
workbook (independent pandas recomputation) and the workbook's own
Difference column, as documented in each test's docstring/comments.
"""

from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.aggregator import get_aggregator_reconciliation, get_aggregator_reconciliation_by_outlet
from app.calculations.schemas import InvalidParameterError, NoMatchingDataError
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("calc_agg_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_invalid_aggregator_raises(ingested_session):
    with pytest.raises(InvalidParameterError):
        get_aggregator_reconciliation(ingested_session, "UberEats", 2026, 10)


def test_no_data_for_out_of_range_month_raises(ingested_session):
    with pytest.raises(NoMatchingDataError):
        get_aggregator_reconciliation(ingested_session, "Zomato", 2027, 1)


def test_zomato_october_sales_side_matches_independent_recomputation(ingested_session):
    """Verified by independently recomputing from Daily sales with pandas
    (see the chat transcript / README for the exact script): gross_sales
    3,203,720; net_sales 2,883,611; 248 rows."""
    r = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    assert r.result["sales_side"]["gross_sales"] == Decimal("3203720.00")
    assert r.result["sales_side"]["net_sales"] == Decimal("2883611.00")
    assert r.sources[0].row_count == 248


def test_zomato_october_settlement_side_matches_independent_recomputation(ingested_session):
    """Verified against independent pandas recomputation: net_order_value
    3,227,579; 40 settlements filtered by Payout date in October."""
    r = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    assert r.result["settlement_side"]["net_order_value"] == Decimal("3227579.00")
    assert r.sources[1].row_count == 40


def test_sales_vs_settlement_gap_matches_independent_recomputation(ingested_session):
    r = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    assert r.result["reconciliation"]["sales_vs_settlement_gap"] == Decimal("-343968.00")


def test_payout_vs_bank_gap_matches_sheets_own_difference_column(ingested_session):
    """Verified against the sheet's own 'Difference' column, summed over
    the settled (non-null Amount received) rows only: -1200.00. This test
    specifically guards against the bug caught during development, where
    payout_expected was summed over all rows (including unsettled ones)
    instead of only the settled rows being compared against."""
    r = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    assert r.result["reconciliation"]["payout_vs_bank_gap"] == Decimal("-1200.00")


def test_pending_settlements_are_flagged_not_hidden(ingested_session):
    r = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    assert r.result["settlement_side"]["settlements_pending"] == 2
    assert any("not been paid out yet" in w for w in r.warnings)


def test_by_outlet_breakdown_sums_to_overall_total(ingested_session):
    overall = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10)
    by_outlet = get_aggregator_reconciliation_by_outlet(ingested_session, "Zomato", 2026, 10)

    summed_net_sales = sum((row["net_sales"] for row in by_outlet.result["by_outlet"]), Decimal("0"))
    assert summed_net_sales == overall.result["sales_side"]["net_sales"]
    assert len(by_outlet.result["by_outlet"]) == 8  # all 8 physical outlets


def test_outlet_level_filter_matches_its_slice_of_the_breakdown(ingested_session):
    by_outlet = get_aggregator_reconciliation_by_outlet(ingested_session, "Zomato", 2026, 10)
    koramangala = next(r for r in by_outlet.result["by_outlet"] if r["outlet_code"] == "BLR01")

    single_outlet = get_aggregator_reconciliation(ingested_session, "Zomato", 2026, 10, outlet_code="BLR01")
    assert single_outlet.result["sales_side"]["net_sales"] == koramangala["net_sales"]
