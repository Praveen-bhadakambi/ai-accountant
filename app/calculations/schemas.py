"""
Every calculation function in this package returns a CalculationResult -
never a bare number. This is the mechanism behind two things the
assignment asks for directly: "say where each number came from" (via
`sources`) and never silently hiding a judgment call (via `assumptions`)
or a data problem (via `warnings`).

The LLM layer (Phase 6) is only ever given the serialized form of this
object - it cannot see raw database rows and cannot alter `result`.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


class CalculationError(Exception):
    """Base class for every error this package raises deliberately -
    an invalid parameter, a filter that matched no rows, an internal
    consistency check that failed. Always caught and surfaced with a
    clear message, never allowed to look like a silently wrong answer."""


class InvalidParameterError(CalculationError):
    """The caller (ultimately, the LLM's chosen function + arguments)
    passed something this function can't honor - e.g. an aggregator
    name that isn't 'Swiggy' or 'Zomato', a month outside Sep-Nov 2026."""


class NoMatchingDataError(CalculationError):
    """The filters were valid, but zero rows matched. Distinct from a
    true zero-value answer (e.g. "outstanding = ₹0") - this means there
    is nothing to compute from at all, which the caller should surface
    as "no data for that," not as a zero."""


@dataclass
class SourceReference:
    table: str
    description: str
    row_count: int
    sample_source_rows: list[int] = field(default_factory=list)  # capped, see calculations/_tracing.py

    def to_dict(self) -> dict:
        return {
            "table": self.table,
            "description": self.description,
            "row_count": self.row_count,
            "sample_source_rows": self.sample_source_rows,
        }


@dataclass
class CalculationResult:
    result: dict[str, Any]
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sources: list[SourceReference] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "result": _decimals_to_str(self.result),
            "assumptions": self.assumptions,
            "warnings": self.warnings,
            "sources": [s.to_dict() for s in self.sources],
        }


def _decimals_to_str(value: Any) -> Any:
    """Recursively converts Decimal -> str for JSON-safe serialization
    (e.g. before handing a result to the LLM phrasing step in Phase 6).
    Never converts to float, to avoid reintroducing the precision loss
    Decimal was adopted to prevent."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _decimals_to_str(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decimals_to_str(v) for v in value]
    return value
