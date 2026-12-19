"""
Tests every endpoint using FastAPI's TestClient, with the DB dependency
overridden to point at an isolated, ingested test database (never the
real ai_accountant.db) and the LLM dependency overridden to a fake client
(no network access needed, matches tests/fakes.py used throughout
Phase 5).
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.dependencies import get_db, get_llm_client
from app.config import DEFAULT_WORKBOOK_PATH
from app.ingestion.ingest_pipeline import run_ingestion
from app.llm.client import ToolCall
from app.main import app
from tests.fakes import FakeLLMClient

pytestmark = pytest.mark.skipif(
    not DEFAULT_WORKBOOK_PATH.exists(), reason="Requires the real workbook in data/."
)


@pytest.fixture(scope="module")
def test_engine(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("api_test_db")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    run_ingestion(workbook_path=DEFAULT_WORKBOOK_PATH, session=session)
    session.close()
    return engine


@pytest.fixture
def client(test_engine):
    TestSession = sessionmaker(bind=test_engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_health_reports_ok_and_db_connected(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database_connected": True}


def test_reconciliation_returns_real_verified_numbers(client):
    response = client.get("/reconciliation", params={"aggregator": "Zomato", "year": 2026, "month": 10})
    assert response.status_code == 200
    body = response.json()
    assert body["result"]["sales_side"]["net_sales"] == "2883611.00"


def test_reconciliation_invalid_aggregator_returns_422(client):
    response = client.get("/reconciliation", params={"aggregator": "UberEats", "year": 2026, "month": 10})
    assert response.status_code == 422  # FastAPI's own Literal validation, before our code even runs


def test_reconciliation_no_data_returns_404(client):
    response = client.get("/reconciliation", params={"aggregator": "Zomato", "year": 2027, "month": 1})
    assert response.status_code == 404


def test_reconciliation_resolves_outlet_name(client):
    response = client.get(
        "/reconciliation", params={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": "Koramangala"}
    )
    assert response.status_code == 200
    assert response.json()["result"]["outlet_code"] == "BLR01"

    response = client.get(
        "/reconciliation", params={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": "Nonexistent"}
    )
    assert response.status_code == 400


def test_vendors_outstanding_total_matches_verified_value(client):
    response = client.get("/vendors/outstanding")
    assert response.status_code == 200
    assert response.json()["result"]["total_outstanding"] == "4211215.50"


def test_vendors_outstanding_resolves_vendor_name(client):
    response = client.get("/vendors/outstanding", params={"vendor": "Raghavendra Rice Traders"})
    assert response.status_code == 200
    assert response.json()["result"]["vendor_count"] == 1


def test_vendors_outstanding_unknown_vendor_returns_400(client):
    response = client.get("/vendors/outstanding", params={"vendor": "Totally Fake Vendor Name"})
    assert response.status_code == 400


def test_outlets_performance_returns_koramangala_as_best_for_november(client):
    response = client.get("/outlets/performance", params={"year": 2026, "month": 11})
    assert response.status_code == 200
    assert response.json()["result"]["best_outlet"] == "Koramangala"


def test_outlets_performance_invalid_month_returns_422(client):
    response = client.get("/outlets/performance", params={"year": 2026, "month": 13})
    assert response.status_code == 422


def test_ask_without_llm_configured_returns_503(client):
    def override_get_llm_client():
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="LLM service unavailable: no key configured")

    app.dependency_overrides[get_llm_client] = override_get_llm_client
    try:
        response = client.post("/ask", json={"question": "How much did Zomato pay us in October?"})
        assert response.status_code == 503
    finally:
        del app.dependency_overrides[get_llm_client]


def test_ask_with_fake_llm_returns_real_calculated_answer(client):
    fake = FakeLLMClient(
        next_tool_call=ToolCall(
            name="aggregator_reconciliation",
            arguments={"aggregator": "Zomato", "year": 2026, "month": 10, "outlet": None},
        ),
        next_text_reply="Zomato paid out roughly 23 lakh in October.",
    )
    app.dependency_overrides[get_llm_client] = lambda: fake
    try:
        response = client.post("/ask", json={"question": "How much did Zomato pay us in October?"})
        assert response.status_code == 200
        body = response.json()
        assert body["kind"] == "answer"
        # The LLM's own sentence, plus a deterministic source citation
        # footer appended by the pipeline (Phase 8) - not generated by the LLM.
        assert body["text"].startswith("Zomato paid out roughly 23 lakh in October.")
        assert "Source: daily_sales" in body["text"]
    finally:
        del app.dependency_overrides[get_llm_client]


def test_ask_empty_question_rejected_by_validation(client):
    # Override the LLM dependency so this test isolates body validation
    # specifically - without it, FastAPI resolves the (unconfigured, in
    # this test environment) LLM dependency first and this would see a
    # 503 instead, which is a test-isolation concern, not a real bug.
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient()
    try:
        response = client.post("/ask", json={"question": ""})
        assert response.status_code == 422
    finally:
        del app.dependency_overrides[get_llm_client]


def test_data_quality_endpoint_reports_clean_workbook(client):
    response = client.get("/data-quality")
    assert response.status_code == 200
    assert response.json()["result"]["total_issues_found"] == 0


def test_openapi_docs_available(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/health" in paths
    assert "/ask" in paths
    assert "/reconciliation" in paths
    assert "/vendors/outstanding" in paths
    assert "/outlets/performance" in paths
    assert "/data-quality" in paths
