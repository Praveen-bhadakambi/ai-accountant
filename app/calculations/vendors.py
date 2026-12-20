"""
Part B: vendor outstanding balances.

Source of truth: Purchase invoices (transactional). Vendor_payables_snapshot
(the workbook's own pre-aggregated "Vendor payables" sheet) is used only as
an independent cross-check, never as the primary calculation - see
ARCHITECTURE.md Section 3/5.

"Avoid double-counting partial payments": each Purchase invoices row already
carries its own cumulative Amount paid - there is no separate payments
table to sum across multiple times. Grouping and summing each invoice
row exactly once (which these functions do) is what prevents double-
counting; it is not something that needs separate deduplication logic
on top, since there is nothing to deduplicate against.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calculations._tracing import build_source_reference, duplicate_warning
from app.calculations.schemas import CalculationResult, InvalidParameterError, NoMatchingDataError
from app.db.models import PurchaseInvoice, Vendor, VendorPayablesSnapshot

STATUS_UNPAID = "unpaid"
STATUS_PARTIALLY_PAID = "partially_paid"
STATUS_PAID = "paid"


def _classify_status(invoiced: Decimal, paid: Decimal) -> str:
    if paid <= 0:
        return STATUS_UNPAID
    if paid >= invoiced:
        return STATUS_PAID
    return STATUS_PARTIALLY_PAID


def get_vendor_outstanding(
    session: Session,
    vendor_id: str | None = None,
    as_of: date | None = None,
    overdue_only: bool = False,
) -> CalculationResult:
    """Per-vendor invoiced / paid / outstanding, computed fresh from
    Purchase invoices (never from the pre-aggregated Vendor payables sheet).

    overdue classification only applies when due_date is not null for a
    given invoice (assignment requirement: "support overdue classification
    only when due-date information is available"). An invoice with no
    parseable due_date contributes to outstanding totals but is marked
    overdue=None (unknown), never guessed as overdue or not.
    """
    if vendor_id is not None and session.get(Vendor, vendor_id) is None:
        raise InvalidParameterError(f"unknown vendor_id {vendor_id!r}")

    stmt = select(PurchaseInvoice)
    if vendor_id:
        stmt = stmt.where(PurchaseInvoice.vendor_id == vendor_id)
    invoices = list(session.scalars(stmt))
    if not invoices:
        raise NoMatchingDataError(
            f"No purchase invoices found" + (f" for vendor {vendor_id}" if vendor_id else "")
        )

    by_vendor: dict[str, list[PurchaseInvoice]] = {}
    for inv in invoices:
        by_vendor.setdefault(inv.vendor_id, []).append(inv)

    vendors_by_id = {v.vendor_id: v for v in session.scalars(select(Vendor))}

    results = []
    unknown_due_date_count = 0
    for vid, inv_list in by_vendor.items():
        invoiced = sum((i.invoice_total for i in inv_list), Decimal("0"))
        paid = sum((i.amount_paid for i in inv_list), Decimal("0"))
        outstanding = invoiced - paid
        status = _classify_status(invoiced, paid)

        overdue = None
        days_overdue = None
        overdue_reason = None
        overdue_amount = Decimal("0")
        if as_of is not None:
            open_invoices = [i for i in inv_list if i.balance_due > 0]
            dated = [i for i in open_invoices if i.due_date is not None]
            undated = [i for i in open_invoices if i.due_date is None]
            unknown_due_date_count += len(undated)
            # A vendor can have BOTH overdue and not-yet-due invoices at
            # once (confirmed in the real data, e.g. Malnad Oil Mills:
            # ₹328,566 total outstanding, only ₹98,143.50 actually overdue).
            # overdue_amount sums ONLY the invoices that are themselves
            # past due - never the vendor's whole balance - so "what do we
            # owe overdue vendors" doesn't silently include money not yet due.
            overdue_invoices = [i for i in dated if i.due_date < as_of]
            overdue_amount = sum((i.balance_due for i in overdue_invoices), Decimal("0"))
            if overdue_invoices:
                most_overdue = max(overdue_invoices, key=lambda i: (as_of - i.due_date).days)
                days_overdue = (as_of - most_overdue.due_date).days
                overdue = True
            elif dated:
                overdue = False  # has open, dated invoices, but none are past due yet
            elif open_invoices:
                # Has unpaid balance, but every open invoice is missing a
                # parseable due date - genuinely unknown, not inapplicable.
                overdue = None
                overdue_reason = "unknown_due_date_missing"
            else:
                # No open invoices at all (fully paid) - "overdue" doesn't
                # apply, which is a different reason than missing due-date
                # data. Disambiguated explicitly so nothing downstream (the
                # LLM included) has to guess which case produced a null.
                overdue = None
                overdue_reason = "not_applicable_fully_paid"

        if overdue_only and overdue is not True:
            continue

        vendor = vendors_by_id.get(vid)
        results.append({
            "vendor_id": vid,
            "vendor_name": vendor.vendor_name if vendor else None,
            "invoiced": invoiced,
            "paid": paid,
            "outstanding": outstanding,
            "overdue_amount": overdue_amount,
            "status": status,
            "overdue": overdue,
            "overdue_reason": overdue_reason,
            "days_overdue": days_overdue,
            "invoice_count": len(inv_list),
        })

    if overdue_only and not results:
        raise NoMatchingDataError("No overdue vendors found as of the given date")

    results.sort(key=lambda r: r["outstanding"], reverse=True)

    warnings = []
    w = duplicate_warning(session, "Purchase invoices")
    if w:
        warnings.append(w)
    if as_of is None:
        # Give the responder (Phase 5) the REAL reason every vendor's
        # overdue field is null, so it states that reason rather than
        # inventing a plausible-sounding but false one (e.g. blaming
        # unparseable due dates, which were verified 100% clean in
        # Phase 3 - DATA_ANALYSIS.md / test_no_unparseable_dates_after_cleaning).
        warnings.append(
            "No as_of date was given, so overdue status was not evaluated for any vendor "
            "(every vendor's 'overdue' field is null for this reason, not because of missing/bad due-date data)."
        )
    elif unknown_due_date_count:
        warnings.append(
            f"{unknown_due_date_count} open invoice(s) have no parseable due date - "
            f"overdue status for the affected vendor(s) is reported as unknown (null), not guessed."
        )

    return CalculationResult(
        result={
            "as_of": as_of.isoformat() if as_of else None,
            "vendor_count": len(results),
            # When filtering to overdue vendors, the meaningful total is
            # what's actually overdue, not those vendors' entire balance
            # (which may include not-yet-due amounts too) - see
            # overdue_amount above for why this distinction is real.
            "total_outstanding": sum(
                (r["overdue_amount"] if overdue_only else r["outstanding"] for r in results), Decimal("0")
            ),
            "vendors": results,
        },
        assumptions=[
            "Computed fresh from Purchase invoices (Invoice total - Amount paid per invoice), "
            "not from the workbook's own 'Vendor payables' report, which is used only as a cross-check.",
            "overdue is null (unknown), not False, when an open invoice has no parseable due date.",
            "When overdue_only is set, total_outstanding and each vendor's figure reported is the overdue "
            "PORTION of their balance only - a vendor can simultaneously have an overdue amount and a "
            "separate not-yet-due amount; the latter is excluded here even though it's part of 'outstanding'.",
        ],
        warnings=warnings,
        sources=[
            build_source_reference("purchase_invoices", "All purchase invoices considered" if not vendor_id
                                    else f"Purchase invoices for vendor {vendor_id}", invoices),
        ],
    )


def cross_check_against_snapshot(session: Session) -> CalculationResult:
    """Independent cross-check: compares our from-scratch Purchase-invoices
    calculation against the workbook's own pre-aggregated 'Vendor payables'
    sheet (as of 30 Nov 2026). A mismatch is reported, not hidden or
    silently resolved in either direction - ARCHITECTURE.md Section 7."""
    computed = get_vendor_outstanding(session)
    computed_by_vendor = {v["vendor_id"]: v["outstanding"] for v in computed.result["vendors"]}

    snapshot_rows = list(session.scalars(select(VendorPayablesSnapshot)))
    if not snapshot_rows:
        raise NoMatchingDataError("No vendor_payables_snapshot rows found - was Phase 3 ingestion run?")

    mismatches = []
    for snap in snapshot_rows:
        computed_value = computed_by_vendor.get(snap.vendor_id, Decimal("0"))
        if computed_value != snap.outstanding:
            mismatches.append({
                "vendor_id": snap.vendor_id,
                "computed_outstanding": computed_value,
                "snapshot_outstanding": snap.outstanding,
                "difference": computed_value - snap.outstanding,
            })

    return CalculationResult(
        result={
            "vendors_checked": len(snapshot_rows),
            "mismatches_found": len(mismatches),
            "mismatches": mismatches,
        },
        assumptions=["Snapshot is the workbook's own 'Vendor payables' sheet as of 30 Nov 2026."],
        warnings=["Mismatches found - see result.mismatches"] if mismatches else [],
        sources=[
            build_source_reference("vendor_payables_snapshot", "All vendor payables snapshot rows", snapshot_rows),
        ],
    )
