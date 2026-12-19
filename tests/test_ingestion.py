"""
Integration tests for the ingestion pipeline, run against the real
workbook (data/Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx) and an
isolated, disposable SQLite database - never the project's real
ai_accountant.db.

Expected row counts are the ones independently verified in
DATA_ANALYSIS.md Section 1 / Phase 1 exploration, not invented.
"""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.config import DEFAULT_WORKBOOK_PATH
from app.db.models import (
    AggregatorPayout,
    BankStatementLine,
    DailySale,
    DataQualityLog,
    ImportBatch,
    Outlet,
    PurchaseInvoice,
    Vendor,
)
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(),
    reason="Requires the real workbook in data/ - not present in this environment.",
)


@pytest.fixture
def test_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test_ingest.db'}")
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_ingestion_runs_without_error(test_session):
    summary = run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    assert summary.rows_flagged == 0  # the clean, final state of this workbook


def test_row_counts_match_verified_phase1_counts(test_session):
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)

    assert test_session.scalar(select(func.count()).select_from(Outlet)) == 9
    assert test_session.scalar(select(func.count()).select_from(Vendor)) == 100
    assert test_session.scalar(select(func.count()).select_from(DailySale)) == 2946
    assert test_session.scalar(select(func.count()).select_from(AggregatorPayout)) == 208
    assert test_session.scalar(select(func.count()).select_from(PurchaseInvoice)) == 150


def test_no_unresolved_outlets_after_alias_fixes(test_session):
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    unresolved = test_session.scalar(
        select(func.count()).select_from(DataQualityLog).where(
            DataQualityLog.issue_type == "unresolved_outlet"
        )
    )
    assert unresolved == 0


def test_no_unparseable_dates_after_cleaning(test_session):
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    unparsed = test_session.scalar(
        select(func.count()).select_from(DataQualityLog).where(
            DataQualityLog.issue_type == "unparseable_date"
        )
    )
    assert unparsed == 0


def test_bank_statement_links_to_aggregator_payouts(test_session):
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    linked = test_session.scalar(
        select(func.count()).select_from(BankStatementLine).where(
            BankStatementLine.linked_entity_type == "aggregator_payout"
        )
    )
    # 208 settlements total, 18 not yet paid out (no UTR to match) per Phase 1
    assert linked == 208 - 18


def test_bank_statement_links_to_purchase_invoices(test_session):
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    linked = test_session.scalar(
        select(func.count()).select_from(BankStatementLine).where(
            BankStatementLine.linked_entity_type == "purchase_invoice"
        )
    )
    assert linked == 84  # verified Payment ref <-> Ref no match count, Phase 2


def test_rerun_does_not_duplicate_records(test_session):
    """Requirement 12: ingestion must be safe to rerun without duplicating
    records. Runs the pipeline twice against the same database and checks
    row counts are identical, not doubled."""
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    first_count = test_session.scalar(select(func.count()).select_from(DailySale))

    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    second_count = test_session.scalar(select(func.count()).select_from(DailySale))

    assert first_count == second_count == 2946

    batch_count = test_session.scalar(select(func.count()).select_from(ImportBatch))
    assert batch_count == 1  # old batch is replaced, not accumulated


def test_vendor_payables_total_row_excluded(test_session):
    """DATA_ANALYSIS.md 3-D: the 'Total' row in Vendor payables is a
    spreadsheet grand-total, not a vendor, and must not become a row."""
    from app.db.models import VendorPayablesSnapshot

    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=test_session)
    total_row = test_session.scalar(
        select(func.count()).select_from(VendorPayablesSnapshot).where(
            VendorPayablesSnapshot.vendor_id == "Total"
        )
    )
    assert total_row == 0
