"""Change request management service for live FreelanceGuard contracts."""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChangeRequestRow, MilestoneRow
from app.db.models import Deal as DealRow
from app.domain.change_request import ChangeLabel, ChangeRequestStatus
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.state_machine import Action, Actor
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event
from app.services.milestones import perform_action


def create_change_request(
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    user_id: UUID,
    text: str,
    now: datetime,
) -> ChangeRequestRow:
    """Create a new change request for a milestone on a locked deal."""
    clean_text = text.strip()
    if not (1 <= len(clean_text) <= 2000):
        raise ValueError("Change request text must be between 1 and 2000 characters")

    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(deal_stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    role = role_in_deal(session, deal_row, user_id)
    if role not in (Actor.CLIENT, Actor.FREELANCER):
        raise AccessDenied("Only the client or the freelancer can request changes")

    if deal_row.status != DealStatus.LOCKED:
        raise ContractError("Changes can be requested only on a locked contract")

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.id == milestone_id, MilestoneRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    milestone_row = session.execute(m_stmt).scalar_one_or_none()
    if milestone_row is None:
        raise LookupError("Milestone not found")

    if milestone_row.status in (MilestoneStatus.PAID, MilestoneStatus.REFUNDED):
        raise ContractError("This milestone is finished")

    cr_row = ChangeRequestRow(
        id=uuid.uuid4(),
        deal_id=deal_id,
        milestone_id=milestone_id,
        requested_by_id=user_id,
        text=clean_text,
        status=ChangeRequestStatus.PENDING,
        created_at=now,
    )
    session.add(cr_row)
    session.flush()

    append_event(
        session,
        deal_id,
        "change_requested",
        {
            "change_request_id": str(cr_row.id),
            "milestone_id": str(milestone_id),
        },
        actor_id=user_id,
    )
    return cr_row


def record_ai_label(
    session: Session,
    change_request_id: UUID,
    label: ChangeLabel | str,
    reason: str | None,
    confidence: int | None,
    ai_run_id: UUID | None,
) -> ChangeRequestRow:
    """Record an AI classification label and confidence for a pending change request."""
    cr_init_stmt = select(ChangeRequestRow).where(ChangeRequestRow.id == change_request_id)
    cr_init = session.execute(cr_init_stmt).scalar_one_or_none()
    if cr_init is None:
        raise LookupError("Change request not found")

    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == cr_init.deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(deal_stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    cr_stmt = (
        select(ChangeRequestRow)
        .where(ChangeRequestRow.id == change_request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    change_request = session.execute(cr_stmt).scalar_one_or_none()
    if change_request is None:
        raise LookupError("Change request not found")

    if change_request.status != ChangeRequestStatus.PENDING:
        raise ContractError("This change request is already decided")

    label_enum = ChangeLabel(label) if isinstance(label, str) else label

    change_request.ai_label = label_enum
    change_request.ai_reason = reason
    change_request.ai_confidence = confidence
    change_request.ai_run_id = ai_run_id
    session.flush()

    append_event(
        session,
        change_request.deal_id,
        "change_labelled",
        {
            "change_request_id": str(change_request.id),
            "label": label_enum.value,
            "confidence": confidence,
        },
        actor_id=None,
    )
    return change_request


def decide_change_request(
    session: Session,
    change_request_id: UUID,
    user_id: UUID,
    decision: ChangeRequestStatus | str,
    now: datetime,
) -> ChangeRequestRow:
    """Decide on a pending change request by the counterparty."""
    decision_enum = ChangeRequestStatus(decision) if isinstance(decision, str) else decision

    if decision_enum not in (
        ChangeRequestStatus.ACCEPTED_REVISION,
        ChangeRequestStatus.ACCEPTED_NEW_WORK,
        ChangeRequestStatus.REJECTED,
    ):
        raise ValueError(f"Invalid decision: {decision}")

    cr_init_stmt = select(ChangeRequestRow).where(ChangeRequestRow.id == change_request_id)
    cr_init = session.execute(cr_init_stmt).scalar_one_or_none()
    if cr_init is None:
        raise LookupError("Change request not found")

    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == cr_init.deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(deal_stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    cr_stmt = (
        select(ChangeRequestRow)
        .where(ChangeRequestRow.id == change_request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    change_request = session.execute(cr_stmt).scalar_one_or_none()
    if change_request is None:
        raise LookupError("Change request not found")

    if change_request.status != ChangeRequestStatus.PENDING:
        raise ContractError("This change request is already decided")

    role = role_in_deal(session, deal_row, user_id)
    if role not in (Actor.CLIENT, Actor.FREELANCER) or user_id == change_request.requested_by_id:
        raise AccessDenied("The other side decides this change request")

    if decision_enum == ChangeRequestStatus.ACCEPTED_REVISION:
        perform_action(
            session,
            change_request.deal_id,
            change_request.milestone_id,
            Action.REQUEST_REVISION,
            deal_row.client_id,
            now,
        )

    change_request.status = decision_enum
    change_request.decided_by_id = user_id
    change_request.decided_at = now
    session.flush()

    append_event(
        session,
        change_request.deal_id,
        "change_decided",
        {
            "change_request_id": str(change_request.id),
            "decision": decision_enum.value,
        },
        actor_id=user_id,
    )
    return change_request
