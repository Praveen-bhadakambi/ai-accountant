"""
Shared helpers used by every calculation module - building a SourceReference
from the rows actually used, and checking whether any of them were flagged
as duplicates during ingestion (DATA_ANALYSIS.md / ARCHITECTURE.md
requirement: detect duplicates, never silently double-count).
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calculations.schemas import SourceReference
from app.db.models import DataQualityLog

SAMPLE_CAP = 20  # how many individual source_row_number values to list by name


def build_source_reference(table: str, description: str, rows: list) -> SourceReference:
    """`rows` is a list of ORM objects that each have a source_row_number
    attribute (every base fact table does - ARCHITECTURE.md Section 3)."""
    row_numbers = sorted(r.source_row_number for r in rows if getattr(r, "source_row_number", None) is not None)
    return SourceReference(
        table=table,
        description=description,
        row_count=len(rows),
        sample_source_rows=row_numbers[:SAMPLE_CAP],
    )


def duplicate_warning(session: Session, sheet_name: str) -> str | None:
    """Returns a warning string if ingestion flagged any duplicate records
    on this sheet, so a calculation drawing on it can surface that rather
    than silently presenting a total as if the data were clean."""
    total = session.scalar(
        select(func.count()).select_from(DataQualityLog).where(
            DataQualityLog.source_sheet == sheet_name,
            DataQualityLog.issue_type == "duplicate_record",
        )
    )
    if not total:
        return None
    return (
        f"{sheet_name} had duplicate-flagged records during ingestion; they were "
        f"included in this total rather than silently dropped. Verify manually if precision matters."
    )
