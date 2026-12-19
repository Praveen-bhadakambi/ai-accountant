"""
Part A: aggregator (Swiggy/Zomato) reconciliation.

Two distinct date concepts are kept separate throughout, per
DATA_ANALYSIS.md Section 8-1/8-2 and the assignment's own requirement to
"preserve the distinction between sales and settlement dates":
- SALES side: Daily sales.Date (sale_date) - when the order happened.
- SETTLEMENT side: Aggregator payouts.Payout date - when the aggregator
  actually paid us (the default documented and applied in Phase 1/2).
A payout dated in month M can settle sales from a different month - this
module reports both ranges explicitly rather than implying they're the
same period.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calculations._dates import month_bounds
from app.calculations._tracing import build_source_reference, duplicate_warning
from app.calculations.schemas import CalculationResult, InvalidParameterError, NoMatchingDataError
from app.db.models import AggregatorPayout, DailySale, Outlet

VALID_AGGREGATORS = {"Swiggy", "Zomato"}


def _validate_aggregator(aggregator: str) -> str:
    if aggregator not in VALID_AGGREGATORS:
        raise InvalidParameterError(f"aggregator must be one of {VALID_AGGREGATORS}, got {aggregator!r}")
    return aggregator


def _validate_outlet(session: Session, outlet_code: str | None) -> None:
    if outlet_code is None:
        return
    if session.get(Outlet, outlet_code) is None:
        raise InvalidParameterError(f"unknown outlet_code {outlet_code!r}")


def get_aggregator_reconciliation(
    session: Session,
    aggregator: str,
    year: int,
    month: int,
    outlet_code: str | None = None,
) -> CalculationResult:
    """Reconciles what the sales records show for this aggregator's
    channel in a given month against what the aggregator's own
    settlement records show was paid out in that same month.

    SALES side: Daily sales rows where Channel == aggregator and
    sale_date falls in [year, month].
    SETTLEMENT side: Aggregator payouts rows where Aggregator == aggregator
    and payout_date falls in [year, month] (the documented default -
    DATA_ANALYSIS.md Section 8-1).
    """
    aggregator = _validate_aggregator(aggregator)
    _validate_outlet(session, outlet_code)
    month_start, month_end = month_bounds(year, month)

    sales_stmt = select(DailySale).where(
        DailySale.channel == aggregator,
        DailySale.sale_date >= month_start,
        DailySale.sale_date <= month_end,
    )
    if outlet_code:
        sales_stmt = sales_stmt.where(DailySale.outlet_code == outlet_code)
    sales_rows = list(session.scalars(sales_stmt))

    payout_stmt = select(AggregatorPayout).where(
        AggregatorPayout.aggregator == aggregator,
        AggregatorPayout.payout_date >= month_start,
        AggregatorPayout.payout_date <= month_end,
    )
    if outlet_code:
        payout_stmt = payout_stmt.where(AggregatorPayout.outlet_code == outlet_code)
    payout_rows = list(session.scalars(payout_stmt))

    if not sales_rows and not payout_rows:
        raise NoMatchingDataError(
            f"No {aggregator} sales or payout records found for {year}-{month:02d}"
            + (f" at outlet {outlet_code}" if outlet_code else "")
        )

    gross_sales = sum((r.gross_sales for r in sales_rows), Decimal("0"))
    net_sales = sum((r.net_sales for r in sales_rows), Decimal("0"))
    total_billed = sum((r.total_billed for r in sales_rows), Decimal("0"))
    pos_estimated_commission = sum((r.aggregator_commission for r in sales_rows), Decimal("0"))

    net_order_value = sum((r.net_order_value for r in payout_rows), Decimal("0"))
    commission = sum((r.commission for r in payout_rows), Decimal("0"))
    gst_on_commission = sum((r.gst_on_commission for r in payout_rows), Decimal("0"))
    penalties = sum((r.penalties for r in payout_rows), Decimal("0"))
    payout_expected = sum((r.payout_expected for r in payout_rows), Decimal("0"))
    settled_rows = [r for r in payout_rows if r.amount_received is not None]
    unsettled_rows = [r for r in payout_rows if r.amount_received is None]
    amount_received = sum((r.amount_received for r in settled_rows), Decimal("0"))
    # Must compare against payout_expected for the SAME settled rows only -
    # comparing against all rows' payout_expected (including unsettled ones)
    # would silently mix two different row sets. Caught by cross-checking
    # against the sheet's own Difference column during development.
    payout_expected_settled = sum((r.payout_expected for r in settled_rows), Decimal("0"))

    sales_vs_settlement_gap = net_sales - net_order_value
    payout_vs_bank_gap = amount_received - payout_expected_settled if settled_rows else None

    warnings = []
    for sheet in ("Daily sales", "Aggregator payouts"):
        w = duplicate_warning(session, sheet)
        if w:
            warnings.append(w)
    if unsettled_rows:
        warnings.append(
            f"{len(unsettled_rows)} settlement(s) in this period have not been paid out yet "
            f"(no Amount received) and are excluded from amount_received, payout_vs_bank_gap."
        )

    return CalculationResult(
        result={
            "aggregator": aggregator,
            "outlet_code": outlet_code,
            "sales_period": {"from": month_start.isoformat(), "to": month_end.isoformat()},
            "settlement_period": {"from": month_start.isoformat(), "to": month_end.isoformat()},
            "sales_side": {
                "gross_sales": gross_sales,
                "net_sales": net_sales,
                "total_billed": total_billed,
                "pos_estimated_commission": pos_estimated_commission,
                "order_count": sum(r.orders for r in sales_rows),
            },
            "settlement_side": {
                "net_order_value": net_order_value,
                "commission": commission,
                "gst_on_commission": gst_on_commission,
                "penalties": penalties,
                "payout_expected": payout_expected,
                "amount_received": amount_received,
                "settlements_paid_out": len(settled_rows),
                "settlements_pending": len(unsettled_rows),
            },
            "reconciliation": {
                "sales_vs_settlement_gap": sales_vs_settlement_gap,
                "payout_vs_bank_gap": payout_vs_bank_gap,
            },
        },
        assumptions=[
            "Settlement period is filtered by Payout date (when the aggregator actually paid), "
            "not Period from/to (which sales the settlement covers) - DATA_ANALYSIS.md Section 8-1.",
            "sales_vs_settlement_gap compares Daily sales.Net sales to Aggregator payouts.Net order value "
            "(both pre-GST figures) - DATA_ANALYSIS.md Section 8-2. It is expected to be nonzero even with "
            "clean data, since settlement timing and sales timing can fall in different months.",
        ],
        warnings=warnings,
        sources=[
            build_source_reference("daily_sales", f"{aggregator} sales, {year}-{month:02d}", sales_rows),
            build_source_reference("aggregator_payouts", f"{aggregator} settlements paid out in {year}-{month:02d}", payout_rows),
        ],
    )


def get_aggregator_reconciliation_by_outlet(
    session: Session, aggregator: str, year: int, month: int
) -> CalculationResult:
    """The bonus question: per-outlet breakdown of the same reconciliation,
    sorted by the size of the sales-vs-settlement gap, largest first."""
    aggregator = _validate_aggregator(aggregator)
    outlets = list(session.scalars(select(Outlet)))
    if not outlets:
        raise NoMatchingDataError("No outlets found")

    month_start, month_end = month_bounds(year, month)
    breakdown = []
    all_sales_rows: list = []
    all_payout_rows: list = []
    for outlet in outlets:
        try:
            single = get_aggregator_reconciliation(session, aggregator, year, month, outlet_code=outlet.outlet_code)
        except NoMatchingDataError:
            continue
        settlement = single.result["settlement_side"]
        breakdown.append({
            "outlet_code": outlet.outlet_code,
            "outlet_name": outlet.outlet_name,
            "net_sales": single.result["sales_side"]["net_sales"],
            "net_order_value": settlement["net_order_value"],
            "gap": single.result["reconciliation"]["sales_vs_settlement_gap"],
            # Real contributing figures for "explain the gap" - given here
            # explicitly so the gap's explanation is grounded in actual
            # numbers, not left for the LLM responder to guess at (the
            # same mistake caught and fixed twice already in Phase 7).
            "commission": settlement["commission"],
            "gst_on_commission": settlement["gst_on_commission"],
            "penalties": settlement["penalties"],
        })

    if not breakdown:
        raise NoMatchingDataError(f"No {aggregator} data found for {year}-{month:02d} at any outlet")

    breakdown.sort(key=lambda row: abs(row["gap"]), reverse=True)
    biggest = breakdown[0]
    biggest_gap_explanation = (
        f"Of the {abs(biggest['gap'])} gap at {biggest['outlet_name']}, "
        f"commission accounts for {biggest['commission']}, GST on commission for "
        f"{biggest['gst_on_commission']}, and penalties for {biggest['penalties']} "
        f"(the remainder is timing - settlements paid in a different month than the sales they cover)."
    )

    # Re-fetch the combined (all-outlet) row sets once, purely for the
    # source trace on this aggregate result - avoids re-running N queries.
    all_sales_rows = list(session.scalars(
        select(DailySale).where(
            DailySale.channel == aggregator,
            DailySale.sale_date >= month_start,
            DailySale.sale_date <= month_end,
        )
    ))
    all_payout_rows = list(session.scalars(
        select(AggregatorPayout).where(
            AggregatorPayout.aggregator == aggregator,
            AggregatorPayout.payout_date >= month_start,
            AggregatorPayout.payout_date <= month_end,
        )
    ))

    return CalculationResult(
        result={
            "aggregator": aggregator,
            "period": f"{year}-{month:02d}",
            "by_outlet": breakdown,
            "biggest_gap_outlet": biggest["outlet_name"],
            "biggest_gap_amount": biggest["gap"],
            "biggest_gap_explanation": biggest_gap_explanation,
        },
        assumptions=[
            "Per-outlet gap uses the same sales_vs_settlement_gap definition as get_aggregator_reconciliation "
            "(Net sales minus Net order value), sorted by absolute size.",
            "biggest_gap_explanation attributes the gap to commission/GST-on-commission/penalties "
            "(all real, computed figures for that outlet) plus residual settlement-timing effects - "
            "never an invented cause.",
        ],
        warnings=[],
        sources=[
            build_source_reference("daily_sales", f"All {aggregator} sales, {year}-{month:02d}, all outlets", all_sales_rows),
            build_source_reference("aggregator_payouts", f"All {aggregator} settlements paid out in {year}-{month:02d}, all outlets", all_payout_rows),
        ],
    )
