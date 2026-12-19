from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.cash import get_cash_position
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("calc_cash_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_closing_balance_matches_the_literal_last_bank_statement_row(ingested_session):
    """Verified against the actual last row (by original sheet order,
    since Balance is a running total dependent on sequence, not calendar
    date alone) of the raw Bank statement sheet: 19,165,031.95."""
    r = get_cash_position(ingested_session, as_of=date(2026, 11, 30))
    assert r.result["cash_available"] == Decimal("19165031.95")


def test_overdue_only_liability_is_smaller_than_all_outstanding(ingested_session):
    overdue = get_cash_position(ingested_session, as_of=date(2026, 11, 30), overdue_only=True)
    everything = get_cash_position(ingested_session, as_of=date(2026, 11, 30), overdue_only=False)
    assert overdue.result["total_vendor_liabilities"] <= everything.result["total_vendor_liabilities"]


def test_projected_balance_equals_cash_minus_liabilities(ingested_session):
    r = get_cash_position(ingested_session, as_of=date(2026, 11, 30), overdue_only=True)
    expected = r.result["cash_available"] - r.result["total_vendor_liabilities"]
    assert r.result["projected_balance_after_payment"] == expected


def test_assumptions_disclose_the_upi_card_double_count_risk(ingested_session):
    """The one thing this function must never do silently: double-count
    UPI/card takings that are already reflected in the bank balance."""
    r = get_cash_position(ingested_session, as_of=date(2026, 11, 30))
    assert any("double-count" in a for a in r.assumptions)
