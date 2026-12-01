"""Evidence pack generation for FreelanceGuard dispute resolution."""

import logging
import re
import time
import uuid
from datetime import UTC, date
from typing import Annotated, Any, Final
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
from app.db.models import AiDocumentRow, MilestoneRow
from app.db.models import Deal as DealRow
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.services.ai_runs import record_ai_run
from app.services.contracts import role_in_deal
from app.services.events import append_event
from app.services.evidence import (
    CitedSentence,
    EvidenceItem,
    EvidenceSet,
    build_evidence,
    check_citations,
)

logger = logging.getLogger(__name__)

FEATURE: Final = "evidence_pack"
PROMPT_VERSION: Final = "v1"
MAX_EVIDENCE_ITEMS: Final = 300
REF_PATTERN: Final = r"^[ECM][1-9][0-9]*$"
_INLINE_REF_PATTERN: Final = re.compile(
    r"\[\s*[ECML][1-9]\d*(?:\s*,\s*[ECML][1-9]\d*)*\s*\]|"
    r"\(\s*[ECML][1-9]\d*(?:\s*,\s*[ECML][1-9]\d*)*\s*\)"
)


def strip_inline_refs(text: str) -> str:
    """Remove inline citation references (e.g. [E1], (E1), (E1, E2)) and tidy whitespace."""
    cleaned = _INLINE_REF_PATTERN.sub("", text)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r" +", " ", cleaned)
    return cleaned.strip()


def _format_evidence_item(item: EvidenceItem) -> str:
    """Format an individual evidence item with UTC date for events."""
    if item.kind == "event" and item.occurred_at is not None:
        dt = (
            item.occurred_at.astimezone(UTC)
            if item.occurred_at.tzinfo is not None
            else item.occurred_at.replace(tzinfo=UTC)
        )
        return f"[{item.ref}] ({dt.date().isoformat()}) {item.text}"
    return f"[{item.ref}] {item.text}"


class CitedLine(BaseModel):
    """A claim sentence paired with evidence citations extracted from text."""

    text: str = Field(min_length=1, max_length=400)
    refs: list[Annotated[str, Field(pattern=REF_PATTERN)]] = Field(min_length=1, max_length=6)


class EvidencePackDraft(BaseModel):
    """Structured output schema for the AI evidence pack."""

    summary: list[CitedLine] = Field(min_length=1, max_length=5)
    timeline: list[CitedLine] = Field(min_length=1, max_length=30)
    open_questions: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode="after")
    def refs_exist(self, info: ValidationInfo) -> "EvidencePackDraft":
        """Validate that all cited references exist in the valid references set."""
        valid = (info.context or {}).get("valid_refs")
        if valid is not None:
            unknown = sorted(
                {r for line in self.summary + self.timeline for r in line.refs} - set(valid)
            )
            if unknown:
                raise ValueError(
                    f"unknown refs: {', '.join(unknown[:10])}; use only refs from <evidence>"
                )
        return self


def format_evidence(
    evidence: EvidenceSet,
    max_items: int = MAX_EVIDENCE_ITEMS,
    today: date | None = None,
) -> tuple[str, int, int]:
    """Format evidence items into XML-fenced text, applying item limit retrieval.

    Returns (fenced_text, items_sent, events_left_out).
    """
    cm_items = [item for item in evidence.items if item.kind != "event"]
    event_items = [item for item in evidence.items if item.kind == "event"]

    slots_for_events = max(0, max_items - len(cm_items))
    if len(event_items) > slots_for_events:
        events_left_out = len(event_items) - slots_for_events
        kept_events = event_items[events_left_out:]
    else:
        events_left_out = 0
        kept_events = event_items

    items_sent = len(kept_events) + len(cm_items)

    lines: list[str] = []
    if today is not None:
        lines.append(f"Today is {today.isoformat()}.")
    if events_left_out > 0:
        lines.append(f"[note] {events_left_out} older events are not shown.")
    for item in kept_events:
        lines.append(_format_evidence_item(item))
    for item in cm_items:
        lines.append(_format_evidence_item(item))

    if not lines:
        return "<evidence>\n</evidence>", 0, 0

    content = "\n".join(lines)
    neutralized = re.sub(r"</evidence>", "</evidence_>", content, flags=re.IGNORECASE)
    fenced_text = f"<evidence>\n{neutralized}\n</evidence>"
    return fenced_text, items_sent, events_left_out


def fence_focus(text: str) -> str:
    """Format dispute focus inside <untrusted_focus> tags, neutralising closing tags."""
    neutralized = re.sub(
        r"</untrusted_focus>", "</untrusted_focus_>", text.strip(), flags=re.IGNORECASE
    )
    return f"<untrusted_focus>\n{neutralized}\n</untrusted_focus>"


def create_evidence_pack(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    milestone_id: UUID | None = None,
    focus: str | None = None,
    today: date,
    max_input_chars: int = 60_000,
) -> AiDocumentRow:
    """Generate and persist an evidence pack document for a deal dispute."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    role_in_deal(session, deal, user_id)

    if milestone_id is not None:
        milestone = session.get(MilestoneRow, milestone_id)
        if milestone is None or milestone.deal_id != deal_id:
            raise LookupError(f"Milestone {milestone_id} not found")

    evidence = build_evidence(session, deal_id)
    fenced_evidence, items_sent, events_left_out = format_evidence(evidence, today=today)

    system_prompt = load_prompt("evidence_pack", PROMPT_VERSION)
    if focus and focus.strip():
        user_prompt = f"{fenced_evidence}\n\n{fence_focus(focus)}"
    else:
        user_prompt = fenced_evidence

    start_time = time.perf_counter()
    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=EvidencePackDraft,
            max_output_tokens=4000,
            max_input_chars=max_input_chars,
            validation_context={"valid_refs": evidence.refs},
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
        raise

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

    draft = result.value
    summary_sentences = [
        CitedSentence(text=line.text, refs=tuple(line.refs)) for line in draft.summary
    ]
    timeline_sentences = [
        CitedSentence(text=line.text, refs=tuple(line.refs)) for line in draft.timeline
    ]
    summary_kept, summary_dropped = check_citations(summary_sentences, evidence.refs)
    timeline_kept, timeline_dropped = check_citations(timeline_sentences, evidence.refs)
    all_dropped = summary_dropped + timeline_dropped

    content: dict[str, Any] = {
        "summary": [
            {"text": strip_inline_refs(s.text), "refs": list(s.refs)} for s in summary_kept
        ],
        "timeline": [
            {"text": strip_inline_refs(s.text), "refs": list(s.refs)} for s in timeline_kept
        ],
        "open_questions": list(draft.open_questions),
        "dropped": [{"text": s.text, "refs": list(s.refs)} for s in all_dropped],
        "items_sent": items_sent,
        "events_left_out": events_left_out,
    }

    doc = AiDocumentRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        kind=AiDocumentKind.EVIDENCE_PACK,
        status=AiDocumentStatus.DRAFT,
        content=content,
        chain_head_hash=evidence.chain_head_hash,
        ai_run_id=ai_run.id,
        created_by_id=user_id,
        sent_at=None,
    )
    session.add(doc)
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="evidence_pack_created",
        payload={
            "document_id": str(doc.id),
            "chain_head_hash": evidence.chain_head_hash,
        },
        actor_id=user_id,
    )

    logger.info(
        "Evidence pack %s created for deal %s by user %s (items_sent=%d, events_left_out=%d)",
        doc.id,
        deal_id,
        user_id,
        items_sent,
        events_left_out,
    )
    return doc
