"""Breach notice generation for FreelanceGuard abandonment disputes."""

import logging
import re
import time
from datetime import datetime
from typing import Any, Final
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy.orm import Session

from app.ai.features.evidence_pack import CitedLine, format_evidence, strip_inline_refs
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
from app.domain.state_machine import Actor
from app.services.ai_runs import record_ai_run
from app.services.breach import (
    detect_abandonment,
    format_facts,
    remedies,
)
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event
from app.services.evidence import CitedSentence, build_evidence, check_citations

logger = logging.getLogger(__name__)

FEATURE: Final = "breach_notice"
PROMPT_VERSION: Final = "v2"

_BRACKET_REF_RE: Final = re.compile(r"\[[A-Z]\d+\]")
_PLACEHOLDER_RE: Final = re.compile(r"\[[A-Za-z][A-Za-z _-]{1,30}\]")
_AUTOMATIC_RE: Final = re.compile(
    r"\b(automatic(ally)?|already)\b.{0,40}\b"
    r"(appl(y|ied|ies)|refund(ed)?|paid|transferr?ed|enforced)\b",
    re.IGNORECASE,
)


class BreachNoticeDraft(BaseModel):
    """Structured output schema for the AI breach notice."""

    subject: str = Field(min_length=1, max_length=120)
    paragraphs: list[CitedLine] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def validate_citations(self, info: ValidationInfo) -> "BreachNoticeDraft":
        """Validate citations and reject placeholders or automatic-remedy claims."""
        context = info.context or {}
        valid = context.get("valid_refs")
        if valid is not None:
            unknown = sorted({r for line in self.paragraphs for r in line.refs} - set(valid))
            if unknown:
                raise ValueError(
                    f"unknown refs: {', '.join(unknown[:10])}; use only refs from <evidence>"
                )

        required_ref = context.get("required_ref")
        if required_ref is not None:
            all_refs = {r for line in self.paragraphs for r in line.refs}
            if required_ref not in all_refs:
                raise ValueError("the notice must cite clause 6 [C6]")

        for idx, line in enumerate(self.paragraphs, start=1):
            for match in _PLACEHOLDER_RE.finditer(line.text):
                if not _BRACKET_REF_RE.fullmatch(match.group(0)):
                    raise ValueError(
                        f"paragraph {idx} must not contain bracketed placeholders; "
                        "write the real values from <facts>"
                    )
            if _AUTOMATIC_RE.search(line.text):
                raise ValueError(
                    f"paragraph {idx} must not say a remedy, refund, payment or penalty "
                    "happens automatically or has already happened"
                )

        return self


def create_breach_notice(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    *,
    user_id: UUID,
    now: datetime,
    max_input_chars: int = 60_000,
) -> AiDocumentRow:
    """Generate and persist a draft breach notice document for an abandoned milestone."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    role = role_in_deal(session, deal, user_id)
    if role is not Actor.CLIENT:
        raise AccessDenied("Only the client can start a Breach Notice")

    milestone = session.get(MilestoneRow, milestone_id)
    if milestone is None or milestone.deal_id != deal_id:
        raise LookupError(f"Milestone {milestone_id} not found")

    facts = detect_abandonment(session, deal_id, milestone_id, now)
    if facts is None:
        raise ContractError("Clause 6 is not triggered for this milestone")

    notice_remedies = remedies(facts)

    today = now.date()
    evidence = build_evidence(session, deal_id)
    fenced_evidence, items_sent, events_left_out = format_evidence(evidence, today=today)
    facts_text = format_facts(facts)

    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    user_prompt = f"{facts_text}\n\n{fenced_evidence}"

    start_time = time.perf_counter()

    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=BreachNoticeDraft,
            max_output_tokens=4000,
            max_input_chars=max_input_chars,
            validation_context={
                "valid_refs": evidence.refs,
                "required_ref": "C6",
            },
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
    paragraph_sentences = [
        CitedSentence(text=line.text, refs=tuple(line.refs)) for line in draft.paragraphs
    ]
    kept, dropped = check_citations(paragraph_sentences, evidence.refs)

    facts_dict: dict[str, Any] = {
        "milestone_id": str(facts.milestone_id),
        "position": facts.position,
        "title": facts.title,
        "due_date": facts.due_date.isoformat(),
        "grace_days": facts.grace_days,
        "days_overdue": facts.days_overdue,
        "last_freelancer_ref": facts.last_freelancer_ref,
        "last_freelancer_activity_on": (
            facts.last_freelancer_activity_on.isoformat()
            if facts.last_freelancer_activity_on is not None
            else None
        ),
        "has_submission": facts.has_submission,
    }

    content: dict[str, Any] = {
        "subject": draft.subject,
        "paragraphs": [{"text": strip_inline_refs(s.text), "refs": list(s.refs)} for s in kept],
        "remedies": notice_remedies,
        "facts": facts_dict,
        "dropped": [{"text": s.text, "refs": list(s.refs)} for s in dropped],
    }

    doc = AiDocumentRow(
        id=uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        kind=AiDocumentKind.BREACH_NOTICE,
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
        event_type="breach_notice_drafted",
        payload={
            "document_id": str(doc.id),
            "milestone_id": str(milestone_id),
            "chain_head_hash": evidence.chain_head_hash,
        },
        actor_id=user_id,
    )

    logger.info(
        "Breach notice %s created for deal %s milestone %s by user %s",
        doc.id,
        deal_id,
        milestone_id,
        user_id,
    )
    return doc
