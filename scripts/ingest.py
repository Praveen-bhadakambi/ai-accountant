"""
CLI entry point for Phase 3 ingestion.

Usage:
    python scripts\\ingest.py
    python scripts\\ingest.py --workbook data\\some_other_copy.xlsx
"""

import argparse
import sys
from pathlib import Path

# Allow running as `python scripts\ingest.py` from the project root without
# installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import DEFAULT_WORKBOOK_PATH  # noqa: E402
from app.ingestion.ingest_pipeline import run_ingestion  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest the restaurant finance workbook into SQLite.")
    parser.add_argument("--workbook", default=str(DEFAULT_WORKBOOK_PATH), help="Path to the .xlsx file")
    args = parser.parse_args()

    workbook_path = Path(args.workbook)
    if not workbook_path.exists():
        print(f"ERROR: workbook not found at {workbook_path}", file=sys.stderr)
        return 1

    summary = run_ingestion(workbook_path=workbook_path)
    summary.print_report()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
