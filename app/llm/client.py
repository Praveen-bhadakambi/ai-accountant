"""
The ONLY file in this package that knows which LLM provider is in use.
Everything else (intent_parser.py, router.py, responder.py) talks to the
LLMClient protocol below, never to the `groq` package directly - so
swapping providers later (the architecture's LLM_PROVIDER env var) means
changing this file, not the business logic that uses it (requirement 12).

Provider config (API key, model name) is read from app.config, which
reads it from the environment - never hardcoded here.
"""

from dataclasses import dataclass
from typing import Any, Protocol

import groq

from app.config import LLM_API_KEY, LLM_MODEL
from app.llm.exceptions import LLMProviderError

DEFAULT_MODEL = LLM_MODEL  # see app/config.py for the model-deprecation note


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class IntentResponse:
    """What the LLM returned for an intent-extraction call: either a tool
    call (the normal case) or, if the model replied with plain text
    instead of calling a tool, that text (treated upstream as a sign
    something went wrong with the prompt, not a valid outcome)."""
    tool_call: ToolCall | None
    text: str | None = None


class LLMClient(Protocol):
    """The interface every provider implementation (real or fake, for
    tests) must satisfy. Business logic depends on this, not on groq.Groq."""

    def extract_intent(self, system_prompt: str, user_message: str, tools: list[dict]) -> IntentResponse: ...

    def generate_text(self, system_prompt: str, user_message: str) -> str: ...


class GroqLLMClient:
    """Real implementation, backed by Groq's chat completions API."""

    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL):
        key = api_key or LLM_API_KEY
        if not key:
            raise LLMProviderError(
                "No LLM API key configured. Set LLM_API_KEY in your .env file."
            )
        self._client = groq.Groq(api_key=key)
        self._model = model

    def extract_intent(self, system_prompt: str, user_message: str, tools: list[dict]) -> IntentResponse:
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                tools=tools,
                tool_choice="required",  # must call a tool, never free-text for intent extraction
                temperature=0,
            )
        except groq.APIConnectionError as e:
            raise LLMProviderError(f"Could not reach the LLM service: {e}") from e
        except groq.RateLimitError as e:
            raise LLMProviderError(f"LLM service rate limit hit: {e}") from e
        except groq.APIStatusError as e:
            raise LLMProviderError(f"LLM service returned an error (status {e.status_code}): {e}") from e
        except groq.APIError as e:
            raise LLMProviderError(f"LLM service error: {e}") from e

        choice = response.choices[0]
        message = choice.message
        if message.tool_calls:
            import json
            call = message.tool_calls[0]
            try:
                args = json.loads(call.function.arguments)
            except json.JSONDecodeError as e:
                raise LLMProviderError(f"LLM returned malformed tool arguments: {e}") from e
            return IntentResponse(tool_call=ToolCall(name=call.function.name, arguments=args))
        return IntentResponse(tool_call=None, text=message.content)

    def generate_text(self, system_prompt: str, user_message: str) -> str:
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=0.3,
            )
        except groq.APIConnectionError as e:
            raise LLMProviderError(f"Could not reach the LLM service: {e}") from e
        except groq.RateLimitError as e:
            raise LLMProviderError(f"LLM service rate limit hit: {e}") from e
        except groq.APIStatusError as e:
            raise LLMProviderError(f"LLM service returned an error (status {e.status_code}): {e}") from e
        except groq.APIError as e:
            raise LLMProviderError(f"LLM service error: {e}") from e

        content = response.choices[0].message.content
        if not content:
            raise LLMProviderError("LLM returned an empty response.")
        return content
