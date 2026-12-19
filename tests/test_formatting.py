from decimal import Decimal

from app.calculations.formatting import format_inr, format_sources_line, format_table
from app.calculations.schemas import SourceReference


def test_format_inr_basic():
    assert format_inr(Decimal("4211215.50")) == "₹4,211,215.50"


def test_format_inr_small_value_still_two_decimals():
    assert format_inr(Decimal("5")) == "₹5.00"


def test_format_inr_none_is_na():
    assert format_inr(None) == "N/A"


def test_format_inr_negative_value():
    assert format_inr(Decimal("-51432.00")) == "₹-51,432.00"


def test_format_table_aligns_columns():
    table = format_table(["Outlet", "Sales"], [["Koramangala", "2,401,319.00"], ["JP Nagar", "1,510,289.00"]])
    lines = table.split("\n")
    assert len(lines) == 4  # header, separator, 2 rows
    assert lines[0].startswith("Outlet")


def test_format_table_empty_rows_returns_empty_string():
    assert format_table(["A", "B"], []) == ""


def test_format_sources_line_pluralizes_correctly():
    line = format_sources_line([
        SourceReference("daily_sales", "x", 248, []),
        SourceReference("vendors", "y", 1, []),
    ])
    assert line == "Source: daily_sales (248 rows); vendors (1 row)"


def test_format_sources_line_empty_list():
    assert format_sources_line([]) == ""
