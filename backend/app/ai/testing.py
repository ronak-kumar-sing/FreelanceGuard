"""Test utilities and fake LLM client for testing."""

import hashlib
import math
import random
from collections.abc import Sequence
from typing import Any

from app.ai.embeddings import EMBEDDING_DIM
from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion
from app.ai.tools import Tool, ToolStep, ToolTurn


class UnavailableLLMClient:
    """Fake LLM client representing an unavailable local model."""

    provider: str = "fake"
    model: str = "unavailable"

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        """Raise LLMUnavailable representing an unavailable private model."""
        raise LLMUnavailable("test: no private model")

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        """Raise LLMUnavailable representing an unavailable private model."""
        raise LLMUnavailable("test: no private model")


class FakeCall(dict[str, Any]):
    """Recorded call details to FakeLLMClient supporting dict and attribute access."""

    @property
    def system(self) -> str:
        """System prompt passed to the call."""
        return self.get("system", "")

    @property
    def user(self) -> str:
        """User prompt passed to the call."""
        return self.get("user", "")

    @property
    def json_schema(self) -> dict[str, Any]:
        """JSON schema passed to the call."""
        return self.get("json_schema", {})

    @property
    def max_output_tokens(self) -> int:
        """Max output tokens passed to the call."""
        return self.get("max_output_tokens", 0)

    @property
    def history(self) -> tuple[Any, ...]:
        """History passed to chat_with_tools."""
        return self.get("history", ())

    @property
    def tools(self) -> tuple[Any, ...]:
        """Tools passed to chat_with_tools."""
        return self.get("tools", ())


class FakeLLMClient:
    """Fake LLM client returning predetermined responses for testing."""

    provider: str = "fake"

    def __init__(
        self,
        responses: list[str] | None = None,
        model: str = "fake-model",
        tool_steps: list[ToolStep] | None = None,
    ) -> None:
        """Initialize with a list of responses and optional tool steps."""
        self.responses = list(responses) if responses is not None else []
        self.model = model
        self.tool_steps = list(tool_steps) if tool_steps is not None else []
        self.calls: list[FakeCall] = []
        self._index = 0
        self._tool_index = 0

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

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        """Record the call and return the next predetermined tool step."""
        self.calls.append(
            FakeCall(
                system=system,
                history=tuple(history),
                tools=tuple(tools),
                max_output_tokens=max_output_tokens,
            )
        )
        if self._tool_index >= len(self.tool_steps):
            return ToolStep(text=None, calls=(), usage=LLMUsage(0, 0, 0))
        step = self.tool_steps[self._tool_index]
        self._tool_index += 1
        return step


def _deterministic_unit_vector(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Generate a deterministic unit vector of given dimension from text SHA-256."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    rng = random.Random(digest)
    raw = [rng.gauss(0.0, 1.0) for _ in range(dim)]
    norm = math.sqrt(sum(x * x for x in raw))
    if norm == 0.0:
        raw[0] = 1.0
        norm = 1.0
    return [x / norm for x in raw]


class FakeEmbeddingClient:
    """Fake embedding client returning deterministic unit vectors for testing."""

    def __init__(self, model: str = "fake-embedding-model") -> None:
        """Initialize fake embedding client."""
        self.model = model
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate deterministic unit vectors of length 1024 for each text."""
        text_list = list(texts)
        self.calls.append(text_list)
        return [_deterministic_unit_vector(t) for t in text_list]
