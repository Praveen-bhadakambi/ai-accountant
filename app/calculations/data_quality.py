"""
Makes the data_quality_log table (built during ingestion - Phase 3)
directly answerable as its own question, e.g. "are there any data quality
issues?" or "what messy data did you find?" Everything here is read from
that log plus straightforward duplicate/reference checks already run at
ingestion time - nothing new is computed, this just surfaces what was
already found and recorded.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calculations._tracing import build_source_reference
from app.calculations.schemas import CalculationResult
from app.db.models import DataQualityLog, ImportBatch


def get_data_quality_summary(session: Session) -> CalculationResult:
    rows = list(session.scalars(select(DataQualityLog)))
    latest_batch = session.scalar(select(ImportBatch).order_by(ImportBatch.imported_at.desc()))

    by_issue_type: dict[str, int] = {}
    by_sheet: dict[str, int] = {}
    for row in rows:
        by_issue_type[row.issue_type] = by_issue_type.get(row.issue_type, 0) + 1
        by_sheet[row.source_sheet] = by_sheet.get(row.source_sheet, 0) + 1

    examples = [
        {
            "sheet": r.source_sheet,
            "row": r.source_row_number,
            "issue_type": r.issue_type,
            "raw_value": r.raw_value,
            "resolution": r.resolution,
        }
        for r in rows[:10]
    ]

    return CalculationResult(
        result={
            "total_issues_found": len(rows),
            "issues_by_type": by_issue_type,
            "issues_by_sheet": by_sheet,
            "examples": examples,
            "last_ingestion": latest_batch.imported_at.isoformat() if latest_batch else None,
            "source_workbook": latest_batch.source_filename if latest_batch else None,
        },
        assumptions=[
            "Reflects only what the ingestion pipeline actually flagged (duplicate records, "
            "unresolved outlet/vendor references, unparseable dates) as of the last time "
            "scripts/ingest.py was run - not a live re-scan of the workbook.",
            "Zero issues found means the pipeline's known checks found nothing to flag in this "
            "workbook, not a guarantee no other kind of data problem exists beyond what it checks for.",
        ],
        warnings=[],
        sources=[build_source_reference("data_quality_log", "All flagged issues from the last ingestion run", rows)],
    )
