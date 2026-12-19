"""
Runs the three mandatory assignment questions through the REAL Groq API
(not the fake test client) against your real ingested database. Requires
GROQ_API_KEY to be set in your .env file.

This cannot be run from the environment that built this project (no
network access to api.groq.com there) - run it on your own machine after
`python scripts\\ingest.py` has been run at least once.

Usage:
    python scripts\\demo_llm_live.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import SessionLocal  # noqa: E402
from app.llm.client import GroqLLMClient  # noqa: E402
from app.llm.exceptions import LLMProviderError  # noqa: E402
from app.llm.pipeline import answer_question  # noqa: E402

QUESTIONS = [
    "How much did Zomato pay us in October?",
    "Which vendors haven't we paid, and how much do we owe them?",
    "Which outlet did best last month?",
    "Compare Zomato payouts to sales for each outlet in October, which gap is biggest?",
    "Which vendors are overdue, and what happens to cash if we pay them all this week?",
    "How much did we make?",  # deliberately ambiguous - should ask for clarification, not guess
]


def main() -> None:
    try:
        client = GroqLLMClient()
    except LLMProviderError as e:
        print(f"Could not start the LLM client: {e}")
        print("Check that GROQ_API_KEY is set in your .env file.")
        return

    session = SessionLocal()
    for question in QUESTIONS:
        print("=" * 78)
        print(f"Q: {question}")
        print("=" * 78)
        result = answer_question(session, client, question)
        print(f"[{result.kind}] {result.text}")
        print()
    session.close()


if __name__ == "__main__":
    main()
