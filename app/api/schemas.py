"""
Request/response schemas for the HTTP API. These wrap (not replace) the
existing app.calculations.schemas.CalculationResult and app.llm.pipeline.
PipelineResult - this layer only adapts them to HTTP, it computes nothing
itself.
"""

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"]
    database_connected: bool


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, description="A natural-language financial question.")
    chat_id: Optional[str] = Field(
        default=None,
        description="Caller-supplied identifier (e.g. a Telegram chat id) for isolated per-chat conversation "
        "context. Omit for a one-off question with no follow-up context.",
    )


class AskResponse(BaseModel):
    kind: Literal["answer", "clarification", "error"]
    text: str
    intent_name: Optional[str] = None


class SourceReferenceOut(BaseModel):
    table: str
    description: str
    row_count: int
    sample_source_rows: list[int]


class CalculationResultOut(BaseModel):
    """Mirrors app.calculations.schemas.CalculationResult.to_dict() as a
    typed model, purely so it shows up correctly in the Swagger/OpenAPI docs."""
    result: dict[str, Any]
    assumptions: list[str]
    warnings: list[str]
    sources: list[SourceReferenceOut]


class ErrorResponse(BaseModel):
    detail: str
