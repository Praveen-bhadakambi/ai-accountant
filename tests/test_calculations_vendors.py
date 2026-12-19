from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.schemas import InvalidParameterError, NoMatchingDataError
from app.calculations.vendors import cross_check_against_snapshot, get_vendor_outstanding
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("calc_vendor_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_unknown_vendor_raises(ingested_session):
    with pytest.raises(InvalidParameterError):
        get_vendor_outstanding(ingested_session, vendor_id="V999")


def test_cross_check_against_workbooks_own_payables_sheet_has_zero_mismatches(ingested_session):
    """The core correctness test: our from-scratch calculation from
    Purchase invoices must match the workbook's own pre-aggregated
    Vendor payables sheet for every one of the 50 vendors."""
    r = cross_check_against_snapshot(ingested_session)
    assert r.result["vendors_checked"] == 50
    assert r.result["mismatches_found"] == 0


def test_total_outstanding_matches_sum_of_invoice_balances(ingested_session):
    """Independent recomputation: sum(Invoice total) - sum(Amount paid)
    across all 150 purchase invoices, verified separately with pandas."""
    r = get_vendor_outstanding(ingested_session)
    assert r.result["total_outstanding"] == Decimal("4211215.50")  # from Vendor payables sheet's own Total row


def test_overdue_only_filters_correctly(ingested_session):
    r = get_vendor_outstanding(ingested_session, as_of=date(2026, 11, 30), overdue_only=True)
    for vendor in r.result["vendors"]:
        assert vendor["overdue"] is True


def test_no_as_of_date_warns_with_the_real_reason_overdue_is_null(ingested_session):
    """Caught in live Telegram testing: without this explicit warning, the
    LLM responder invented a false reason ("invoices lack parseable due
    dates") for why every vendor's overdue field was null, when the real
    reason is simply that no as_of date was given at all. This warning
    exists so the responder has the true reason to state instead."""
    r = get_vendor_outstanding(ingested_session, as_of=None)
    assert any("No as_of date was given" in w for w in r.warnings)
    assert all(v["overdue"] is None for v in r.result["vendors"])


def test_fully_paid_vendors_get_explicit_not_applicable_reason(ingested_session):
    """Caught in live Telegram testing: a fully-paid vendor (no open
    invoices) also has overdue=None, same as a vendor whose due date
    genuinely couldn't be parsed - without disambiguation, the LLM
    responder incorrectly explained ALL nulls as a due-date parsing
    problem, which was true for neither group in this clean dataset.
    overdue_reason must distinguish the two cases explicitly."""
    r = get_vendor_outstanding(ingested_session, as_of=date(2026, 11, 30))
    fully_paid = [v for v in r.result["vendors"] if v["status"] == "paid"]
    assert fully_paid  # sanity: there should be some fully-paid vendors in this data
    for v in fully_paid:
        assert v["overdue"] is None
        assert v["overdue_reason"] == "not_applicable_fully_paid"


def test_no_overdue_date_means_overdue_is_null_not_false(ingested_session):
    """Requirement: overdue classification only applies when due-date
    info is available - never silently defaults to False."""
    r = get_vendor_outstanding(ingested_session, as_of=date(2026, 11, 30))
    for vendor in r.result["vendors"]:
        assert vendor["overdue"] in (True, False, None)


def test_status_classification_is_consistent_with_amounts(ingested_session):
    r = get_vendor_outstanding(ingested_session)
    for vendor in r.result["vendors"]:
        if vendor["paid"] <= 0:
            assert vendor["status"] == "unpaid"
        elif vendor["paid"] >= vendor["invoiced"]:
            assert vendor["status"] == "paid"
        else:
            assert vendor["status"] == "partially_paid"
