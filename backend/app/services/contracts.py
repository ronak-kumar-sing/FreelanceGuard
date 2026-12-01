"""Contract lifecycle service for FreelanceGuard deals and versions."""

import uuid
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import DealVersion, MilestoneRow, User
from app.domain.contract import (
    PROPOSAL_EXPIRY_DAYS,
    contract_content,
    contract_hash,
    deal_from_content,
)
from app.domain.deal import Deal, DealStatus, MilestoneStatus
from app.domain.state_machine import Actor
from app.services.clarity import require_clarity
from app.services.events import append_event


class AccessDenied(PermissionError):
    """Raised when an unauthorized actor attempts an action on a deal."""


class ContractError(ValueError):
    """Raised when a contract state violation or proposal rule is breached."""


def role_in_deal(session: Session, deal: DealRow, user_id: UUID | None) -> Actor:
    """Determine the actor role of user_id in the given deal."""
    if user_id is None:
        return Actor.SYSTEM
    if user_id == deal.client_id:
        return Actor.CLIENT
    if user_id == deal.freelancer_id:
        return Actor.FREELANCER
    user = session.get(User, user_id)
    if user is not None and user.is_admin:
        return Actor.ADMIN
    raise AccessDenied("You are not part of this deal")


def create_deal(
    session: Session,
    client_id: UUID,
    freelancer_id: UUID,
    deal: Deal,
    now: datetime,
    clarity_required: bool = True,
) -> DealRow:
    """Create a new deal with version 1 proposed and accepted by the client."""
    if clarity_required:
        require_clarity(session, deal, client_id, now)

    if client_id == freelancer_id:
        raise ContractError("Client and freelancer must be different users")

    client = session.get(User, client_id)
    freelancer = session.get(User, freelancer_id)
    if client is None or freelancer is None:
        raise LookupError("User not found")

    deal_row = DealRow(
        id=uuid.uuid4(),
        client_id=client_id,
        freelancer_id=freelancer_id,
        title=deal.title,
        country=deal.country,
        currency=deal.currency,
        status=DealStatus.DRAFT,
        created_at=now,
    )
    session.add(deal_row)
    session.flush()

    content = contract_content(deal)
    content_h = contract_hash(deal)
    version_1 = DealVersion(
        id=uuid.uuid4(),
        deal_id=deal_row.id,
        number=1,
        content=content,
        content_hash=content_h,
        proposed_by_id=client_id,
        proposed_at=now,
        client_accepted_at=now,
        freelancer_accepted_at=None,
    )
    session.add(version_1)
    session.flush()

    append_event(
        session,
        deal_row.id,
        "deal_created",
        {
            "title": deal.title,
            "client_id": str(client_id),
            "freelancer_id": str(freelancer_id),
        },
        actor_id=client_id,
    )
    append_event(
        session,
        deal_row.id,
        "version_proposed",
        {
            "number": 1,
            "content_hash": content_h,
            "proposed_by": str(client_id),
        },
        actor_id=client_id,
    )
    return deal_row


def propose_version(
    session: Session,
    deal_id: UUID,
    user_id: UUID,
    deal: Deal,
    now: datetime,
    clarity_required: bool = True,
) -> DealVersion:
    """Propose a new contract version for an existing draft deal."""
    if clarity_required:
        require_clarity(session, deal, user_id, now)

    stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    actor = role_in_deal(session, deal_row, user_id)
    if actor not in (Actor.CLIENT, Actor.FREELANCER):
        raise ContractError("Only the client or the freelancer can do this")

    if deal_row.status != DealStatus.DRAFT:
        raise ContractError("Deal is locked: the contract cannot change")

    if deal.country != deal_row.country or deal.currency != deal_row.currency:
        raise ContractError("Country and currency cannot change in a new version")

    latest_stmt = (
        select(DealVersion)
        .where(DealVersion.deal_id == deal_id)
        .order_by(DealVersion.number.desc())
        .limit(1)
    )
    latest_version = session.execute(latest_stmt).scalar_one()
    new_number = latest_version.number + 1

    content = contract_content(deal)
    content_h = contract_hash(deal)

    client_accepted = now if actor == Actor.CLIENT else None
    freelancer_accepted = now if actor == Actor.FREELANCER else None

    version = DealVersion(
        id=uuid.uuid4(),
        deal_id=deal_row.id,
        number=new_number,
        content=content,
        content_hash=content_h,
        proposed_by_id=user_id,
        proposed_at=now,
        client_accepted_at=client_accepted,
        freelancer_accepted_at=freelancer_accepted,
    )
    session.add(version)
    session.flush()

    append_event(
        session,
        deal_row.id,
        "version_proposed",
        {
            "number": new_number,
            "content_hash": content_h,
            "proposed_by": str(user_id),
        },
        actor_id=user_id,
    )
    return version


def accept_version(
    session: Session,
    deal_id: UUID,
    user_id: UUID,
    number: int,
    content_hash: str,
    now: datetime,
) -> DealVersion:
    """Accept the latest contract proposal, locking the deal if mutually agreed."""
    stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    actor = role_in_deal(session, deal_row, user_id)
    if actor not in (Actor.CLIENT, Actor.FREELANCER):
        raise ContractError("Only the client or the freelancer can do this")

    if deal_row.status != DealStatus.DRAFT:
        raise ContractError("Deal is locked: the contract cannot change")

    latest_stmt = (
        select(DealVersion)
        .where(DealVersion.deal_id == deal_id)
        .order_by(DealVersion.number.desc())
        .limit(1)
    )
    latest_version = session.execute(latest_stmt).scalar_one()

    if number != latest_version.number:
        raise ContractError("Only the latest version can be accepted")

    if content_hash != latest_version.content_hash:
        raise ContractError("This version changed: read it again before accepting")

    if now > latest_version.proposed_at + timedelta(days=PROPOSAL_EXPIRY_DAYS):
        raise ContractError("This proposal expired: propose a new version")

    if actor == Actor.CLIENT:
        if latest_version.client_accepted_at is not None:
            raise ContractError("You already accepted this version")
        latest_version.client_accepted_at = now
    elif actor == Actor.FREELANCER:
        if latest_version.freelancer_accepted_at is not None:
            raise ContractError("You already accepted this version")
        latest_version.freelancer_accepted_at = now
    session.flush()

    append_event(
        session,
        deal_row.id,
        "version_accepted",
        {
            "number": latest_version.number,
            "content_hash": latest_version.content_hash,
        },
        actor_id=user_id,
    )

    if (
        latest_version.client_accepted_at is not None
        and latest_version.freelancer_accepted_at is not None
    ):
        deal_row.status = DealStatus.LOCKED
        deal_row.locked_version_id = latest_version.id

        locked_deal = deal_from_content(latest_version.content)
        for position, m in enumerate(locked_deal.milestones, start=1):
            m_row = MilestoneRow(
                id=uuid.uuid4(),
                deal_id=deal_row.id,
                position=position,
                title=m.title,
                done_when=list(m.done_when),
                price_amount=m.price.amount,
                due_date=m.due_date,
                status=MilestoneStatus.DRAFT,
                revisions_used=0,
                has_submission=False,
            )
            session.add(m_row)
        session.flush()

        append_event(
            session,
            deal_row.id,
            "contract_locked",
            {
                "number": latest_version.number,
                "content_hash": latest_version.content_hash,
            },
            actor_id=user_id,
        )

        if deal_row.rescued_from_deal_id is not None:
            from app.services.rescue_confirm import transfer_on_lock

            transfer_on_lock(session, deal_row, now)

    return latest_version
