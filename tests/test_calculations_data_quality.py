import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.data_quality import get_data_quality_summary
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("calc_dq_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_clean_workbook_reports_zero_issues(ingested_session):
    """Verified against the actual workbook: Phase 3 ingestion found zero
    duplicate records, zero unresolved outlet/vendor references, and zero
    unparseable dates after the alias fixes - this should reflect that."""
    r = get_data_quality_summary(ingested_session)
    assert r.result["total_issues_found"] == 0
    assert r.result["issues_by_type"] == {}


def test_reports_which_workbook_and_when(ingested_session):
    r = get_data_quality_summary(ingested_session)
    assert r.result["source_workbook"] == "Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx"
    assert r.result["last_ingestion"] is not None


def test_never_claims_more_than_the_pipeline_actually_checks(ingested_session):
    """Requirement: don't let a clean result imply a guarantee the
    pipeline doesn't actually make."""
    r = get_data_quality_summary(ingested_session)
    assert any("not a guarantee" in a for a in r.assumptions)
