"""
Row-level cleaning functions. Each one returns a clean value (or None) and
never raises on bad input - callers decide whether a failure gets logged
to data_quality_log or blocks the row, per ARCHITECTURE.md Section 4.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from app.ingestion.outlet_aliases import KNOWN_ALTERNATE_NAMES, KNOWN_MISSPELLINGS

# The four date formats actually found in Purchase invoices.Invoice date
# (DATA_ANALYSIS.md Section 3-A). Tried in this order.
_DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d %b %Y",
]


def parse_date_flexible(value) -> tuple[date | None, str]:
    """Returns (parsed_date_or_None, raw_string_as_originally_seen).

    Handles three shapes we actually encounter in this workbook:
    1. A pandas Timestamp / datetime (pandas already parsed it cleanly).
    2. A plain date (already a date object).
    3. A string in one of the four formats Phase 1 found, tried in order.
    Anything else returns (None, raw_string) - the caller is responsible
    for logging this to data_quality_log rather than silently dropping
    the row.
    """
    if value is None or value is pd.NaT or (isinstance(value, float) and pd.isna(value)):
        return None, ""

    if isinstance(value, pd.Timestamp):
        return value.date(), value.isoformat()

    if isinstance(value, datetime):
        return value.date(), value.isoformat()

    if isinstance(value, date):
        return value, value.isoformat()

    raw = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date(), raw
        except ValueError:
            continue

    return None, raw


def to_decimal(value, default: Decimal | None = Decimal("0")) -> Decimal | None:
    """Safely converts a pandas/Excel numeric cell to Decimal.

    Goes via str(), not float(value) directly, because converting a float
    straight to Decimal preserves binary floating-point noise (e.g.
    Decimal(19.1) -> 19.100000000000001...); str(19.1) -> Decimal('19.1')
    does not have this problem.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def to_bool(value) -> bool | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip().lower()
    if text in {"yes", "y", "true", "1"}:
        return True
    if text in {"no", "n", "false", "0"}:
        return False
    return None


def clean_text(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None


def build_outlet_alias_map(outlets_df: pd.DataFrame) -> dict[str, str]:
    """Builds raw_value -> outlet_code for every way an outlet can
    legitimately appear across the workbook:
    - the outlet code itself (e.g. 'BLR01') - used as-is in Petty cash
    - the outlet name (e.g. 'Koramangala') - used in most sheets
    - the known misspellings found in Cash-UPI variance (outlet_aliases.py)
    """
    alias_map: dict[str, str] = {}
    for _, row in outlets_df.iterrows():
        code = str(row["Outlet code"]).strip()
        name = str(row["Outlet"]).strip()
        alias_map[code] = code
        alias_map[name] = code

    for misspelling, correct_name in KNOWN_MISSPELLINGS.items():
        if correct_name in alias_map:
            alias_map[misspelling] = alias_map[correct_name]

    for alt_name, correct_name in KNOWN_ALTERNATE_NAMES.items():
        if correct_name in alias_map:
            alias_map[alt_name] = alias_map[correct_name]

    return alias_map


def normalize_outlet(raw_value, alias_map: dict[str, str]) -> tuple[str | None, str]:
    """Returns (outlet_code_or_None, raw_string). None means the raw value
    didn't match anything in the alias map - caller logs this rather than
    guessing which outlet it might be."""
    raw = clean_text(raw_value)
    if raw is None:
        return None, ""
    return alias_map.get(raw), raw
