"""Clarity Gate AI feature judging freelance contract goal checkability."""

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.ai.llm_client import (
    LLMClient,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.domain.ai_run import AiRunStatus
from app.services.ai_runs import record_ai_run

FEATURE: Final = "clarity_gate"
PROMPT_VERSION: Final = "v1"
PASS_THRESHOLD: Final = 70
MAX_GOALS: Final = 10
_PRECHECK_PROBLEM: Final = "Add at least one checklist item a stranger can check"


class ClarityVerdict(BaseModel):
    """Pydantic schema for the Clarity Gate AI judge output."""

    score: int = Field(ge=0, le=100)
    problems: list[str] = Field(default_factory=list, max_length=5)
    suggested_done_when: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def self_check(self) -> "ClarityVerdict":
        """Validate self-consistency rules between score, problems, and suggestions."""
        if self.score < 70 and not self.suggested_done_when:
            raise ValueError("score is below 70, so suggested_done_when must not be empty")
        if self.score >= 90 and self.problems:
            raise ValueError("score is 90 or more, so problems must be empty")
        return self


@dataclass(frozen=True, slots=True)
class Goal:
    """A contract goal with title and done_when checklist."""

    title: str
    done_when: tuple[str, ...]

    def __post_init__(self) -> None:
        """Coerce done_when sequence into an immutable tuple."""
        if not isinstance(self.done_when, tuple):
            object.__setattr__(self, "done_when", tuple(self.done_when))


@dataclass(frozen=True, slots=True)
class ClarityResult:
    """Evaluation result for a single goal."""

    goal: Goal
    score: int
    passed: bool
    problems: tuple[str, ...]
    suggested_done_when: tuple[str, ...]
    ai_run_id: UUID | None

    def __post_init__(self) -> None:
        """Coerce problems and suggested_done_when into immutable tuples."""
        if not isinstance(self.problems, tuple):
            object.__setattr__(self, "problems", tuple(self.problems))
        if not isinstance(self.suggested_done_when, tuple):
            object.__setattr__(self, "suggested_done_when", tuple(self.suggested_done_when))


def fence_goal(goal: Goal) -> str:
    """Format a goal inside <untrusted_goal> tags, neutralising closing tags."""
    lines = [f"Goal: {goal.title}", "Done when:"]
    for item in goal.done_when:
        lines.append(f"- {item}")
    content = "\n".join(lines)
    neutralized = re.sub(r"</untrusted_goal>", "</untrusted_goal_>", content, flags=re.IGNORECASE)
    return f"<untrusted_goal>\n{neutralized}\n</untrusted_goal>"


def check_goal(
    client: LLMClient,
    session: Session,
    goal: Goal,
    *,
    today: date,
    user_id: UUID | None = None,
    deal_id: UUID | None = None,
    max_input_chars: int = 60_000,
) -> ClarityResult:
    """Judge a single goal's checkability with pre-check and structured LLM generation."""
    if not goal.done_when or any(len(item.strip()) < 3 for item in goal.done_when):
        return ClarityResult(
            goal=goal,
            score=0,
            passed=False,
            problems=(_PRECHECK_PROBLEM,),
            suggested_done_when=(),
            ai_run_id=None,
        )

    system_prompt = load_prompt("clarity_gate", PROMPT_VERSION)
    user_prompt = fence_goal(goal)

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=ClarityVerdict,
            max_output_tokens=800,
            max_input_chars=max_input_chars,
        )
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
        raise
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
        raise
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
        raise

    verdict = result.value
    passed = verdict.score >= PASS_THRESHOLD

    ai_run = record_ai_run(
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

    return ClarityResult(
        goal=goal,
        score=verdict.score,
        passed=passed,
        problems=tuple(verdict.problems),
        suggested_done_when=tuple(verdict.suggested_done_when),
        ai_run_id=ai_run.id,
    )


def check_goals(
    client: LLMClient,
    session: Session,
    goals: Sequence[Goal],
    **kwargs: Any,
) -> list[ClarityResult]:
    """Check clarity for multiple goals in sequence up to MAX_GOALS."""
    if len(goals) > MAX_GOALS:
        raise ValueError(f"At most {MAX_GOALS} goals per check")
    return [check_goal(client, session, goal, **kwargs) for goal in goals]


def all_passed(results: Sequence[ClarityResult]) -> bool:
    """Return True if all clarity results passed, False otherwise."""
    return all(r.passed for r in results)
