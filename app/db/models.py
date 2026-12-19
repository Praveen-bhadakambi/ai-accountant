"""
SQLAlchemy models — one per table in ARCHITECTURE.md Section 3.

Design notes (see ARCHITECTURE.md for the full reasoning):
- Money columns use Numeric(14, 2), never Float, so values round-trip through
  Python's Decimal without binary floating-point drift.
- Every base fact table carries source_row_number + import_batch_id so any
  number the app reports can be traced back to an exact row in the original
  workbook (ARCHITECTURE.md Section 5).
- outlet_code / vendor_id are used as join keys everywhere, never names,
  because Phase 1 found vendor and outlet *names* are inconsistent across
  sheets - the IDs are not.
- This phase does NOT create a sales_summary_snapshot table. The "Summary"
  sheet is several stacked mini-tables, not one table (Phase 1, Section 1),
  and parsing it reliably needs dedicated logic not yet designed. Deferred
  explicitly rather than hacked in - see ingestion summary output.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Operational tables
# ---------------------------------------------------------------------------

class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_filename: Mapped[str] = mapped_column(String(255))
    file_checksum: Mapped[str] = mapped_column(String(64), index=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime)
    rows_flagged: Mapped[int] = mapped_column(Integer, default=0)


class ConversationState(Base):
    """One row per Telegram chat, holding only the last resolved intent
    and its parameters (ARCHITECTURE.md Section 6: simple, last-turn-wins
    state - enough to resolve a follow-up like 'what about November?'
    without requiring the user to restate everything, without building a
    full multi-turn transcript store the assignment doesn't ask for).
    Keyed by chat_id so each Telegram user's context is fully isolated
    from every other user's."""

    __tablename__ = "conversation_state"

    chat_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_intent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_params_json: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class DataQualityLog(Base):
    __tablename__ = "data_quality_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    source_sheet: Mapped[str] = mapped_column(String(64))
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issue_type: Mapped[str] = mapped_column(String(64))
    raw_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolution: Mapped[str] = mapped_column(String(255))


# ---------------------------------------------------------------------------
# Master data
# ---------------------------------------------------------------------------

class Outlet(Base):
    __tablename__ = "outlets"

    outlet_code: Mapped[str] = mapped_column(String(10), primary_key=True)
    outlet_name: Mapped[str] = mapped_column(String(100))
    format: Mapped[str | None] = mapped_column(String(100), nullable=True)
    swiggy_restaurant_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    zomato_restaurant_id: Mapped[str | None] = mapped_column(String(20), nullable=True)
    manager: Mapped[str | None] = mapped_column(String(100), nullable=True)


class OutletAlias(Base):
    """Maps a raw outlet value seen in some sheet (a code, a misspelling)
    to the canonical outlet_code. Built in ingestion/outlet_aliases.py from
    the specific inconsistencies Phase 1 verified - never fuzzy-matched."""

    __tablename__ = "outlet_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    raw_value: Mapped[str] = mapped_column(String(100), unique=True)
    outlet_code: Mapped[str] = mapped_column(ForeignKey("outlets.outlet_code"))


class Vendor(Base):
    __tablename__ = "vendors"

    vendor_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(150))
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    credit_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    onboarded_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class BankAccount(Base):
    __tablename__ = "bank_accounts"

    account_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_name: Mapped[str] = mapped_column(String(100))
    bank: Mapped[str | None] = mapped_column(String(100), nullable=True)
    opening_balance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)


# ---------------------------------------------------------------------------
# Fact tables
# ---------------------------------------------------------------------------

class DailySale(Base):
    __tablename__ = "daily_sales"
    __table_args__ = (UniqueConstraint("import_batch_id", "source_row_number", name="uq_daily_sales_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sale_date: Mapped[date] = mapped_column(Date)
    outlet_code: Mapped[str] = mapped_column(ForeignKey("outlets.outlet_code"))
    channel: Mapped[str] = mapped_column(String(20))
    orders: Mapped[int] = mapped_column(Integer)
    gross_sales: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    discounts: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    loyalty_redeemed: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    net_sales: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    gst: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_billed: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cash: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    upi: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    card: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    aggregator_collected: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    aggregator_commission: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    gst_on_commission: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    penalties: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class CateringInvoice(Base):
    __tablename__ = "catering_invoices"

    invoice_no: Mapped[str] = mapped_column(String(30), primary_key=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    client: Mapped[str | None] = mapped_column(String(150), nullable=True)
    outlet_code: Mapped[str] = mapped_column(ForeignKey("outlets.outlet_code"))
    invoice_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    amount_received: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    balance: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class AggregatorPayout(Base):
    __tablename__ = "aggregator_payouts"

    settlement_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    aggregator: Mapped[str] = mapped_column(String(20))
    restaurant_id_raw: Mapped[str] = mapped_column(String(20))
    outlet_code: Mapped[str | None] = mapped_column(ForeignKey("outlets.outlet_code"), nullable=True)
    period_from: Mapped[date] = mapped_column(Date)
    period_to: Mapped[date] = mapped_column(Date)
    net_order_value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    commission: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    gst_on_commission: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    penalties: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    payout_expected: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    payout_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_received: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    utr: Mapped[str | None] = mapped_column(String(30), nullable=True)
    difference: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class PurchaseInvoice(Base):
    __tablename__ = "purchase_invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vendor_invoice_no: Mapped[str] = mapped_column(String(30))
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    invoice_date_raw: Mapped[str] = mapped_column(String(50))
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.vendor_id"))
    vendor_name_on_bill: Mapped[str] = mapped_column(String(150))
    outlet_code: Mapped[str | None] = mapped_column(ForeignKey("outlets.outlet_code"), nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    invoice_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    balance_due: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    payment_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_ref: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class VendorPayablesSnapshot(Base):
    """Cross-check only - the workbook's own pre-aggregated payables report
    as of 30 Nov 2026. Never used as a primary source (ARCHITECTURE.md
    Section 3). The 'Total' row found in Phase 1 is excluded at ingestion."""

    __tablename__ = "vendor_payables_snapshot"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.vendor_id"))
    outstanding: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    overdue_1_30: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    overdue_31_60: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    overdue_61_90: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    overdue_90_plus: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    as_of_date: Mapped[date] = mapped_column(Date)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class PettyCash(Base):
    __tablename__ = "petty_cash"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    txn_date: Mapped[date] = mapped_column(Date)
    outlet_code: Mapped[str | None] = mapped_column(ForeignKey("outlets.outlet_code"), nullable=True)
    item: Mapped[str | None] = mapped_column(String(150), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    bill_available: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cashier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class CashUpiVariance(Base):
    __tablename__ = "cash_upi_variance"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    txn_date: Mapped[date] = mapped_column(Date)
    outlet_code: Mapped[str | None] = mapped_column(ForeignKey("outlets.outlet_code"), nullable=True)
    cashier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cash_difference: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    upi_difference: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    net_difference: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))


class BankStatementLine(Base):
    __tablename__ = "bank_statement"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    txn_date: Mapped[date] = mapped_column(Date)
    narration: Mapped[str] = mapped_column(String(255))
    ref_no: Mapped[str | None] = mapped_column(String(50), nullable=True)
    withdrawal: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    deposit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    balance: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    linked_entity_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    linked_entity_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
