"""Change request classification AI feature using bound tools and structured verdict."""

import logging
import re
import time
from datetime import date
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
)
from app.ai.prompts import load_prompt
from app.ai.tools import Tool, generate_with_tools
from app.db.models import ChangeRequestRow, DealVersion, MilestoneRow
from app.db.models import Deal as DealRow
from app.domain.ai_run import AiRunStatus
from app.domain.contract import deal_from_content
from app.domain.deal import Deal, Milestone
from app.services.ai_runs import record_ai_run
from app.services.change_requests import record_ai_label

logger = logging.getLogger(__name__)

FEATURE: Final = "change_classifier"
PROMPT_VERSION: Final = "v1"


class ChangeVerdict(BaseModel):
    """Output schema for change request classification."""

    label: Literal["revision", "new_work"]
    reason: str = Field(max_length=500)
    confidence: int = Field(ge=0, le=100)
    scope_items: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def self_check(self, info: ValidationInfo) -> "ChangeVerdict":
        """Verify that a revision names the agreed done_when items it changes."""
        if self.label == "revision":
            if not self.scope_items:
                raise ValueError("a revision must name the agreed done_when items it changes")
            if isinstance(info.context, dict) and "done_when" in info.context:
                done_when = info.context["done_when"]
                for item in self.scope_items:
                    if item not in done_when:
                        raise ValueError(
                            "scope_items must be copied exactly from the agreed done_when list"
                        )
        return self


class EmptyArgs(BaseModel):
    """Empty arguments model for tools taking no parameters."""


def fence_change(text: str) -> str:
    """Fence untrusted change text, neutralising any closing tags."""
    neutralized = re.sub(r"</untrusted_change>", "</_untrusted_change>", text, flags=re.IGNORECASE)
    return f"<untrusted_change>\n{neutralized}\n</untrusted_change>"


def _get_locked_milestone_and_deal(
    session: Session, change_request: ChangeRequestRow
) -> tuple[Deal, Milestone, MilestoneRow]:
    deal_row = session.get(DealRow, change_request.deal_id)
    if deal_row is None:
        raise LookupError("Deal not found")

    milestone_row = session.get(MilestoneRow, change_request.milestone_id)
    if milestone_row is None:
        raise LookupError("Milestone not found")

    if deal_row.locked_version_id is None:
        raise LookupError("Locked contract version not found")

    locked_version = session.get(DealVersion, deal_row.locked_version_id)
    if locked_version is None:
        raise LookupError("Locked contract version not found")

    locked_deal = deal_from_content(locked_version.content)
    milestone = locked_deal.milestones[milestone_row.position - 1]
    return locked_deal, milestone, milestone_row


def build_tools(session: Session, change_request: ChangeRequestRow) -> list[Tool]:
    """Build three read-only tools bound to the specified change request."""
    locked_deal, milestone, milestone_row = _get_locked_milestone_and_deal(session, change_request)

    def handle_get_locked_scope(_args: EmptyArgs) -> dict[str, Any]:
        return {
            "milestone_title": milestone.title,
            "done_when": list(milestone.done_when),
            "price": milestone.price.amount,
            "currency": locked_deal.currency.value,
            "due_date": milestone.due_date.isoformat(),
        }

    def handle_get_revision_status(_args: EmptyArgs) -> dict[str, Any]:
        session.refresh(milestone_row)
        revisions_allowed = locked_deal.terms.revisions_per_milestone
        return {
            "milestone_status": milestone_row.status.value,
            "revisions_used": milestone_row.revisions_used,
            "revisions_allowed": revisions_allowed,
        }

    def handle_get_previous_change_requests(_args: EmptyArgs) -> Any:
        stmt = (
            select(ChangeRequestRow)
            .where(
                ChangeRequestRow.milestone_id == change_request.milestone_id,
                ChangeRequestRow.id != change_request.id,
            )
            .order_by(ChangeRequestRow.created_at.desc())
            .limit(10)
        )
        earlier = session.execute(stmt).scalars().all()
        return [
            {
                "text": cr.text,
                "status": cr.status.value,
                "ai_label": cr.ai_label.value if cr.ai_label is not None else None,
            }
            for cr in earlier
        ]

    return [
        Tool(
            name="get_locked_scope",
            description="Get the agreed milestone scope items from the locked contract version",
            args_model=EmptyArgs,
            handler=handle_get_locked_scope,
        ),
        Tool(
            name="get_revision_status",
            description="Get milestone status and revision count details",
            args_model=EmptyArgs,
            handler=handle_get_revision_status,
        ),
        Tool(
            name="get_previous_change_requests",
            description="Get up to 10 earlier change requests on the same milestone",
            args_model=EmptyArgs,
            handler=handle_get_previous_change_requests,
        ),
    ]


def classify_change(
    client: LLMClient,
    session: Session,
    change_request_id: UUID,
    *,
    today: date,
    user_id: UUID | None = None,
) -> ChangeRequestRow:
    """Classify a change request as revision or new_work using tools and structured output."""
    cr = session.get(ChangeRequestRow, change_request_id)
    if cr is None:
        raise LookupError("Change request not found")

    system_prompt = load_prompt("change_classifier", PROMPT_VERSION)
    user_prompt = fence_change(cr.text)
    tools = build_tools(session, cr)
    _, milestone, _ = _get_locked_milestone_and_deal(session, cr)

    start_time = time.perf_counter()
    try:
        loop_result = generate_with_tools(
            client,
            system=system_prompt,
            user=user_prompt,
            tools=tools,
            schema=ChangeVerdict,
            max_tool_calls=4,
            max_output_tokens=600,
            required_tools=("get_locked_scope",),
            validation_context={"done_when": list(milestone.done_when)},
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
            deal_id=cr.deal_id,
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
            deal_id=cr.deal_id,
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
            deal_id=cr.deal_id,
            user_id=user_id,
        )
        raise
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
            deal_id=cr.deal_id,
            user_id=user_id,
        )
        raise

    ai_run = record_ai_run(
        session,
        feature=FEATURE,
        prompt_version=PROMPT_VERSION,
        provider=client.provider,
        model=client.model,
        status=AiRunStatus.OK,
        attempts=loop_result.structured.attempts,
        input_tokens=loop_result.usage.input_tokens,
        output_tokens=loop_result.usage.output_tokens,
        thought_tokens=loop_result.usage.thought_tokens,
        latency_ms=loop_result.latency_ms,
        on=today,
        deal_id=cr.deal_id,
        user_id=user_id,
    )

    verdict = loop_result.structured.value
    updated_cr = record_ai_label(
        session,
        change_request_id=cr.id,
        label=verdict.label,
        reason=verdict.reason,
        confidence=verdict.confidence,
        ai_run_id=ai_run.id,
    )
    logger.info("Classified change request %s as %s", cr.id, verdict.label)
    return updated_cr
