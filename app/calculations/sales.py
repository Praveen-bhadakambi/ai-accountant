"""
Part C: outlet performance.

Primary ranking metric is Daily sales.Net sales (the documented default,
DATA_ANALYSIS.md Section 8-4) - it's directly in the data with no further
assumption needed. Aggregator commission is surfaced alongside each
outlet's figures (not netted out of the ranking metric itself), so "best
by revenue" vs "best after commission" isn't hidden from whoever reads
the result.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calculations._tracing import build_source_reference, duplicate_warning
from app.calculations._dates import month_bounds
from app.calculations.schemas import CalculationResult, NoMatchingDataError
from app.db.models import DailySale, Outlet


def get_outlet_ranking(session: Session, year: int, month: int) -> CalculationResult:
    """Ranks every outlet by Net sales for the given month."""
    month_start, month_end = month_bounds(year, month)

    rows = list(session.scalars(
        select(DailySale).where(
            DailySale.sale_date >= month_start,
            DailySale.sale_date <= month_end,
        )
    ))
    if not rows:
        raise NoMatchingDataError(f"No Daily sales records found for {year}-{month:02d}")

    outlets_by_code = {o.outlet_code: o for o in session.scalars(select(Outlet))}

    by_outlet: dict[str, list[DailySale]] = {}
    for r in rows:
        if r.outlet_code:
            by_outlet.setdefault(r.outlet_code, []).append(r)

    ranking = []
    for code, outlet_rows in by_outlet.items():
        net_sales = sum((r.net_sales for r in outlet_rows), Decimal("0"))
        gross_sales = sum((r.gross_sales for r in outlet_rows), Decimal("0"))
        commission = sum((r.aggregator_commission for r in outlet_rows), Decimal("0"))
        outlet = outlets_by_code.get(code)
        ranking.append({
            "outlet_code": code,
            "outlet_name": outlet.outlet_name if outlet else code,
            "net_sales": net_sales,
            "gross_sales": gross_sales,
            "aggregator_commission": commission,
            "net_sales_after_commission": net_sales - commission,
            "order_count": sum(r.orders for r in outlet_rows),
        })

    ranking.sort(key=lambda r: r["net_sales"], reverse=True)
    for i, r in enumerate(ranking, start=1):
        r["rank"] = i

    unresolved_outlet_rows = [r for r in rows if r.outlet_code is None]
    warnings = []
    w = duplicate_warning(session, "Daily sales")
    if w:
        warnings.append(w)
    if unresolved_outlet_rows:
        warnings.append(
            f"{len(unresolved_outlet_rows)} sales row(s) had no resolvable outlet and are excluded from this ranking."
        )

    return CalculationResult(
        result={
            "period": f"{year}-{month:02d}",
            "ranking": ranking,
            "best_outlet": ranking[0]["outlet_name"],
            "best_outlet_net_sales": ranking[0]["net_sales"],
        },
        assumptions=[
            "Ranked by Daily sales.Net sales (after discounts/loyalty, before GST) - the documented default "
            "(DATA_ANALYSIS.md Section 8-4). aggregator_commission is shown alongside, not subtracted from "
            "the ranking metric itself, so a 'best after commission' view remains visible, not hidden.",
            "Catering invoices revenue is not included in this ranking (kept as a separate, explicit scope "
            "decision rather than silently merged in).",
        ],
        warnings=warnings,
        sources=[build_source_reference("daily_sales", f"All sales, {year}-{month:02d}", rows)],
    )


def compare_outlet_sales_across_months(
    session: Session, year: int, months: list[int], outlet_code: str | None = None
) -> CalculationResult:
    """Month-over-month comparison, per outlet (or all outlets), of Net sales."""
    per_month = {}
    all_rows = []
    for month in months:
        try:
            single = get_outlet_ranking(session, year, month)
        except NoMatchingDataError:
            per_month[f"{year}-{month:02d}"] = None
            continue
        rows_this_month = single.result["ranking"]
        if outlet_code:
            rows_this_month = [r for r in rows_this_month if r["outlet_code"] == outlet_code]
        per_month[f"{year}-{month:02d}"] = rows_this_month

    if not any(v for v in per_month.values()):
        raise NoMatchingDataError(f"No data found for {year}, months {months}")

    return CalculationResult(
        result={"outlet_code": outlet_code, "by_month": per_month},
        assumptions=["Each month uses the same Net sales ranking as get_outlet_ranking."],
        warnings=[],
        sources=[],  # each month's own sources are already in its ranking call, not duplicated here
    )
