"""
Tests the REAL GroqLLMClient's exception-wrapping (requirement 11),
without needing a valid API key or a successful call. A dummy key
against the real Groq endpoint fails one of two ways depending on the
environment this runs in: a network-level connection failure (e.g. in a
sandboxed CI environment with no egress to api.groq.com) or an
authentication error from Groq itself (on a machine with normal internet
access and an invalid key). Both are real exception types the groq
package raises, both are caught in client.py, and both must come out as
our own LLMProviderError either way - this test passes in either
environment.
"""

import pytest

from app.llm.client import GroqLLMClient
from app.llm.exceptions import LLMProviderError
from app.llm.schemas import build_tool_definitions


def test_bad_api_key_raises_llm_provider_error_not_a_raw_groq_exception():
    client = GroqLLMClient(api_key="gsk_definitely_not_a_real_key_000000000000000000000000")
    with pytest.raises(LLMProviderError):
        client.extract_intent(
            system_prompt="test",
            user_message="How much did Zomato pay us in October?",
            tools=build_tool_definitions(),
        )


def test_missing_api_key_raises_llm_provider_error_at_construction(monkeypatch):
    # Explicitly simulate "no key configured anywhere" by patching out the
    # env-sourced default too - without this, a real LLM_API_KEY already
    # set in the developer's own .env (as it now is, for the live demo)
    # would make api_key="" fall back to that real key, which is the
    # correct behavior, not something this test should fight against.
    monkeypatch.setattr("app.llm.client.LLM_API_KEY", None)
    with pytest.raises(LLMProviderError):
        GroqLLMClient(api_key="")
