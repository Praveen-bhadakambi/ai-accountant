"""
Exceptions specific to the LLM layer. Calculation errors (InvalidParameterError,
NoMatchingDataError) come from app.calculations.schemas and are allowed to
propagate through this layer unchanged - they're already well-formed.
"""


class LLMProviderError(Exception):
    """The LLM API call itself failed - network error, rate limit, bad
    response, timeout. Always caught at the pipeline boundary and turned
    into a plain, honest message to the user; never allowed to crash the
    bot or be silently retried forever."""


class ClarificationNeeded(Exception):
    """Not an error - a deliberate outcome. Raised whenever the question is
    ambiguous (requirement 4/5): the LLM explicitly asked for clarification,
    its output failed Pydantic validation, or a named outlet/vendor could
    not be resolved to exactly one real record. Carries the question to
    show the user instead of a calculation result."""

    def __init__(self, question: str):
        self.question = question
        super().__init__(question)
