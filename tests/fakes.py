"""
A fake LLM client implementing the same app.llm.client.LLMClient protocol
as GroqLLMClient, used throughout the test suite so the NLU pipeline is
fully testable without network access or a real API key. It simulates
exactly what a real LLM is expected to return for a given input - each
test wires up the canned response it needs and can assert on what was
actually passed to the client.
"""

from dataclasses import dataclass, field
from typing import Any

from app.llm.client import IntentResponse, ToolCall
from app.llm.exceptions import LLMProviderError


@dataclass
class FakeLLMClient:
    next_tool_call: ToolCall | None = None
    next_text_reply: str = "This is a fake phrased answer."
    raise_on_extract: Exception | None = None
    raise_on_generate: Exception | None = None
    calls: list[dict] = field(default_factory=list)

    def extract_intent(self, system_prompt: str, user_message: str, tools: list[dict]) -> IntentResponse:
        self.calls.append({"method": "extract_intent", "user_message": user_message, "tools": tools})
        if self.raise_on_extract:
            raise self.raise_on_extract
        if self.next_tool_call is None:
            return IntentResponse(tool_call=None, text="I'm not sure what you mean.")
        return IntentResponse(tool_call=self.next_tool_call)

    def generate_text(self, system_prompt: str, user_message: str) -> str:
        self.calls.append({"method": "generate_text", "user_message": user_message})
        if self.raise_on_generate:
            raise self.raise_on_generate
        return self.next_text_reply
