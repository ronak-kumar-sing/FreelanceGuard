"""Unified LLM client interface and structured generation for FreelanceGuard."""

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    from app.ai.tools import Tool, ToolStep, ToolTurn

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LLMUsage:
    """Token usage counts for an LLM call."""

    input_tokens: int
    output_tokens: int
    thought_tokens: int = 0


@dataclass(frozen=True, slots=True)
class RawCompletion:
    """Raw response text and usage metadata from an LLM call."""

    text: str
    usage: LLMUsage
    model: str


class LLMError(Exception):
    """Base exception for all FreelanceGuard LLM errors."""


class LLMUnavailable(LLMError):
    """Raised when an LLM provider cannot be reached or returns an HTTP error."""


class LLMOutputInvalid(LLMError):
    """Raised when model output fails validation even after retry."""

    def __init__(
        self,
        message: str,
        *,
        usage: LLMUsage | None = None,
        attempts: int = 0,
    ) -> None:
        super().__init__(message)
        self.usage = usage if usage is not None else LLMUsage(0, 0, 0)
        self.attempts = attempts


class LLMInputTooLong(LLMError):
    """Raised when the combined prompt exceeds the maximum character limit."""


class LLMClient(Protocol):
    """Protocol that all LLM provider adapters must implement."""

    provider: str
    model: str

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        """Request a JSON completion adhering to the given schema."""
        ...

    def chat_with_tools(
        self,
        system: str,
        history: Sequence["ToolTurn"],
        tools: Sequence["Tool"],
        max_output_tokens: int,
    ) -> "ToolStep":
        """Request a tool-calling chat step."""
        ...


@dataclass(frozen=True, slots=True)
class LLMResult[T: BaseModel]:
    """Structured output result validated against a Pydantic model."""

    value: T
    raw_text: str
    usage: LLMUsage
    provider: str
    model: str
    latency_ms: int
    attempts: int


def _format_errors(error: ValidationError, limit: int = 2000) -> str:
    """Format validation errors without model input values or URLs."""
    items = [
        f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
        for e in error.errors(include_input=False, include_url=False)
    ]
    return "; ".join(items)[:limit]


def generate_structured[T: BaseModel](
    client: LLMClient,
    *,
    system: str,
    user: str,
    schema: type[T],
    max_output_tokens: int,
    max_input_chars: int = 60_000,
    validation_context: dict[str, Any] | None = None,
) -> LLMResult[T]:
    """Generate structured output validated against a Pydantic schema with retry."""
    if len(system) + len(user) > max_input_chars:
        raise LLMInputTooLong(
            f"Prompt length ({len(system) + len(user)}) exceeds limit of {max_input_chars}"
        )

    json_schema = schema.model_json_schema()
    start_time = time.perf_counter()

    attempts = 1
    completion = client.complete_json(
        system=system,
        user=user,
        json_schema=json_schema,
        max_output_tokens=max_output_tokens,
    )
    total_input = completion.usage.input_tokens
    total_output = completion.usage.output_tokens
    total_thought = completion.usage.thought_tokens
    raw_text = completion.text

    try:
        value = schema.model_validate_json(raw_text, context=validation_context)
    except ValidationError as first_err:
        attempts = 2
        err_msg = _format_errors(first_err)
        retry_user = (
            user
            + "\n\nYour previous answer did not match the JSON schema. Errors:\n"
            + err_msg
            + "\nReturn only JSON that matches the schema."
        )
        retry_completion = client.complete_json(
            system=system,
            user=retry_user,
            json_schema=json_schema,
            max_output_tokens=max_output_tokens,
        )
        total_input += retry_completion.usage.input_tokens
        total_output += retry_completion.usage.output_tokens
        total_thought += retry_completion.usage.thought_tokens
        raw_text = retry_completion.text

        try:
            value = schema.model_validate_json(raw_text, context=validation_context)
        except ValidationError as second_err:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            logger.info(
                "LLM call failed validation (provider=%s, model=%s, attempts=%d, "
                "input_tokens=%d, output_tokens=%d, thought_tokens=%d, latency_ms=%d)",
                client.provider,
                client.model,
                attempts,
                total_input,
                total_output,
                total_thought,
                latency_ms,
            )
            usage = LLMUsage(
                input_tokens=total_input,
                output_tokens=total_output,
                thought_tokens=total_thought,
            )
            raise LLMOutputInvalid(
                f"Model output did not match schema after retry: {_format_errors(second_err)}",
                usage=usage,
                attempts=attempts,
            ) from second_err

    latency_ms = int((time.perf_counter() - start_time) * 1000)
    logger.info(
        "LLM call completed (provider=%s, model=%s, attempts=%d, "
        "input_tokens=%d, output_tokens=%d, thought_tokens=%d, latency_ms=%d)",
        client.provider,
        client.model,
        attempts,
        total_input,
        total_output,
        total_thought,
        latency_ms,
    )

    usage = LLMUsage(
        input_tokens=total_input,
        output_tokens=total_output,
        thought_tokens=total_thought,
    )
    return LLMResult(
        value=value,
        raw_text=raw_text,
        usage=usage,
        provider=client.provider,
        model=client.model,
        latency_ms=latency_ms,
        attempts=attempts,
    )
