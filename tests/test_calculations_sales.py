from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.calculations.sales import compare_outlet_sales_across_months, get_outlet_ranking
from app.calculations.schemas import NoMatchingDataError
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def ingested_session(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("calc_sales_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    yield session
    session.close()


def test_november_ranking_matches_the_workbooks_own_summary_sheet(ingested_session):
    """Verified directly against the raw 'Summary' sheet's own
    pre-computed Nov-2026 column for every outlet."""
    r = get_outlet_ranking(ingested_session, 2026, 11)
    expected = {
        "Koramangala": Decimal("2401319.00"),
        "Indiranagar": Decimal("2348949.00"),
        "HSR Layout": Decimal("1691331.00"),
        "Whitefield": Decimal("2112122.00"),
        "Jayanagar": Decimal("2054534.00"),
        "JP Nagar": Decimal("1510289.00"),
        "Malleshwaram": Decimal("1595733.00"),
        "Electronic City": Decimal("874074.00"),
    }
    actual = {row["outlet_name"]: row["net_sales"] for row in r.result["ranking"]}
    assert actual == expected


def test_best_outlet_is_koramangala_for_november(ingested_session):
    r = get_outlet_ranking(ingested_session, 2026, 11)
    assert r.result["best_outlet"] == "Koramangala"


def test_ranking_covers_all_8_physical_outlets(ingested_session):
    r = get_outlet_ranking(ingested_session, 2026, 11)
    assert len(r.result["ranking"]) == 8


def test_ranks_are_sequential_and_sorted_descending(ingested_session):
    r = get_outlet_ranking(ingested_session, 2026, 11)
    ranking = r.result["ranking"]
    assert [row["rank"] for row in ranking] == list(range(1, len(ranking) + 1))
    for i in range(len(ranking) - 1):
        assert ranking[i]["net_sales"] >= ranking[i + 1]["net_sales"]


def test_out_of_range_month_raises(ingested_session):
    with pytest.raises(NoMatchingDataError):
        get_outlet_ranking(ingested_session, 2027, 1)


def test_monthly_comparison_covers_all_requested_months(ingested_session):
    r = compare_outlet_sales_across_months(ingested_session, 2026, [9, 10, 11], outlet_code="BLR01")
    assert set(r.result["by_month"].keys()) == {"2026-09", "2026-10", "2026-11"}
    for month_data in r.result["by_month"].values():
        assert len(month_data) == 1  # filtered to one outlet
