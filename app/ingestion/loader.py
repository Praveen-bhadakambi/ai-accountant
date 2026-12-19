"""
Reads the raw Excel workbook into pandas DataFrames, with the header-row
handling each sheet actually needs (DATA_ANALYSIS.md Section 1). Does NOT
clean, validate, or interpret anything - that's cleaning.py and
ingest_pipeline.py's job. This module's only responsibility is "get the
sheets off disk faithfully."
"""

import hashlib
from pathlib import Path

import pandas as pd

# "Vendor payables" has its real header on the 3rd row (0-indexed row 2) -
# see DATA_ANALYSIS.md Section 1. Every other sheet we load is header=0.
HEADER_OVERRIDES: dict[str, int] = {
    "Vendor payables": 2,
}

# Sheets we actually ingest as tables in this phase. "Readme" and "Summary"
# are excluded - Summary is several stacked mini-tables, not one table
# (DATA_ANALYSIS.md Section 1), and parsing it needs dedicated logic not
# yet built; deferred explicitly, not silently skipped (see ingestion
# summary output in ingest_pipeline.py).
SHEETS_TO_INGEST = [
    "Outlets",
    "Daily sales",
    "Catering invoices",
    "Aggregator payouts",
    "Vendors",
    "Purchase invoices",
    "Vendor payables",
    "Petty cash",
    "Cash-UPI variance",
    "Bank accounts",
    "Bank statement",
]


def compute_file_checksum(path: Path) -> str:
    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def load_workbook(path: Path) -> dict[str, pd.DataFrame]:
    """Returns {sheet_name: raw_dataframe} for every sheet in SHEETS_TO_INGEST.
    Each dataframe's index position (0-based, before the header row) is what
    source_row_number is computed from downstream, so this function does not
    reset or otherwise alter the index."""
    xls = pd.ExcelFile(path)
    missing_sheets = [s for s in SHEETS_TO_INGEST if s not in xls.sheet_names]
    if missing_sheets:
        raise ValueError(
            f"Workbook is missing expected sheet(s): {missing_sheets}. "
            f"Found sheets: {xls.sheet_names}"
        )

    sheets = {}
    for name in SHEETS_TO_INGEST:
        header_row = HEADER_OVERRIDES.get(name, 0)
        sheets[name] = pd.read_excel(xls, sheet_name=name, header=header_row)
    return sheets
