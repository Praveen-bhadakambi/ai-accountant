"""
Referential integrity and uniqueness checks on the ingested database.
Primary-key uniqueness is enforced by SQLite itself (ingestion would
outright fail on a violation), so these tests focus on what SQLite does
NOT enforce by default: foreign-key references actually pointing at real
rows (SQLite does not enforce FK constraints unless explicitly turned on,
which this project does not do, trading strict enforcement for the
simpler ingestion-time resolution/logging approach in Phase 3/4).
"""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.config import DEFAULT_WORKBOOK_PATH
from app.db.models import (
    AggregatorPayout,
    CashUpiVariance,
    DailySale,
    Outlet,
    PettyCash,
    PurchaseInvoice,
    Vendor,
)
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("integrity_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def _orphans(session, child_model, fk_column, parent_model, parent_pk):
    known_ids = {getattr(p, parent_pk) for p in session.scalars(select(parent_model))}
    orphans = []
    for row in session.scalars(select(child_model)):
        value = getattr(row, fk_column)
        if value is not None and value not in known_ids:
            orphans.append(value)
    return orphans


def test_no_orphaned_outlet_codes_in_daily_sales(ingested_session):
    assert _orphans(ingested_session, DailySale, "outlet_code", Outlet, "outlet_code") == []


def test_no_orphaned_outlet_codes_in_petty_cash(ingested_session):
    assert _orphans(ingested_session, PettyCash, "outlet_code", Outlet, "outlet_code") == []


def test_no_orphaned_outlet_codes_in_cash_upi_variance(ingested_session):
    assert _orphans(ingested_session, CashUpiVariance, "outlet_code", Outlet, "outlet_code") == []


def test_no_orphaned_outlet_codes_in_aggregator_payouts(ingested_session):
    assert _orphans(ingested_session, AggregatorPayout, "outlet_code", Outlet, "outlet_code") == []


def test_no_orphaned_vendor_ids_in_purchase_invoices(ingested_session):
    assert _orphans(ingested_session, PurchaseInvoice, "vendor_id", Vendor, "vendor_id") == []


def test_no_duplicate_outlet_codes(ingested_session):
    total = ingested_session.scalar(select(func.count()).select_from(Outlet))
    distinct = ingested_session.scalar(select(func.count(func.distinct(Outlet.outlet_code))))
    assert total == distinct == 9


def test_no_duplicate_vendor_ids(ingested_session):
    total = ingested_session.scalar(select(func.count()).select_from(Vendor))
    distinct = ingested_session.scalar(select(func.count(func.distinct(Vendor.vendor_id))))
    assert total == distinct == 100


def test_no_negative_money_values_in_daily_sales(ingested_session):
    rows = list(ingested_session.scalars(select(DailySale)))
    for r in rows:
        assert r.net_sales >= 0
        assert r.gross_sales >= 0
        assert r.total_billed >= 0
