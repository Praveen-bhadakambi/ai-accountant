"""
Phase 1 — Data exploration.

Reads the restaurant-chain workbook sheet by sheet and prints a schema
report: shape, column names, dtypes, null counts, duplicate checks, and
sample rows. Nothing here computes a financial answer yet — this script
exists only so we never assume a column name in later phases (every
column name used by the app must come from running this first, against
the current copy of the workbook).

Usage:
    python scripts/explore_data.py
    python scripts/explore_data.py --sheet "Daily sales"
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx"

# Sheets whose first rows are NOT a clean header row 0 — found by inspecting
# the actual file. "Vendor payables" has an "As of" date on row 1 and a
# blank row 2 before the real header. "Summary" is a hand-built report with
# several stacked mini-tables, not one table, so it is excluded from the
# per-sheet dataframe scan and handled separately as a cross-check source
# in a later phase.
HEADER_OVERRIDES = {
    "Vendor payables": 2,  # header is on the 3rd row (0-indexed row 2)
}
NON_TABULAR_SHEETS = {"Readme", "Summary"}


def load_sheet(xls: pd.ExcelFile, sheet_name: str) -> pd.DataFrame:
    header_row = HEADER_OVERRIDES.get(sheet_name, 0)
    return pd.read_excel(xls, sheet_name=sheet_name, header=header_row)


def report_sheet(xls: pd.ExcelFile, sheet_name: str) -> None:
    print("=" * 80)
    print(f"SHEET: {sheet_name}")
    print("=" * 80)

    if sheet_name in NON_TABULAR_SHEETS:
        raw = pd.read_excel(xls, sheet_name=sheet_name, header=None)
        print(f"Non-tabular sheet (narrative / stacked report). Raw shape: {raw.shape}")
        print("First 10 rows, unprocessed:")
        print(raw.head(10).to_string())
        print()
        return

    df = load_sheet(xls, sheet_name)
    print(f"Shape: {df.shape[0]} rows x {df.shape[1]} columns")
    print(f"Columns: {list(df.columns)}")
    print()
    print("Dtypes:")
    print(df.dtypes)
    print()
    print("Null counts (columns with at least 1 null):")
    nulls = df.isnull().sum()
    nulls = nulls[nulls > 0]
    print(nulls if not nulls.empty else "  (none)")
    print()

    # Duplicate check on an identifier-like column if one is present
    for candidate in df.columns:
        if "ID" in str(candidate) or candidate.lower() in {
            "outlet code", "vendor id", "invoice no", "settlement id",
            "vendor invoice no",
        }:
            dupes = df[candidate].duplicated().sum()
            print(f"Duplicate check on '{candidate}': {dupes} duplicate value(s)")
            break

    print()
    print("Sample rows:")
    print(df.head(3).to_string())
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Explore the restaurant finance workbook.")
    parser.add_argument("--sheet", help="Only report this one sheet")
    args = parser.parse_args()

    if not DATA_PATH.exists():
        print(f"ERROR: expected the workbook at {DATA_PATH}", file=sys.stderr)
        print(
            "Download your copy of the sheet (File > Make a copy, then Download as .xlsx) "
            "and place it at that path.",
            file=sys.stderr,
        )
        return 1

    xls = pd.ExcelFile(DATA_PATH)
    print(f"Workbook: {DATA_PATH.name}")
    print(f"Sheets found: {xls.sheet_names}")
    print()

    sheets = [args.sheet] if args.sheet else xls.sheet_names
    for sheet_name in sheets:
        if sheet_name not in xls.sheet_names:
            print(f"ERROR: no sheet named '{sheet_name}'", file=sys.stderr)
            return 1
        report_sheet(xls, sheet_name)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
