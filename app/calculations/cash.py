"""
Part D: cash position.

Ground truth for "cash available" is the Bank statement's own running
Balance column (ARCHITECTURE.md Section 3/5) - not a sum reconstructed
from UPI/cash/card records, because Bank accounts' own notes say UPI and
card sales settle INTO this same account next day, so summing those
sheets separately and adding them to the bank balance would double-count
money that's already reflected in the balance. This module states that
explicitly as a limitation rather than silently avoiding or causing the
double-count.

"Cash" here therefore means: the bank balance as of the closest
transaction date on or before `as_of`. Petty cash and till cash on
hand at outlets are NOT added to this figure - stated as an explicit
limitation below, not assumed away.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calculations._tracing import build_source_reference
from app.calculations.schemas import CalculationResult, NoMatchingDataError
from app.db.models import BankStatementLine, PurchaseInvoice


def get_cash_position(
    session: Session,
    as_of: date | None = None,
    overdue_only: bool = False,
) -> CalculationResult:
    """Current bank balance, total vendor liabilities outstanding, and the
    projected balance after paying them (either all outstanding invoices,
    or only the overdue ones, per overdue_only)."""
    stmt = select(BankStatementLine).order_by(BankStatementLine.txn_date, BankStatementLine.id)
    if as_of is not None:
        stmt = stmt.where(BankStatementLine.txn_date <= as_of)
    bank_rows = list(session.scalars(stmt))
    if not bank_rows:
        raise NoMatchingDataError(f"No bank statement rows found" + (f" on or before {as_of}" if as_of else ""))

    latest = bank_rows[-1]
    cash_available = latest.balance
    balance_as_of_date = latest.txn_date

    # Vendor liabilities: import here (not at module top) to avoid a
    # circular import between vendors.py and cash.py.
    from app.calculations.vendors import get_vendor_outstanding

    try:
        vendor_result = get_vendor_outstanding(
            session,
            as_of=as_of if as_of else balance_as_of_date,
            overdue_only=overdue_only,
        )
        total_liabilities = vendor_result.result["total_outstanding"]
        vendor_count = vendor_result.result["vendor_count"]
        vendor_warnings = vendor_result.warnings
    except NoMatchingDataError:
        total_liabilities = Decimal("0")
        vendor_count = 0
        vendor_warnings = []

    projected_balance = cash_available - total_liabilities

    warnings = list(vendor_warnings)
    if balance_as_of_date != (as_of or balance_as_of_date):
        warnings.append(
            f"No bank statement row dated exactly {as_of}; used the latest available row, "
            f"dated {balance_as_of_date}."
        )

    return CalculationResult(
        result={
            "as_of_requested": as_of.isoformat() if as_of else None,
            "balance_as_of_date": balance_as_of_date.isoformat(),
            "cash_available": cash_available,
            "vendor_count_included": vendor_count,
            "total_vendor_liabilities": total_liabilities,
            "liabilities_scope": "overdue_only" if overdue_only else "all_outstanding",
            "projected_balance_after_payment": projected_balance,
        },
        assumptions=[
            "cash_available is the main operating account's own running balance from Bank statement - "
            "the only sheet recording actual confirmed cash movement (ARCHITECTURE.md Section 3/5).",
            "UPI, card, and cash takings are NOT added on top of this balance, because Bank accounts' own "
            "notes state they settle into this same account the next day - adding them separately would "
            "double-count money already reflected in the balance.",
            "Petty cash floats held at outlets are not included - they are a minor, separately-tracked "
            "operating expense, not a liquid cash reserve the business could draw on to pay vendors.",
            "'What happens if we pay them this week' assumes payment happens at today's balance with no "
            "other cash movement in between (no incoming sales, no other scheduled payments) - a simplification, "
            "not a cash-flow forecast.",
        ],
        warnings=warnings,
        sources=[
            build_source_reference("bank_statement", "All rows up to the balance date used", bank_rows),
        ],
    )
