"""
The only place a validated intent becomes an actual database call. Every
branch below calls a pre-written, pytest-tested function from
app.calculations - nothing here executes SQL directly or computes a
financial value itself (requirement 7/8).

Outlet and vendor names arrive from the LLM as free text (e.g.
"Koramangala", "the dairy vendor") and must be resolved to the real
outlet_code / vendor_id the calculation functions expect. That resolution
happens here, not in the calculation layer, and an ambiguous or
unmatched name raises ClarificationNeeded rather than guessing.
"""

from sqlalchemy.orm import Session

from app.calculations.aggregator import get_aggregator_reconciliation, get_aggregator_reconciliation_by_outlet
from app.calculations.cash import get_cash_position
from app.calculations.data_quality import get_data_quality_summary
from app.calculations.resolvers import resolve_outlet, resolve_vendor
from app.calculations.sales import get_outlet_ranking
from app.calculations.schemas import CalculationResult
from app.calculations.vendors import get_vendor_outstanding
from app.llm.exceptions import ClarificationNeeded
from app.llm.intent_parser import ParsedIntent
from app.llm.schemas import (
    INTENT_AGGREGATOR_RECONCILIATION,
    INTENT_CASH_POSITION,
    INTENT_DATA_QUALITY_SUMMARY,
    INTENT_OUTLET_PERFORMANCE,
    INTENT_VENDOR_OUTSTANDING,
)


def _resolve_outlet(session: Session, name: str | None) -> str | None:
    # Same lookup as app.calculations.resolvers.resolve_outlet, but raises
    # ClarificationNeeded (ask the user) instead of InvalidParameterError
    # (reject the request) - the right behavior for an LLM-driven question.
    return resolve_outlet(session, name, raise_type=ClarificationNeeded)


def _resolve_vendor(session: Session, name: str | None) -> str | None:
    return resolve_vendor(session, name, raise_type=ClarificationNeeded)


def execute_intent(session: Session, intent: ParsedIntent) -> CalculationResult:
    if intent.name == INTENT_AGGREGATOR_RECONCILIATION:
        p = intent.params
        outlet_code = _resolve_outlet(session, p.outlet)
        if p.by_outlet:
            return get_aggregator_reconciliation_by_outlet(session, p.aggregator, p.year, p.month)
        return get_aggregator_reconciliation(session, p.aggregator, p.year, p.month, outlet_code=outlet_code)

    if intent.name == INTENT_OUTLET_PERFORMANCE:
        p = intent.params
        # This engine ranks one calendar month at a time (Phase 4); the
        # Pydantic validator already enforced start/end span exactly one
        # month, so start_date's own month/year is authoritative here.
        return get_outlet_ranking(session, p.start_date.year, p.start_date.month)

    if intent.name == INTENT_VENDOR_OUTSTANDING:
        p = intent.params
        vendor_id = _resolve_vendor(session, p.vendor)
        return get_vendor_outstanding(session, vendor_id=vendor_id, as_of=p.as_of, overdue_only=p.overdue_only)

    if intent.name == INTENT_CASH_POSITION:
        p = intent.params
        return get_cash_position(session, as_of=p.as_of, overdue_only=p.overdue_only)

    if intent.name == INTENT_DATA_QUALITY_SUMMARY:
        return get_data_quality_summary(session)

    # Unreachable if intent_parser only ever returns names from INTENT_REGISTRY,
    # but never silently ignore an unknown intent either.
    raise ClarificationNeeded(f"I don't know how to handle '{intent.name}' yet.")
