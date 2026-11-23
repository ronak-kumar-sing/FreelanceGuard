"""Test utilities and fake LLM client for testing."""

from typing import Any

from app.ai.llm_client import LLMUsage, RawCompletion


class FakeCall(dict[str, Any]):
    """Recorded call details to FakeLLMClient supporting dict and attribute access."""

    @property
    def system(self) -> str:
        """System prompt passed to the call."""
        return self["system"]

    @property
    def user(self) -> str:
        """User prompt passed to the call."""
        return self["user"]

    @property
    def json_schema(self) -> dict[str, Any]:
        """JSON schema passed to the call."""
        return self["json_schema"]

    @property
    def max_output_tokens(self) -> int:
        """Max output tokens passed to the call."""
        return self["max_output_tokens"]


class FakeLLMClient:
    """Fake LLM client returning predetermined responses for testing."""

    provider: str = "fake"

    def __init__(self, responses: list[str], model: str = "fake-model") -> None:
        """Initialize with a list of responses to return sequentially."""
        self.responses = list(responses)
        self.model = model
        self.calls: list[FakeCall] = []
        self._index = 0

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        """Record the call and return the next predetermined response."""
        self.calls.append(
            FakeCall(
                system=system,
                user=user,
                json_schema=json_schema,
                max_output_tokens=max_output_tokens,
            )
        )
        if self._index >= len(self.responses):
            raise IndexError(f"FakeLLMClient ran out of responses at index {self._index}")
        text = self.responses[self._index]
        self._index += 1
        usage = LLMUsage(input_tokens=10, output_tokens=20, thought_tokens=0)
        return RawCompletion(text=text, usage=usage, model=self.model)
