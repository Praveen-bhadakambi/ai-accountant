"""
One Pydantic model per calculation capability the LLM is allowed to invoke.
These are the ONLY shapes of data that can come out of intent parsing -
there is no path from a user's message to a raw SQL string or a raw
number. The LLM's job (Phase 5) is to pick one of these tool names and
fill in its fields; Pydantic validates every field before anything in
app/calculations is ever called.

Design note: the assignment's own example used a separate intent per
aggregator (e.g. "zomato_reconciliation") and a free-form "metric" string
for outlet performance. This implementation instead uses one generic
AGGREGATOR_RECONCILIATION tool with an `aggregator` enum field, and a
fixed `metric` literal - because the underlying calculation function
(Phase 4) is already generic across Swiggy/Zomato and only supports one
metric (Net sales). Duplicating schemas per aggregator, or accepting a
metric the engine can't compute, would either duplicate code for no
benefit or let an invalid value slip through only to fail later -
flagged here explicitly rather than silently diverging from the prompt's
literal example.
"""

import calendar
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

INTENT_AGGREGATOR_RECONCILIATION = "aggregator_reconciliation"
INTENT_OUTLET_PERFORMANCE = "outlet_performance"
INTENT_VENDOR_OUTSTANDING = "vendor_outstanding"
INTENT_CASH_POSITION = "cash_position"
INTENT_DATA_QUALITY_SUMMARY = "data_quality_summary"
INTENT_ASK_CLARIFICATION = "ask_clarification"


class AggregatorReconciliationParams(BaseModel):
    aggregator: Literal["Swiggy", "Zomato"] = Field(
        description="Which aggregator the question is about."
    )
    year: int = Field(ge=2020, le=2035, description="Four-digit year, e.g. 2026.")
    month: int = Field(ge=1, le=12, description="Month number, 1-12.")
    outlet: Optional[str] = Field(
        default=None,
        description="Outlet name if the question is about one specific outlet, else null for all outlets combined.",
    )
    by_outlet: bool = Field(
        default=False,
        description="True if the question asks to compare/break down by outlet (e.g. 'for each outlet', 'which outlet has the biggest gap').",
    )


class OutletPerformanceParams(BaseModel):
    start_date: date = Field(description="First day of the period, YYYY-MM-DD.")
    end_date: date = Field(description="Last day of the period, YYYY-MM-DD.")
    metric: Literal["total_sales"] = Field(
        default="total_sales",
        description="The only supported ranking metric currently. Always set to 'total_sales'.",
    )
    outlet: Optional[str] = Field(
        default=None,
        description="Set only if the question is about one specific outlet's trend, else null.",
    )

    @model_validator(mode="after")
    def _must_span_exactly_one_calendar_month(self) -> "OutletPerformanceParams":
        if self.start_date.year != self.end_date.year or self.start_date.month != self.end_date.month:
            raise ValueError(
                "start_date and end_date must fall within the same calendar month - "
                "this engine ranks outlets one month at a time."
            )
        if self.start_date.day != 1:
            raise ValueError("start_date must be the 1st of the month.")
        last_day = calendar.monthrange(self.start_date.year, self.start_date.month)[1]
        if self.end_date.day != last_day:
            raise ValueError(f"end_date must be the last day of the month ({last_day}).")
        return self


class VendorOutstandingParams(BaseModel):
    vendor: Optional[str] = Field(
        default=None, description="Vendor name if asking about one vendor, else null for all vendors."
    )
    as_of: Optional[date] = Field(default=None, description="Reference date for overdue calculations, YYYY-MM-DD.")
    overdue_only: bool = Field(
        default=False, description="True if the question specifically asks about overdue/unpaid vendors."
    )


class CashPositionParams(BaseModel):
    as_of: Optional[date] = Field(default=None, description="Reference date, YYYY-MM-DD.")
    overdue_only: bool = Field(
        default=False,
        description="True if the question asks about paying only overdue vendors (e.g. 'pay them all this week'); "
        "False if it asks about all outstanding vendor liabilities.",
    )


class DataQualitySummaryParams(BaseModel):
    """No fields - this question ('are there data quality issues?', 'what
    messy data did you find?') always reports on the whole last ingestion
    run; there's nothing for the user to parameterize."""
    pass


class AskClarificationParams(BaseModel):
    question: str = Field(description="A short, specific clarifying question to ask the user.")


# Registry: tool name -> Pydantic model. Used to both build the tool
# schemas sent to the LLM and to validate/parse its response.
INTENT_REGISTRY: dict[str, type[BaseModel]] = {
    INTENT_AGGREGATOR_RECONCILIATION: AggregatorReconciliationParams,
    INTENT_OUTLET_PERFORMANCE: OutletPerformanceParams,
    INTENT_VENDOR_OUTSTANDING: VendorOutstandingParams,
    INTENT_CASH_POSITION: CashPositionParams,
    INTENT_DATA_QUALITY_SUMMARY: DataQualitySummaryParams,
    INTENT_ASK_CLARIFICATION: AskClarificationParams,
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    INTENT_AGGREGATOR_RECONCILIATION: (
        "Use for any question about what Swiggy or Zomato paid/settled, whether it matches recorded sales, "
        "or comparing payout vs sales across outlets."
    ),
    INTENT_OUTLET_PERFORMANCE: "Use for any question about which outlet sold the most, ranking outlets, or outlet sales trends.",
    INTENT_VENDOR_OUTSTANDING: "Use for any question about what is owed to vendors, which are unpaid, partially paid, or overdue.",
    INTENT_CASH_POSITION: "Use for any question about current cash/bank balance, or the effect of paying vendors.",
    INTENT_DATA_QUALITY_SUMMARY: (
        "Use for any question about data quality, messy data, duplicate records, or issues found while "
        "loading the data (e.g. 'are there any data problems', 'what messy data did you catch')."
    ),
    INTENT_ASK_CLARIFICATION: (
        "Use ONLY when the question cannot be confidently mapped to one of the other tools - "
        "it is missing information you cannot reasonably default (e.g. no month/year given at all), "
        "or it asks for something none of the other tools can compute. Do not guess."
    ),
}


def build_tool_definitions() -> list[dict]:
    """Builds the OpenAI/Groq-compatible `tools` list from the registry."""
    tools = []
    for name, model in INTENT_REGISTRY.items():
        schema = model.model_json_schema()
        schema.pop("title", None)
        tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": TOOL_DESCRIPTIONS[name],
                "parameters": schema,
            },
        })
    return tools
