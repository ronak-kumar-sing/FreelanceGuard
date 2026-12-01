"""Handover pack generation for FreelanceGuard deal succession."""

import dataclasses
import logging
import time
import uuid
from datetime import date
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.features.chat_import import redact_contacts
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
from app.db.models import AiDocumentRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.domain.agent_draft import DraftKind, DraftSource
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.deal import MilestoneStatus
from app.services.agent_drafts import create_draft
from app.services.ai_runs import record_ai_run
from app.services.contracts import AccessDenied, ContractError
from app.services.events import append_event
from app.services.evidence import CitedSentence, build_evidence, check_citations
from app.services.handover import (
    assert_no_private_details,
    build_handover_facts,
    format_handover_facts,
    name_parts,
    pseudonymise,
    role_labels,
)

logger = logging.getLogger(__name__)

FEATURE: Final = "handover_pack"
PROMPT_VERSION: Final = "v1"
MAX_OUTPUT_TOKENS: Final = 1500


class HandoverSummary(BaseModel):
    """Structured output schema for the AI handover pack summary."""

    lines: list[CitedLine] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def refs_exist(self, info: ValidationInfo) -> "HandoverSummary":
        """Validate that all cited references exist in the valid references set."""
        valid = (info.context or {}).get("valid_refs")
        if valid is not None:
            unknown = sorted({r for line in self.lines for r in line.refs} - set(valid))
            if unknown:
                raise ValueError(
                    f"unknown refs: {', '.join(unknown[:10])}; use only refs from <evidence>"
                )
        return self


def create_handover_pack(
    client: LLMClient,
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    today: date,
    max_input_chars: int = 60_000,
) -> AiDocumentRow:
    """Generate and persist a handover pack document for unfinished work in a deal."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    user = session.get(User, user_id)
    is_admin = user is not None and user.is_admin
    if user_id != deal.client_id and not is_admin:
        raise AccessDenied("Only the client can create a Handover Pack")

    if deal.locked_version_id is None:
        raise ContractError("There is no unfinished work to hand over")

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(session.execute(stmt).scalars().all())
    if not milestones:
        raise ContractError("There is no unfinished work to hand over")

    if all(m.status == MilestoneStatus.PAID for m in milestones):
        raise ContractError("There is no unfinished work to hand over")

    labels = role_labels(session, deal)

    evidence = build_evidence(session, deal_id)
    pseudonymised_items = tuple(
        dataclasses.replace(item, text=pseudonymise(item.text, labels)) for item in evidence.items
    )
    pseudonymised_evidence = dataclasses.replace(evidence, items=pseudonymised_items)
    fenced_evidence, items_sent, events_left_out = format_evidence(
        pseudonymised_evidence, today=today
    )

    facts = build_handover_facts(session, deal_id, labels=labels)
    facts_block = format_handover_facts(facts)

    system_prompt = load_prompt(FEATURE, PROMPT_VERSION)
    user_prompt = f"{facts_block}\n\n{fenced_evidence}"

    start_time = time.perf_counter()
    draft: HandoverSummary | None = None
    ai_run_id: UUID | None = None

    try:
        result = generate_structured(
            client,
            system=system_prompt,
            user=user_prompt,
            schema=HandoverSummary,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            max_input_chars=max_input_chars,
            validation_context={"valid_refs": evidence.refs},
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
            deal_id=deal_id,
            user_id=user_id,
        )
        ai_run_id = ai_run.id
        draft = result.value
    except LLMOutputInvalid as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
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
        ai_run_id = ai_run.id
    except LLMUnavailable as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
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
        ai_run_id = ai_run.id
    except LLMInputTooLong as err:
        ai_run = record_ai_run(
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
        ai_run_id = ai_run.id
    except LLMError as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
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
        ai_run_id = ai_run.id

    display_names: list[str] = list(labels.keys())
    client_user = session.get(User, deal.client_id)
    freelancer_user = session.get(User, deal.freelancer_id)
    if client_user and client_user.display_name:
        for part in name_parts(client_user.display_name):
            if part not in display_names:
                display_names.append(part)
    if freelancer_user and freelancer_user.display_name:
        for part in name_parts(freelancer_user.display_name):
            if part not in display_names:
                display_names.append(part)

    summary_removed_for_privacy = False
    if draft is not None:
        summary_sentences = [
            CitedSentence(text=line.text, refs=tuple(line.refs)) for line in draft.lines
        ]
        summary_kept, summary_dropped = check_citations(summary_sentences, evidence.refs)
        summary_content = [
            {"text": redact_contacts(strip_inline_refs(s.text)), "refs": list(s.refs)}
            for s in summary_kept
        ]
        dropped_content = [
            {"text": redact_contacts(s.text), "refs": list(s.refs)} for s in summary_dropped
        ]
        try:
            assert_no_private_details(
                {"summary": summary_content},
                display_names=display_names,
            )
            if dropped_content:
                assert_no_private_details(
                    {"dropped": dropped_content},
                    display_names=display_names,
                )
            summary_available = True
            summary_removed_for_privacy = False
        except ValueError:
            logger.warning(
                "Handover pack summary removed for privacy: deal_id=%s, ai_run_id=%s",
                deal_id,
                ai_run_id,
            )
            summary_content = []
            dropped_content = []
            summary_available = False
            summary_removed_for_privacy = True
    else:
        summary_content = []
        dropped_content = []
        summary_available = False
        summary_removed_for_privacy = False

    content: dict[str, Any] = {
        "agreed": facts.agreed,
        "delivered": facts.delivered,
        "left": facts.left,
        "files_shared": facts.files_shared,
        "files_withheld": facts.files_withheld,
        "links_shared": facts.links_shared,
        "held_total": facts.held_total,
        "currency": facts.currency,
        "summary": summary_content,
        "summary_available": summary_available,
        "summary_removed_for_privacy": summary_removed_for_privacy,
        "dropped": dropped_content,
        "note": (
            "Work from paid milestones may be shared with a replacement (clause 7). "
            "Unpaid work is shared only if the previous freelancer agrees or an admin decides."
        ),
    }

    assert_no_private_details(content, display_names=display_names)

    doc = AiDocumentRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=None,
        kind=AiDocumentKind.HANDOVER_PACK,
        status=AiDocumentStatus.DRAFT,
        content=content,
        chain_head_hash=evidence.chain_head_hash,
        ai_run_id=ai_run_id,
        created_by_id=user_id,
        sent_at=None,
    )
    session.add(doc)
    session.flush()

    create_draft(
        session,
        deal_id,
        kind=DraftKind.HANDOVER_PACK,
        for_user_id=deal.client_id,
        content={"document_id": doc.id, "to_user_id": None},
        source=DraftSource.AGENT,
        ai_run_id=ai_run_id,
    )

    files_withheld_total = sum(fw["file_count"] for fw in facts.files_withheld)
    append_event(
        session,
        deal_id=deal_id,
        event_type="handover_pack_created",
        payload={
            "document_id": str(doc.id),
            "files_shared": len(facts.files_shared),
            "files_withheld": files_withheld_total,
            "summary_available": summary_available,
        },
        actor_id=user_id,
    )

    logger.info(
        "Handover pack %s created for deal %s by user %s (summary_available=%s)",
        doc.id,
        deal_id,
        user_id,
        summary_available,
    )
    return doc
