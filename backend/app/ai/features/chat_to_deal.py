"""AI feature to draft contract deals from freelance chat exports."""

import logging
import time
from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.features.chat_import import fence_chat, parse_chat
from app.ai.llm_client import (
    LLMClient,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.domain.ai_run import AiRunStatus
from app.domain.country import Country
from app.domain.money import Currency
from app.services.ai_runs import record_ai_run

logger = logging.getLogger(__name__)

FEATURE = "chat_to_deal"
PROMPT_VERSION = "v1"


class MilestoneDraft(BaseModel):
    """Milestone deliverable proposed by the AI draft."""

    title: str = Field(max_length=200)
    done_when: list[str] = Field(min_length=1, max_length=10)
    price_major: int | None = Field(default=None, ge=0)  # whole rupees or yen
    due_date: date | None = None
    evidence: list[str] = Field(default_factory=list, max_length=3)  # short exact quotes


class ChatDealDraft(BaseModel):
    """Full draft contract output schema from the AI model."""

    title: str = Field(max_length=200)
    country: Literal["IN", "JP"] | None = None
    currency: Literal["INR", "JPY"] | None = None
    milestones: list[MilestoneDraft] = Field(min_length=1, max_length=10)
    missing_info: list[str] = Field(default_factory=list, max_length=10)


@dataclass(frozen=True, slots=True)
class DraftMilestone:
    """Post-processed milestone with price converted to minor monetary units."""

    title: str
    done_when: tuple[str, ...]
    price: int | None  # smallest unit: paise or yen
    due_date: date | None
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ChatToDealResult:
    """Final result of the chat-to-deal drafting pipeline."""

    title: str
    country: Country | None
    currency: Currency | None
    milestones: tuple[DraftMilestone, ...]
    missing_info: tuple[str, ...]
    ai_run_id: UUID
    model: str


def to_minor_units(price_major: int | None, currency: Currency | None) -> int | None:
    """Convert a major-unit price (rupees, yen) to minor units (paise, yen)."""
    if price_major is None or currency is None:
        return None
    return price_major * (10**currency.minor_units)


def chat_to_deal(
    client: LLMClient,
    session: Session,
    *,
    chat_text: str,
    today: date,
    user_id: UUID | None = None,
    max_input_chars: int = 60_000,
) -> ChatToDealResult:
    """Convert chat text to a contract deal draft using structured LLM generation."""
    messages = parse_chat(chat_text)
    fenced_chat = fence_chat(messages)

    prompt_template = load_prompt("chat_to_deal", PROMPT_VERSION)
    system_prompt = prompt_template.replace("{today}", today.isoformat())

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=fenced_chat,
            schema=ChatDealDraft,
            max_output_tokens=2000,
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
            user_id=user_id,
        )
        raise

    draft = result.value
    country = Country(draft.country) if draft.country is not None else None
    currency = Currency(draft.currency) if draft.currency is not None else None

    missing_info = list(draft.missing_info)
    if currency is None:
        note = "Currency is not clear in the chat"
        if note not in missing_info:
            missing_info.append(note)

    milestones = tuple(
        DraftMilestone(
            title=m.title,
            done_when=tuple(m.done_when),
            price=to_minor_units(m.price_major, currency),
            due_date=m.due_date,
            evidence=tuple(m.evidence),
        )
        for m in draft.milestones
    )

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
        user_id=user_id,
    )

    return ChatToDealResult(
        title=draft.title,
        country=country,
        currency=currency,
        milestones=milestones,
        missing_info=tuple(missing_info),
        ai_run_id=ai_run.id,
        model=result.model,
    )
