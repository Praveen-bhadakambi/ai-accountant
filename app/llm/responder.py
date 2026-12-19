"""
Turns a CalculationResult into a natural-language reply. The LLM here is
given ONLY the serialized result (numbers already computed, Decimal ->
str so nothing gets re-parsed as float) - it cannot see the database and
has no tool access, so there is no path for it to alter or invent a
number (requirement 8).
"""

import json

from app.calculations.schemas import CalculationResult
from app.llm.client import LLMClient
from app.llm.prompts import RESPONDER_SYSTEM_PROMPT


def phrase_answer(client: LLMClient, question: str, calc_result: CalculationResult) -> str:
    payload = {
        "question": question,
        "computed_result": calc_result.to_dict(),
    }
    user_message = json.dumps(payload, indent=2)
    return client.generate_text(RESPONDER_SYSTEM_PROMPT, user_message)
