"""
FastAPI dependencies. Kept separate from route handlers so tests can
override them (a test DB session, a fake LLM client) without touching
route code - exactly how tests/test_api.py does it.
"""

from functools import lru_cache
from typing import Generator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.llm.client import GroqLLMClient, LLMClient
from app.llm.exceptions import LLMProviderError
from app.logging_config import logger


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@lru_cache(maxsize=1)
def _cached_llm_client() -> LLMClient:
    return GroqLLMClient()


def get_llm_client() -> LLMClient:
    """Constructed lazily and cached - so the API can start up and serve
    /health, /reconciliation, /vendors/outstanding, /outlets/performance
    (none of which need an LLM) even if LLM_API_KEY is missing. Only
    POST /ask actually requires it; a missing/invalid key surfaces here
    as a 503, not a crash, and not a 500 (it's a configuration problem,
    not an application bug)."""
    try:
        return _cached_llm_client()
    except LLMProviderError as e:
        logger.warning("LLM client unavailable: %s", e)
        raise HTTPException(status_code=503, detail=f"LLM service unavailable: {e}") from e
