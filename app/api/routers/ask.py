from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_llm_client
from app.api.schemas import AskRequest, AskResponse
from app.llm.client import LLMClient
from app.llm.pipeline import answer_question
from app.logging_config import logger

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    db: Session = Depends(get_db),
    llm_client: LLMClient = Depends(get_llm_client),
) -> AskResponse:
    logger.info("Question received: %r (chat_id=%s)", request.question, request.chat_id)
    result = answer_question(db, llm_client, request.question, chat_id=request.chat_id)
    logger.info("Question resolved: kind=%s intent=%s", result.kind, result.intent_name)
    return AskResponse(kind=result.kind, text=result.text, intent_name=result.intent_name)
