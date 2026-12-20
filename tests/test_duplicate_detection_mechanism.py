"""
Every existing ingestion test proves the REAL workbook has zero duplicate
records - it never proves the detection mechanism would catch one if it
existed. That's a real gap: a silently-broken detector would also report
zero duplicates. This injects a synthetic duplicate directly and confirms
_detect_duplicates actually flags it.
"""

import pandas as pd

from app.ingestion.ingest_pipeline import _detect_duplicates


def test_detects_an_injected_duplicate_row():
    df = pd.DataFrame([
        {"Date": "2026-09-01", "Outlet code": "BLR01", "Channel": "Dine-in"},
        {"Date": "2026-09-01", "Outlet code": "BLR01", "Channel": "Dine-in"},  # exact duplicate of row 0
        {"Date": "2026-09-01", "Outlet code": "BLR02", "Channel": "Dine-in"},
    ])
    flagged = _detect_duplicates(df, ["Date", "Outlet code", "Channel"])
    assert flagged == {0, 1}  # both members of the duplicate pair, not just the 2nd occurrence


def test_no_false_positive_on_genuinely_distinct_rows():
    df = pd.DataFrame([
        {"Date": "2026-09-01", "Outlet code": "BLR01", "Channel": "Dine-in"},
        {"Date": "2026-09-01", "Outlet code": "BLR01", "Channel": "Takeaway"},  # different channel
        {"Date": "2026-09-02", "Outlet code": "BLR01", "Channel": "Dine-in"},  # different date
    ])
    flagged = _detect_duplicates(df, ["Date", "Outlet code", "Channel"])
    assert flagged == set()


def test_detects_three_way_duplicate_group():
    df = pd.DataFrame([
        {"Invoice no": "INV001"},
        {"Invoice no": "INV002"},
        {"Invoice no": "INV001"},
        {"Invoice no": "INV001"},
    ])
    flagged = _detect_duplicates(df, ["Invoice no"])
    assert flagged == {0, 2, 3}
