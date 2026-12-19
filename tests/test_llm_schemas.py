from datetime import date

import pytest
from pydantic import ValidationError

from app.llm.schemas import (
    AggregatorReconciliationParams,
    OutletPerformanceParams,
    VendorOutstandingParams,
    build_tool_definitions,
)


def test_valid_aggregator_params():
    p = AggregatorReconciliationParams(aggregator="Zomato", year=2026, month=10, outlet=None)
    assert p.aggregator == "Zomato"
    assert p.by_outlet is False  # default


def test_invalid_aggregator_name_rejected():
    with pytest.raises(ValidationError):
        AggregatorReconciliationParams(aggregator="UberEats", year=2026, month=10)


def test_invalid_month_rejected():
    with pytest.raises(ValidationError):
        AggregatorReconciliationParams(aggregator="Zomato", year=2026, month=13)


def test_outlet_performance_requires_full_calendar_month():
    with pytest.raises(ValidationError):
        OutletPerformanceParams(start_date=date(2026, 10, 1), end_date=date(2026, 10, 15))


def test_outlet_performance_valid_month():
    p = OutletPerformanceParams(start_date=date(2026, 10, 1), end_date=date(2026, 10, 31))
    assert p.metric == "total_sales"


def test_outlet_performance_rejects_cross_month_span():
    with pytest.raises(ValidationError):
        OutletPerformanceParams(start_date=date(2026, 10, 1), end_date=date(2026, 11, 30))


def test_vendor_outstanding_defaults():
    p = VendorOutstandingParams()
    assert p.vendor is None
    assert p.overdue_only is False


def test_build_tool_definitions_covers_every_registered_intent():
    tools = build_tool_definitions()
    names = {t["function"]["name"] for t in tools}
    assert names == {
        "aggregator_reconciliation", "outlet_performance", "vendor_outstanding",
        "cash_position", "data_quality_summary", "ask_clarification",
    }
    for tool in tools:
        assert "parameters" in tool["function"]
        assert tool["function"]["parameters"]["type"] == "object"
