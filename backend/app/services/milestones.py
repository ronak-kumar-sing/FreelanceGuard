"""Milestone execution and lifecycle service for FreelanceGuard deals."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import DealVersion, MilestoneRow
from app.domain import ledger
from app.domain.contract import deal_from_content
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.ledger import InsufficientFundsError
from app.domain.money import Money
from app.domain.state_machine import Action, Actor, MilestoneContext, next_status
from app.services.contracts import AccessDenied, role_in_deal
from app.services.events import append_event
from app.services.ledger_service import post_transaction
from app.services.payments import PaymentProvider


def top_up(
    session: Session,
    deal_id: UUID,
    user_id: UUID,
    amount: int,
    provider: PaymentProvider,
) -> UUID:
    """Top up a client wallet for a deal in the deal's currency."""
    stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    role = role_in_deal(session, deal_row, user_id)
    if role is not Actor.CLIENT:
        raise AccessDenied("Only the client can top up")

    money = Money(amount, deal_row.currency)
    tx_id = provider.top_up(session, deal_id, deal_row.client_id, money)

    append_event(
        session,
        deal_id,
        "wallet_topped_up",
        {
            "amount": amount,
            "currency": deal_row.currency.value,
            "ledger_transaction_id": str(tx_id),
        },
        actor_id=user_id,
    )
    return tx_id


def perform_action(
    session: Session,
    deal_id: UUID,
    milestone_id: UUID,
    action: Action,
    user_id: UUID | None,
    now: datetime,
) -> MilestoneRow:
    """Perform a state transition action on a milestone and apply ledger side effects."""
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    deal_row = session.execute(deal_stmt).scalar_one_or_none()
    if deal_row is None:
        raise LookupError("Deal not found")

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.id == milestone_id, MilestoneRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    milestone_row = session.execute(m_stmt).scalar_one_or_none()
    if milestone_row is None:
        raise LookupError("Milestone not found")

    actor = role_in_deal(session, deal_row, user_id)

    if deal_row.locked_version_id is None:
        raise LookupError("Locked contract version not found")
    locked_version = session.get(DealVersion, deal_row.locked_version_id)
    if locked_version is None:
        raise LookupError("Locked contract version not found")
    revisions_allowed = deal_from_content(locked_version.content).terms.revisions_per_milestone

    context = MilestoneContext(
        status=milestone_row.status,
        contract_locked=(deal_row.status == DealStatus.LOCKED),
        revisions_used=milestone_row.revisions_used,
        revisions_allowed=revisions_allowed,
        has_submission=milestone_row.has_submission,
    )

    from_status = milestone_row.status
    to_status = next_status(context, action, actor)

    tx_id: UUID | None = None
    money = Money(milestone_row.price_amount, deal_row.currency)

    match action:
        case Action.FUND:
            tx = ledger.fund(deal_row.client_id, milestone_row.id, money)
            try:
                tx_id = post_transaction(session, deal_id, tx)
            except InsufficientFundsError:
                raise InsufficientFundsError(
                    f"Not enough {deal_row.currency.value} in your wallet. "
                    "Add money first, then fund this milestone."
                ) from None
        case Action.APPROVE | Action.AUTO_RELEASE | Action.RESOLVE_PAY:
            tx = ledger.release(milestone_row.id, deal_row.freelancer_id, money)
            tx_id = post_transaction(session, deal_id, tx)
        case Action.RESOLVE_REFUND | Action.CANCEL_REFUND:
            tx = ledger.refund(milestone_row.id, deal_row.client_id, money)
            tx_id = post_transaction(session, deal_id, tx)
        case _:
            pass

    milestone_row.status = to_status
    if action is Action.SUBMIT:
        milestone_row.has_submission = True
    elif action is Action.REQUEST_REVISION:
        milestone_row.revisions_used += 1
    elif action is Action.MARK_GHOSTED:
        milestone_row.ghosted_at = now
    session.flush()

    event_payload: dict[str, object] = {
        "milestone_id": str(milestone_row.id),
        "position": milestone_row.position,
        "from_status": from_status.value,
        "to_status": to_status.value,
    }
    if tx_id is not None:
        event_payload["ledger_transaction_id"] = str(tx_id)

    append_event(
        session,
        deal_id,
        f"milestone_{action.value}",
        event_payload,
        actor_id=user_id,
    )

    all_milestones_stmt = select(MilestoneRow).where(MilestoneRow.deal_id == deal_id)
    all_milestones = session.execute(all_milestones_stmt).scalars().all()
    if all(m.status in (MilestoneStatus.PAID, MilestoneStatus.REFUNDED) for m in all_milestones):
        deal_row.status = DealStatus.COMPLETED
        session.flush()
        append_event(
            session,
            deal_id,
            "deal_completed",
            {},
            actor_id=user_id,
        )

    return milestone_row
