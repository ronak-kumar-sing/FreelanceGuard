"""Unit tests for the LLM client interface and structured output generation."""

import pytest
from pydantic import BaseModel

from app.ai.llm_client import (
    LLMInputTooLong,
    LLMOutputInvalid,
    generate_structured,
)
from app.ai.testing import FakeLLMClient


class Greeting(BaseModel):
    """Greeting test model with name and count."""

    name: str
    count: int


def test_valid_json_first_try() -> None:
    """A valid JSON response is parsed successfully on the first attempt."""
    client = FakeLLMClient(['{"name": "Alice", "count": 3}'])
    result = generate_structured(
        client,
        system="System prompt",
        user="User prompt",
        schema=Greeting,
        max_output_tokens=100,
    )

    assert result.attempts == 1
    assert result.value == Greeting(name="Alice", count=3)
    assert result.raw_text == '{"name": "Alice", "count": 3}'
    assert result.usage.input_tokens == 10
    assert result.usage.output_tokens == 20
    assert result.usage.thought_tokens == 0
    assert result.provider == "fake"
    assert result.model == "fake-model"
    assert result.latency_ms >= 0


def test_invalid_then_valid_retries_once() -> None:
    """An invalid response triggers a retry with error feedback and sums token usage."""
    client = FakeLLMClient(["{}", '{"name": "Bob", "count": 5}'])
    result = generate_structured(
        client,
        system="System prompt",
        user="User prompt",
        schema=Greeting,
        max_output_tokens=100,
    )

    assert result.attempts == 2
    assert result.value == Greeting(name="Bob", count=5)
    assert len(client.calls) == 2
    assert "did not match the JSON schema" in client.calls[1]["user"]
    assert result.usage.input_tokens == 20
    assert result.usage.output_tokens == 40
    assert result.usage.thought_tokens == 0


def test_invalid_twice_raises() -> None:
    """Two consecutive invalid responses raise LLMOutputInvalid."""
    client = FakeLLMClient(["{}", "{}"])
    with pytest.raises(LLMOutputInvalid, match="schema after retry"):
        generate_structured(
            client,
            system="System prompt",
            user="User prompt",
            schema=Greeting,
            max_output_tokens=100,
        )
    assert len(client.calls) == 2


def test_input_too_long_raises_before_calling() -> None:
    """Exceeding max_input_chars raises LLMInputTooLong before making any LLM calls."""
    client = FakeLLMClient(['{"name": "Alice", "count": 1}'])
    with pytest.raises(LLMInputTooLong, match="exceeds limit"):
        generate_structured(
            client,
            system="x" * 50,
            user="y" * 60,
            schema=Greeting,
            max_output_tokens=100,
            max_input_chars=100,
        )
    assert len(client.calls) == 0


def test_schema_is_sent_to_the_model() -> None:
    """The JSON schema from the Pydantic model is passed to the LLM client."""
    client = FakeLLMClient(['{"name": "Charlie", "count": 1}'])
    generate_structured(
        client,
        system="System prompt",
        user="User prompt",
        schema=Greeting,
        max_output_tokens=100,
    )

    assert len(client.calls) == 1
    assert client.calls[0]["json_schema"] == Greeting.model_json_schema()


def test_error_message_has_no_model_text() -> None:
    """The LLMOutputInvalid error message must not leak raw model output text."""
    client = FakeLLMClient(
        [
            '{"name": "SECRET-ANSWER-TEXT", "count": "x"}',
            '{"name": "SECRET-ANSWER-TEXT", "count": "x"}',
        ]
    )
    with pytest.raises(LLMOutputInvalid) as exc_info:
        generate_structured(
            client,
            system="System prompt",
            user="User prompt",
            schema=Greeting,
            max_output_tokens=100,
        )
    assert "SECRET-ANSWER-TEXT" not in str(exc_info.value)
    assert "count" in str(exc_info.value)
