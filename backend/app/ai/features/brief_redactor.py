"""Brief redactor AI feature for FreelanceGuard private rescue briefs."""

import logging
import secrets
import time
from datetime import date
from typing import Final
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy.orm import Session

from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.domain.ai_run import AiRunStatus
from app.domain.injection import neutralise_tags
from app.services.ai_runs import record_ai_run

logger = logging.getLogger(__name__)

FEATURE: Final = "brief_redactor"
PROMPT_VERSION: Final = "v1"
CLOUD_PROVIDERS: Final = frozenset({"gemini"})


class RedactedLine(BaseModel):
    """A single redacted brief line."""

    model_config = {"extra": "forbid"}

    id: str = Field(pattern=r"^(m\d{1,3}\.(t|d\d{1,2})|s\d{1,2})$")
    text: str | None = Field(default=None, max_length=300)


class RedactedLines(BaseModel):
    """Structured collection of redacted brief lines."""

    model_config = {"extra": "forbid"}

    lines: list[RedactedLine] = Field(max_length=200)

    @model_validator(mode="after")
    def validate_ids(self, info: ValidationInfo) -> "RedactedLines":
        """Validate that info.context['ids'] matches the returned line IDs exactly."""
        expected_ids = (info.context or {}).get("ids")
        if expected_ids is not None:
            actual_ids = [line.id for line in self.lines]
            expected_set = set(expected_ids)
            actual_set = set(actual_ids)
            if len(actual_ids) != len(actual_set) or actual_set != expected_set:
                missing = sorted(expected_set - actual_set)
                extra = sorted(actual_set - expected_set)
                reasons: list[str] = []
                if missing:
                    reasons.append(f"missing ids: {', '.join(missing)}")
                if extra:
                    reasons.append(f"extra ids: {', '.join(extra)}")
                if len(actual_ids) != len(actual_set):
                    reasons.append("duplicate ids")
                raise ValueError("; ".join(reasons))
        return self


def redact_lines(
    client: LLMClient,
    session: Session,
    lines: dict[str, str],
    *,
    deal_id: UUID,
    user_id: UUID,
    today: date,
) -> dict[str, str | None] | None:
    """Redact brief lines using a local LLM, recording AI telemetry."""
    if client.provider in CLOUD_PROVIDERS:
        raise ValueError("Private brief text must use the local model")

    if not lines:
        return {}

    boundary = secrets.token_hex(4)
    first_line = (
        f'The lines are between the two untrusted_lines tags with id="{boundary}". '
        f'Each line is "<id> | <text>".'
    )
    raw_lines = [
        f"{lid} | {neutralise_tags(text, ('untrusted_lines',))}" for lid, text in lines.items()
    ]
    content = "\n".join(raw_lines)
    untrusted_block = (
        f'<untrusted_lines id="{boundary}">\n{content}\n</untrusted_lines id="{boundary}">'
    )
    user_prompt = f"{first_line}\n\n{untrusted_block}"
    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=RedactedLines,
            max_output_tokens=1500,
            validation_context={"ids": list(lines)},
        )
        record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=result.provider,
            model=result.model,
            status=AiRunStatus.OK,
            attempts=result.attempts,
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            thought_tokens=result.usage.thought_tokens,
            latency_ms=result.latency_ms,
            on=today,
            deal_id=deal_id,
            user_id=user_id,
        )
        output: dict[str, str | None] = {}
        for line in result.value.lines:
            text = line.text.strip() if line.text and line.text.strip() else None
            output[line.id] = text
        return output
    except LLMOutputInvalid as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INVALID_OUTPUT,
            attempts=err.attempts,
            input_tokens=err.usage.input_tokens,
            output_tokens=err.usage.output_tokens,
            thought_tokens=err.usage.thought_tokens,
            latency_ms=latency_ms,
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return None
    except LLMUnavailable as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return None
    except LLMInputTooLong as err:
        record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.INPUT_TOO_LONG,
            attempts=0,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=0,
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return None
    except LLMError as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        record_ai_run(
            session,
            feature=FEATURE,
            prompt_version=PROMPT_VERSION,
            provider=client.provider,
            model=client.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today,
            error=str(err),
            deal_id=deal_id,
            user_id=user_id,
        )
        return None
