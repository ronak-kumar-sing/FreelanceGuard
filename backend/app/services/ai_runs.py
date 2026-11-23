"""Service for recording AI execution runs and telemetry."""

from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai.pricing import estimate_cost_micro_usd
from app.db.models import AiRun
from app.domain.ai_run import AiRunStatus


def record_ai_run(
    session: Session,
    *,
    feature: str,
    prompt_version: str,
    provider: str,
    model: str,
    status: AiRunStatus,
    attempts: int,
    input_tokens: int,
    output_tokens: int,
    thought_tokens: int,
    latency_ms: int,
    on: date,
    error: str | None = None,
    deal_id: UUID | None = None,
    user_id: UUID | None = None,
) -> AiRun:
    """Record an AI run with estimated cost and persist to the database."""
    cost_micro_usd = estimate_cost_micro_usd(
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        on=on,
    )
    truncated_error = error[:500] if error is not None else None
    ai_run = AiRun(
        feature=feature,
        prompt_version=prompt_version,
        provider=provider,
        model=model,
        status=status,
        attempts=attempts,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thought_tokens=thought_tokens,
        cost_micro_usd=cost_micro_usd,
        latency_ms=latency_ms,
        error=truncated_error,
        deal_id=deal_id,
        user_id=user_id,
    )
    session.add(ai_run)
    session.flush()
    return ai_run
