"""Breach detection, statutory remedies, and document dispatch for FreelanceGuard."""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AiDocumentRow, DealVersion, EventRow, MilestoneRow
from app.db.models import Deal as DealRow
from app.domain.ai_document import AiDocumentKind, AiDocumentStatus
from app.domain.contract import deal_from_content
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.state_machine import Actor
from app.services.contracts import AccessDenied, ContractError, role_in_deal
from app.services.events import append_event

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AbandonmentFacts:
    """Facts establishing abandonment under Clause 6 computed by code."""

    milestone_id: UUID
    position: int
    title: str
    due_date: date
    grace_days: int
    days_overdue: int
    last_freelancer_ref: str | None
    has_submission: bool
    last_freelancer_activity_on: date | None = None


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware."""
    return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def detect_abandonment(
    session: Session,
    deal_id: UUID | str,
    milestone_id: UUID | str,
    now: datetime,
) -> AbandonmentFacts | None:
    """Detect whether Clause 6 abandonment is triggered for a milestone.

    Triggered only if ALL hold:
    1. Deal is locked and milestone is funded or revision.
    2. now.date() >= start + abandonment_grace_days (grace from locked terms), where
       start is the due date, or the day of the last "extend" if that is later.
    3. No event with actor_id == freelancer_id and created_at on or after start
       (00:00 UTC of that day).
    """
    if isinstance(deal_id, str):
        deal_id = UUID(deal_id)
    if isinstance(milestone_id, str):
        milestone_id = UUID(milestone_id)

    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    milestone = session.get(MilestoneRow, milestone_id)
    if milestone is None or milestone.deal_id != deal_id:
        raise LookupError(f"Milestone {milestone_id} not found")

    if deal.status != DealStatus.LOCKED:
        return None

    if milestone.status not in (MilestoneStatus.FUNDED, MilestoneStatus.REVISION):
        return None

    if deal.locked_version_id is None:
        return None

    locked_version = session.get(DealVersion, deal.locked_version_id)
    if locked_version is None:
        return None

    contract_deal = deal_from_content(locked_version.content)
    grace_days = contract_deal.terms.abandonment_grace_days

    event_stmt = select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.asc())
    events = list(session.execute(event_stmt).scalars().all())

    # The wait starts at the due date, or later at the client's last "extend" (D29).
    due_date = milestone.due_date
    wait_from = max(
        [due_date]
        + [
            _as_utc(ev.created_at).date()
            for ev in events
            if ev.event_type == "milestone_extend"
            and ev.payload.get("milestone_id") == str(milestone.id)
        ]
    )
    if now.date() < wait_from + timedelta(days=grace_days):
        return None

    wait_start = datetime(wait_from.year, wait_from.month, wait_from.day, tzinfo=UTC)

    last_freelancer_ref: str | None = None
    last_freelancer_activity_on: date | None = None
    for ev in events:
        if ev.actor_id == deal.freelancer_id:
            ev_dt = _as_utc(ev.created_at)
            if ev_dt >= wait_start:
                return None
            last_freelancer_ref = f"E{ev.seq}"
            last_freelancer_activity_on = ev_dt.date()

    days_overdue = (now.date() - due_date).days

    return AbandonmentFacts(
        milestone_id=milestone.id,
        position=milestone.position,
        title=milestone.title,
        due_date=due_date,
        grace_days=grace_days,
        days_overdue=days_overdue,
        last_freelancer_ref=last_freelancer_ref,
        has_submission=milestone.has_submission,
        last_freelancer_activity_on=last_freelancer_activity_on,
    )


def remedies(facts: AbandonmentFacts) -> list[str]:
    """Return contract remedies under Clause 6 determined by code."""
    if facts.has_submission:
        third = (
            "Open a dispute. Because work was submitted, a refund needs the "
            "freelancer's agreement or an admin decision."
        )
    else:
        third = "Cancel this milestone and get the held money back."

    return [
        "Extend the due date through a new accepted contract version.",
        "Find a replacement freelancer through AI Rescue.",
        third,
    ]


def format_facts(facts: AbandonmentFacts) -> str:
    """Format abandonment facts into plain text enclosed in <facts> tags."""
    if facts.last_freelancer_ref and facts.last_freelancer_activity_on:
        iso_date = facts.last_freelancer_activity_on.isoformat()
        last_act = f"{facts.last_freelancer_ref} on {iso_date}"
    elif facts.last_freelancer_ref:
        last_act = facts.last_freelancer_ref
    else:
        last_act = "none since the deal started"
    submitted = "yes" if facts.has_submission else "no"
    lines = [
        f"Milestone {facts.position}: {facts.title}",
        f"Due date: {facts.due_date.isoformat()}",
        f"Grace period: {facts.grace_days} days",
        f"Days overdue: {facts.days_overdue}",
        f"Last freelancer activity: {last_act}",
        f"Work submitted: {submitted}",
    ]
    content = "\n".join(lines)
    neutralized = re.sub(r"</facts>", "</facts_>", content, flags=re.IGNORECASE)
    return f"<facts>\n{neutralized}\n</facts>"


def send_document(
    session: Session,
    deal_id: UUID | str,
    document_id: UUID | str,
    user_id: UUID,
    now: datetime,
) -> AiDocumentRow:
    """Mark a draft breach notice as sent by the deal client."""
    if isinstance(deal_id, str):
        deal_id = UUID(deal_id)
    if isinstance(document_id, str):
        document_id = UUID(document_id)

    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal = session.execute(deal_stmt).scalar_one_or_none()
    if deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    role = role_in_deal(session, deal, user_id)
    if role is not Actor.CLIENT:
        raise AccessDenied("Only the client can send a Breach Notice")

    doc_stmt = (
        select(AiDocumentRow)
        .where(AiDocumentRow.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    doc = session.execute(doc_stmt).scalar_one_or_none()
    if doc is None or doc.deal_id != deal_id:
        raise LookupError(f"Document {document_id} not found")

    if doc.kind != AiDocumentKind.BREACH_NOTICE:
        raise ContractError("Only a Breach Notice can be sent")

    if doc.status != AiDocumentStatus.DRAFT:
        raise ContractError("Document is not in draft status")

    doc.status = AiDocumentStatus.SENT
    doc.sent_at = now
    session.flush()

    append_event(
        session,
        deal_id=deal_id,
        event_type="breach_notice_sent",
        payload={"document_id": str(doc.id)},
        actor_id=user_id,
    )

    logger.info(
        "Breach notice %s sent for deal %s by client %s",
        doc.id,
        deal_id,
        user_id,
    )
    return doc
