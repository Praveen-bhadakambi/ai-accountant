"""
Validates that every sheet the ingestion pipeline is about to read still
has the columns it expects, BEFORE any cleaning or loading touches it.

Per assignment rule 4 ("never assume spreadsheet column names"), these
lists were captured by actually inspecting the workbook (scripts/explore_data.py,
DATA_ANALYSIS.md Section 2) - they are not guessed. If a future copy of the
workbook is missing a column, ingestion fails fast with a clear error
instead of silently loading nulls into a column we're trusting to be real.
"""

import pandas as pd

EXPECTED_COLUMNS: dict[str, list[str]] = {
    "Outlets": [
        "Outlet code", "Outlet", "Format", "Swiggy restaurant ID",
        "Zomato restaurant ID", "Outlet manager",
    ],
    "Daily sales": [
        "Date", "Outlet code", "Outlet", "Channel", "Orders", "Gross sales",
        "Discounts", "Loyalty redeemed", "Net sales", "GST @5%", "Total billed",
        "Cash", "UPI", "Card", "Collected by aggregator / on credit",
        "Aggregator commission", "GST on commission", "Penalties",
    ],
    "Catering invoices": [
        "Invoice no", "Invoice date", "Event date", "Client", "Billed by outlet",
        "Invoice total", "Amount received", "Balance", "Status",
    ],
    "Aggregator payouts": [
        "Settlement ID", "Aggregator", "Restaurant ID", "Period from", "Period to",
        "Net order value", "Commission", "GST on commission (18%)", "Penalties",
        "Payout expected", "Payout date", "Amount received", "UTR", "Difference", "Status",
    ],
    "Vendors": [
        "Vendor ID", "Vendor name", "Category", "Status", "GSTIN",
        "Credit days", "Onboarded on",
    ],
    "Purchase invoices": [
        "Vendor invoice no", "Invoice date", "Vendor ID", "Vendor name (as on bill)",
        "Bill to", "Category", "Taxable value", "GST rate", "Invoice total",
        "Due date", "Amount paid", "Balance due", "Payment status", "Payment ref",
    ],
    "Vendor payables": [
        "Vendor ID", "Vendor name", "Outstanding", "Not yet due",
        "Overdue 1-30 days", "Overdue 31-60 days", "Overdue 61-90 days", "Overdue 90+ days",
    ],
    "Petty cash": [
        "Date", "Outlet", "Item", "Amount", "Bill available", "Paid by (cashier)",
    ],
    "Cash-UPI variance": [
        "Date", "Outlet", "Cashier", "Cash difference", "UPI difference", "Net difference",
    ],
    "Bank accounts": [
        "Account", "Bank", "Opening balance 1 Sep 2026",
    ],
    "Bank statement": [
        "Txn date", "Narration", "Ref no", "Withdrawal (Dr)", "Deposit (Cr)", "Balance",
    ],
}


class SchemaValidationError(Exception):
    """Raised when a sheet is missing a column the pipeline depends on."""


def validate_columns(sheet_name: str, df: pd.DataFrame) -> None:
    expected = EXPECTED_COLUMNS.get(sheet_name)
    if expected is None:
        return  # no expectations registered for this sheet - nothing to check
    missing = [col for col in expected if col not in df.columns]
    if missing:
        raise SchemaValidationError(
            f"Sheet '{sheet_name}' is missing expected column(s): {missing}. "
            f"Found columns: {list(df.columns)}. "
            "Refusing to ingest this sheet rather than guess at missing data."
        )
