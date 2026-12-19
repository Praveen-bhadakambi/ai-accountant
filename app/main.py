"""
FastAPI application entry point.

GET /conversations was in the Phase 6 spec "only if history exists" - it
does not yet: conversation context/history storage was designed in
ARCHITECTURE.md (conversation_state table) but was never built, because
Phase 5's pipeline answers one question at a time with no persisted
context. Building a real conversation history store belongs with Phase 7
(Telegram), where per-chat follow-ups actually get used. Documented here,
not silently omitted.

Run with:
    uvicorn app.main:app --reload
Interactive API docs (Swagger UI) are then at http://127.0.0.1:8000/docs
"""

import traceback

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routers import ask, data_quality, health, outlets, reconciliation, telegram_webhook, vendors
from app.db.session import init_db
from app.logging_config import configure_logging, logger

configure_logging()

# Ensures every table the current code knows about exists, even if the
# database file predates a later phase's new model (e.g. conversation_state,
# added in Phase 7). Only ever ADDS missing tables - never drops or alters
# existing ones, so this is always safe to run on startup.
init_db()

app = FastAPI(
    title="AI Accountant API",
    description="Restaurant financial intelligence API - natural-language questions and direct calculation endpoints.",
    version="1.0.0",
)

app.include_router(health.router)
app.include_router(ask.router)
app.include_router(reconciliation.router)
app.include_router(vendors.router)
app.include_router(outlets.router)
app.include_router(telegram_webhook.router)
app.include_router(data_quality.router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Last resort: anything not already caught by a router's own
    try/except. Logs the full traceback server-side; the client gets a
    generic message, never a stack trace or internal detail."""
    logger.error("Unhandled exception on %s %s:\n%s", request.method, request.url.path, traceback.format_exc())
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})
