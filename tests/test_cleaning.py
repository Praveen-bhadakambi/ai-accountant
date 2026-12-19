"""
Unit tests for app/ingestion/cleaning.py. These specifically target the
real messy-data cases found in DATA_ANALYSIS.md, not generic/invented
scenarios.
"""

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from app.ingestion.cleaning import (
    build_outlet_alias_map,
    normalize_outlet,
    parse_date_flexible,
    to_bool,
    to_decimal,
)


class TestParseDateFlexible:
    def test_handles_pandas_timestamp(self):
        result, raw = parse_date_flexible(pd.Timestamp("2026-09-01"))
        assert result == date(2026, 9, 1)

    def test_handles_iso_with_time_string(self):
        # The exact format found in Purchase invoices (DATA_ANALYSIS.md 3-A)
        result, raw = parse_date_flexible("2026-09-01 00:00:00")
        assert result == date(2026, 9, 1)

    def test_handles_dd_mm_yyyy_string(self):
        result, raw = parse_date_flexible("01-09-2026")
        assert result == date(2026, 9, 1)

    def test_handles_dd_slash_mm_slash_yy_string(self):
        result, raw = parse_date_flexible("02/09/26")
        assert result == date(2026, 9, 2)

    def test_handles_dd_month_yyyy_string(self):
        result, raw = parse_date_flexible("04 Sep 2026")
        assert result == date(2026, 9, 4)

    def test_returns_none_and_raw_for_nan(self):
        result, raw = parse_date_flexible(float("nan"))
        assert result is None
        assert raw == ""

    def test_returns_none_and_raw_for_nat(self):
        result, raw = parse_date_flexible(pd.NaT)
        assert result is None
        assert raw == ""

    def test_returns_none_and_preserves_raw_for_unparseable(self):
        result, raw = parse_date_flexible("not a date")
        assert result is None
        assert raw == "not a date"  # preserved, not discarded - for data_quality_log


class TestToDecimal:
    def test_converts_int(self):
        assert to_decimal(100) == Decimal("100")

    def test_converts_float_without_binary_noise(self):
        # Decimal(19.1) directly would be Decimal('19.100000000000001421...'),
        # which is exactly the bug to_decimal's str()-based conversion avoids.
        assert to_decimal(19.1) == Decimal("19.1")

    def test_nan_returns_default_zero(self):
        assert to_decimal(float("nan")) == Decimal("0")

    def test_none_with_explicit_none_default(self):
        assert to_decimal(None, default=None) is None


class TestToBool:
    def test_yes_variants(self):
        assert to_bool("Yes") is True
        assert to_bool("yes") is True

    def test_no_variants(self):
        assert to_bool("No") is False

    def test_nan_is_none(self):
        assert to_bool(float("nan")) is None


class TestOutletNormalization:
    @pytest.fixture
    def outlets_df(self):
        return pd.DataFrame([
            {"Outlet code": "BLR01", "Outlet": "Koramangala"},
            {"Outlet code": "BLR02", "Outlet": "Malleshwaram"},
            {"Outlet code": "CK", "Outlet": "Central Kitchen"},
        ])

    def test_resolves_outlet_name(self, outlets_df):
        alias_map = build_outlet_alias_map(outlets_df)
        code, raw = normalize_outlet("Koramangala", alias_map)
        assert code == "BLR01"

    def test_resolves_outlet_code_used_in_place_of_name(self, outlets_df):
        # This is the exact Petty cash inconsistency from DATA_ANALYSIS.md 3-B
        alias_map = build_outlet_alias_map(outlets_df)
        code, raw = normalize_outlet("BLR01", alias_map)
        assert code == "BLR01"

    def test_resolves_known_misspelling(self, outlets_df):
        # "Malleswaram" is the actual misspelling found in Cash-UPI variance
        alias_map = build_outlet_alias_map(outlets_df)
        code, raw = normalize_outlet("Malleswaram", alias_map)
        assert code == "BLR02"

    def test_resolves_central_kitchen_alternate_names(self, outlets_df):
        alias_map = build_outlet_alias_map(outlets_df)
        code1, _ = normalize_outlet("Central Kitchen - Bommasandra", alias_map)
        code2, _ = normalize_outlet("Staff Canteen (CK)", alias_map)
        assert code1 == "CK"
        assert code2 == "CK"

    def test_unknown_value_returns_none_not_a_guess(self, outlets_df):
        alias_map = build_outlet_alias_map(outlets_df)
        code, raw = normalize_outlet("Some Unknown Place", alias_map)
        assert code is None
        assert raw == "Some Unknown Place"  # preserved for data_quality_log
