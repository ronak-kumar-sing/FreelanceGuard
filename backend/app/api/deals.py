"""Deal API endpoints for FreelanceGuard."""

import logging
from uuid import UUID

from fastapi import APIRouter, Request, status
from sqlalchemy import or_, select

from app.api.deps import CurrentUserId, DbSession, Now, VerifiedUserId
from app.db.models import Deal as DealRow
from app.db.models import DealVersion, EventRow
from app.domain.contract import deal_from_content
from app.domain.state_machine import Action
from app.schemas.api import (
    AcceptIn,
    ActionIn,
    BalancesOut,
    CreateDealIn,
    DealDetailOut,
    EventOut,
    TopUpIn,
    VersionOut,
)
from app.schemas.deal import ClauseOut, DealIn
from app.services.contracts import (
    ContractError,
    accept_version,
    create_deal,
    propose_version,
    role_in_deal,
)
from app.services.events import verify_deal_chain
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.timers import run_timers

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["deals"])


def _get_deal_or_404(session: DbSession, deal_id: UUID) -> DealRow:
    """Retrieve deal by ID or raise LookupError."""
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")
    return deal


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DealDetailOut)
def create_new_deal(
    body: CreateDealIn,
    session: DbSession,
    now: Now,
    current_user: VerifiedUserId,
    request: Request,
) -> DealDetailOut:
    """Create a new deal with the caller as client."""
    deal_row = create_deal(
        session=session,
        client_id=current_user,
        freelancer_id=body.freelancer_id,
        deal=body.to_domain(),
        now=now,
        clarity_required=request.app.state.settings.clarity_gate_required,
    )
    logger.info("Deal created: %s", deal_row.id)
    return DealDetailOut.from_deal(session, deal_row)


@router.get("", response_model=list[DealDetailOut])
def list_deals(
    session: DbSession,
    current_user: CurrentUserId,
) -> list[DealDetailOut]:
    """List all deals where caller is either client or freelancer."""
    stmt = (
        select(DealRow)
        .where(or_(DealRow.client_id == current_user, DealRow.freelancer_id == current_user))
        .order_by(DealRow.created_at.asc())
    )
    deals = session.execute(stmt).scalars().all()
    return [DealDetailOut.from_deal(session, deal) for deal in deals]


@router.get("/{deal_id}", response_model=DealDetailOut)
def get_deal(
    deal_id: UUID,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
) -> DealDetailOut:
    """Retrieve details of a deal by ID."""
    try:
        with session.begin_nested():
            run_timers(session, now=now, deal_id=deal_id)
    except Exception as exc:
        logger.warning("Timers check failed for deal %s: %s", deal_id, type(exc).__name__)
    deal = _get_deal_or_404(session, deal_id)
    role_in_deal(session, deal, current_user)
    return DealDetailOut.from_deal(session, deal)


@router.get("/{deal_id}/clauses", response_model=list[ClauseOut])
def get_deal_clauses(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[ClauseOut]:
    """Retrieve contract clauses for the latest version of a deal."""
    deal = _get_deal_or_404(session, deal_id)
    role_in_deal(session, deal, current_user)

    stmt = (
        select(DealVersion)
        .where(DealVersion.deal_id == deal_id)
        .order_by(DealVersion.number.desc())
        .limit(1)
    )
    latest_version = session.execute(stmt).scalar_one()
    contract_deal = deal_from_content(latest_version.content)
    return [ClauseOut.from_domain(clause) for clause in contract_deal.clauses()]


@router.post("/{deal_id}/versions", status_code=status.HTTP_201_CREATED, response_model=VersionOut)
def propose_new_version(
    deal_id: UUID,
    body: DealIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    request: Request,
) -> VersionOut:
    """Propose a new contract version for an existing draft deal."""
    version = propose_version(
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        deal=body.to_domain(),
        now=now,
        clarity_required=request.app.state.settings.clarity_gate_required,
    )
    logger.info("Version %s proposed for deal %s", version.number, deal_id)
    return VersionOut.from_row(version)


@router.post("/{deal_id}/versions/{number}/accept", response_model=DealDetailOut)
def accept_deal_version(
    deal_id: UUID,
    number: int,
    body: AcceptIn,
    session: DbSession,
    now: Now,
    current_user: VerifiedUserId,
) -> DealDetailOut:
    """Accept a proposed version of a deal."""
    accept_version(
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        number=number,
        content_hash=body.content_hash,
        now=now,
    )
    deal = _get_deal_or_404(session, deal_id)
    logger.info("Version %s accepted for deal %s", number, deal_id)
    return DealDetailOut.from_deal(session, deal)


@router.post("/{deal_id}/top-up", response_model=BalancesOut)
def top_up_deal(
    deal_id: UUID,
    body: TopUpIn,
    session: DbSession,
    current_user: CurrentUserId,
) -> BalancesOut:
    """Top up client wallet for a deal."""
    provider = SimulatedPaymentProvider()
    top_up(
        session=session,
        deal_id=deal_id,
        user_id=current_user,
        amount=body.amount,
        provider=provider,
    )
    deal = _get_deal_or_404(session, deal_id)
    logger.info("Deal %s topped up by %s", deal_id, body.amount)
    return BalancesOut.from_deal(session, deal).for_viewer(deal, current_user)


@router.post("/{deal_id}/milestones/{milestone_id}/actions", response_model=DealDetailOut)
def perform_milestone_action(
    deal_id: UUID,
    milestone_id: UUID,
    body: ActionIn,
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
) -> DealDetailOut:
    """Perform a state transition action on a milestone."""
    # "submit" must go through /submissions, which needs a note, link or file. A bare
    # submit would let the 7-day timer count from an older delivery and pay at once.
    if body.action is Action.SUBMIT:
        raise ContractError("Send your work as a submission with a note, a link or a file")
    perform_action(
        session=session,
        deal_id=deal_id,
        milestone_id=milestone_id,
        action=body.action,
        user_id=current_user,
        now=now,
    )
    deal = _get_deal_or_404(session, deal_id)
    logger.info("Milestone %s action %s performed on deal %s", milestone_id, body.action, deal_id)
    return DealDetailOut.from_deal(session, deal)


@router.get("/{deal_id}/balances", response_model=BalancesOut)
def get_deal_balances(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> BalancesOut:
    """Retrieve balances across wallets and escrow for a deal."""
    deal = _get_deal_or_404(session, deal_id)
    role_in_deal(session, deal, current_user)
    return BalancesOut.from_deal(session, deal).for_viewer(deal, current_user)


@router.get("/{deal_id}/events", response_model=list[EventOut])
def get_deal_events(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> list[EventOut]:
    """Retrieve audit events for a deal in sequential order."""
    deal = _get_deal_or_404(session, deal_id)
    role_in_deal(session, deal, current_user)

    stmt = select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.asc())
    events = session.execute(stmt).scalars().all()
    return [EventOut.from_row(event) for event in events]


@router.get("/{deal_id}/events/verify")
def verify_events(
    deal_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
) -> dict[str, bool]:
    """Verify cryptographic integrity of deal event chain."""
    deal = _get_deal_or_404(session, deal_id)
    role_in_deal(session, deal, current_user)
    verify_deal_chain(session, deal_id)
    return {"valid": True}
