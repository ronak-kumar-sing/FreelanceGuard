"""Service functions for agent drafts lifecycle and human-in-the-loop decisions."""

import logging
import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentDraftRow, MilestoneRow
from app.db.models import Deal as DealRow
from app.domain.agent_draft import (
    DraftKind,
    DraftSource,
    DraftStatus,
    validate_draft_content,
)
from app.domain.state_machine import Actor
from app.services.change_requests import create_change_request
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event

logger = logging.getLogger(__name__)


def create_draft(
    session: Session,
    deal_id: UUID,
    *,
    kind: DraftKind | str,
    for_user_id: UUID,
    content: dict[str, Any],
    source: DraftSource | str,
    milestone_id: UUID | None = None,
    ai_run_id: UUID | None = None,
) -> AgentDraftRow:
    """Create a new agent draft requiring human approval before action."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    if for_user_id not in (deal.client_id, deal.freelancer_id):
        raise AccessDenied("Only client or freelancer can have drafts created on their behalf")

    kind_enum = DraftKind(kind) if isinstance(kind, str) else kind
    source_enum = DraftSource(source) if isinstance(source, str) else source

    if "edited" in content:
        raise ValueError("Draft content must not set 'edited'; only a human edit sets it")

    validated = validate_draft_content(kind_enum, content)

    if kind_enum == DraftKind.REMINDER:
        to_user_id = validated.to_user_id
        other_member = deal.freelancer_id if for_user_id == deal.client_id else deal.client_id
        if to_user_id == for_user_id:
            raise ValueError("Cannot send a reminder to yourself")
        if to_user_id != other_member:
            raise ValueError("Reminder recipient must be the counterparty in the deal")

    if kind_enum == DraftKind.CHANGE_REQUEST:
        content_m_id = validated.milestone_id
        if milestone_id is not None and milestone_id != content_m_id:
            raise ValueError("milestone_id does not match content milestone_id")
        milestone_id = content_m_id

    if milestone_id is not None:
        m_stmt = select(MilestoneRow.id).where(
            MilestoneRow.id == milestone_id, MilestoneRow.deal_id == deal_id
        )
        if session.execute(m_stmt).scalar_one_or_none() is None:
            raise ValueError("The milestone is not part of this deal")

    clean_content = {k: str(v) if isinstance(v, UUID) else v for k, v in content.items()}

    draft = AgentDraftRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        kind=kind_enum,
        status=DraftStatus.PENDING,
        for_user_id=for_user_id,
        source=source_enum,
        content=clean_content,
        ai_run_id=ai_run_id,
        decided_at=None,
        decision_note=None,
        result_ref=None,
    )
    session.add(draft)
    session.flush()

    append_event(
        session,
        deal_id,
        "draft_created",
        {
            "draft_id": str(draft.id),
            "kind": kind_enum.value,
            "for_user_id": str(for_user_id),
            "source": source_enum.value,
        },
        actor_id=None,
    )
    return draft


def approve_draft(
    session: Session,
    deal_id: UUID,
    draft_id: UUID,
    *,
    user_id: UUID,
    edited_text: str | None = None,
    now: datetime,
) -> AgentDraftRow:
    """Approve a pending agent draft as the authorized user, executing its action."""
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal = session.execute(deal_stmt).scalar_one_or_none()
    if deal is None:
        raise LookupError("Deal not found")

    draft_stmt = (
        select(AgentDraftRow)
        .where(AgentDraftRow.id == draft_id, AgentDraftRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    draft = session.execute(draft_stmt).scalar_one_or_none()
    if draft is None:
        raise LookupError("Draft not found")

    if user_id != draft.for_user_id:
        role_name = "client" if draft.for_user_id == deal.client_id else "freelancer"
        raise AccessDenied(f"Only {role_name} can decide this draft")

    if draft.status != DraftStatus.PENDING:
        raise ContractError("This draft was already decided")

    content_to_validate = dict(draft.content)
    is_edited = False
    if edited_text is not None:
        if draft.kind not in (DraftKind.REMINDER, DraftKind.CHANGE_REQUEST):
            raise ValueError(f"Cannot edit text for draft kind: {draft.kind.value}")
        content_to_validate["text"] = edited_text
        is_edited = True

    validated = validate_draft_content(draft.kind, content_to_validate)

    final_content = dict(content_to_validate)
    if is_edited:
        final_content["text"] = validated.text
        final_content["edited"] = True

    result_ref: str
    if draft.kind == DraftKind.REMINDER:
        other_member = deal.freelancer_id if draft.for_user_id == deal.client_id else deal.client_id
        if validated.to_user_id != other_member:
            raise ValueError("Reminder recipient must be the counterparty in the deal")
        to_user_id = str(final_content["to_user_id"])
        text = final_content["text"]
        ev = append_event(
            session,
            deal_id,
            "reminder_sent",
            {
                "draft_id": str(draft.id),
                "to_user_id": to_user_id,
                "text": text,
            },
            actor_id=user_id,
        )
        result_ref = f"event:{ev.seq}"
    elif draft.kind == DraftKind.CHANGE_REQUEST:
        m_id = UUID(str(final_content["milestone_id"]))
        text = final_content["text"]
        cr = create_change_request(
            session,
            deal_id=deal_id,
            milestone_id=m_id,
            user_id=user_id,
            text=text,
            now=now,
        )
        result_ref = f"change_request:{cr.id}"
    elif draft.kind == DraftKind.HANDOVER_PACK:
        doc_id = str(final_content["document_id"])
        to_user_val = final_content.get("to_user_id")
        if not to_user_val:
            raise ContractError("This Handover Pack has no valid recipient")
        try:
            recipient_id = UUID(str(to_user_val))
        except (ValueError, TypeError):
            raise ContractError("This Handover Pack has no valid recipient") from None

        rescue_deal_stmt = select(DealRow).where(
            DealRow.rescued_from_deal_id == deal_id,
            DealRow.freelancer_id == recipient_id,
        )
        rescue_deal = session.execute(rescue_deal_stmt).scalars().first()
        if rescue_deal is None:
            raise ContractError("This Handover Pack has no valid recipient")

        to_user_id_str = str(recipient_id)
        ev = append_event(
            session,
            deal_id,
            "handover_pack_shared",
            {
                "draft_id": str(draft.id),
                "document_id": doc_id,
                "to_user_id": to_user_id_str,
            },
            actor_id=user_id,
        )
        result_ref = f"event:{ev.seq}"
    else:
        raise ValueError(f"Unsupported draft kind: {draft.kind}")

    draft.content = final_content
    draft.status = DraftStatus.APPROVED
    draft.decided_at = now
    draft.result_ref = result_ref
    session.flush()

    append_event(
        session,
        deal_id,
        "draft_approved",
        {
            "draft_id": str(draft.id),
            "kind": draft.kind.value,
            "edited": is_edited,
        },
        actor_id=user_id,
    )
    return draft


def reject_draft(
    session: Session,
    deal_id: UUID,
    draft_id: UUID,
    *,
    user_id: UUID,
    note: str | None = None,
    now: datetime,
) -> AgentDraftRow:
    """Reject a pending agent draft with an optional decision note."""
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal = session.execute(deal_stmt).scalar_one_or_none()
    if deal is None:
        raise LookupError("Deal not found")

    draft_stmt = (
        select(AgentDraftRow)
        .where(AgentDraftRow.id == draft_id, AgentDraftRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    draft = session.execute(draft_stmt).scalar_one_or_none()
    if draft is None:
        raise LookupError("Draft not found")

    if user_id != draft.for_user_id:
        role_name = "client" if draft.for_user_id == deal.client_id else "freelancer"
        raise AccessDenied(f"Only {role_name} can decide this draft")

    if draft.status != DraftStatus.PENDING:
        raise ContractError("This draft was already decided")

    if note is not None and len(note) > 500:
        raise ValueError("Decision note cannot exceed 500 characters")

    draft.status = DraftStatus.REJECTED
    draft.decided_at = now
    draft.decision_note = note
    session.flush()

    append_event(
        session,
        deal_id,
        "draft_rejected",
        {
            "draft_id": str(draft.id),
            "kind": draft.kind.value,
        },
        actor_id=user_id,
    )
    return draft


def list_drafts(
    session: Session,
    deal_id: UUID,
    *,
    user_id: UUID,
    status: DraftStatus | None = None,
) -> list[AgentDraftRow]:
    """List drafts visible to user for the deal, newest first."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    role = role_in_deal(session, deal, user_id)

    stmt = select(AgentDraftRow).where(AgentDraftRow.deal_id == deal_id)
    if role != Actor.ADMIN:
        stmt = stmt.where(AgentDraftRow.for_user_id == user_id)
    if status is not None:
        status_enum = DraftStatus(status) if isinstance(status, str) else status
        stmt = stmt.where(AgentDraftRow.status == status_enum)
    stmt = stmt.order_by(AgentDraftRow.created_at.desc())
    return list(session.execute(stmt).scalars().all())
