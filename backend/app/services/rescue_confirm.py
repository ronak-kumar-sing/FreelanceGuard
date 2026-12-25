"""Rescue confirm service for FreelanceGuard replacement contracts and money transfer."""

import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.features.handover_pack import create_handover_pack
from app.ai.llm_client import LLMClient, LLMUnavailable, RawCompletion
from app.db.models import (
    AgentDraftRow,
    AiDocumentRow,
    DealVersion,
    EventRow,
    FreelancerProfileRow,
    MilestoneRow,
    RescueInviteRow,
    RescueRequestRow,
)
from app.db.models import (
    Deal as DealRow,
)
from app.domain import ledger
from app.domain.agent_draft import DraftKind, DraftStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import deal_from_content
from app.domain.deal import Deal, DealStatus, Milestone, MilestoneStatus
from app.domain.ledger import AccountKind, AccountRef
from app.domain.money import Money
from app.domain.rescue import InviteStatus, RescueStatus
from app.domain.state_machine import (
    Action,
    Actor,
    MilestoneContext,
    TransitionError,
    next_status,
)
from app.services.contracts import AccessDenied, ContractError, create_deal, role_in_deal
from app.services.events import append_event
from app.services.ledger_service import account_balance, post_transaction
from app.services.milestones import perform_action
from app.services.rescue import build_role

logger = logging.getLogger(__name__)


class _FallbackLLMClient:
    """Fallback LLM client raising LLMUnavailable to allow pack creation without summary."""

    provider: str = "fallback"
    model: str = "fallback"

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        raise LLMUnavailable("No LLM client configured for handover pack fallback")

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[Any],
        tools: Sequence[Any],
        max_output_tokens: int,
    ) -> Any:
        raise LLMUnavailable("No LLM client configured for handover pack fallback")


def confirm_rescue(
    session: Session,
    deal_id: UUID,
    rescue_id: UUID,
    *,
    user_id: UUID,
    invite_id: UUID,
    now: datetime,
    llm: LLMClient | None = None,
) -> RescueRequestRow:
    """Confirm a matched rescue by selecting an accepted candidate and creating a new deal."""
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    old_deal = session.execute(deal_stmt).scalar_one_or_none()
    if old_deal is None:
        raise LookupError(f"Deal {deal_id} not found")

    rescue_stmt = (
        select(RescueRequestRow)
        .where(RescueRequestRow.id == rescue_id, RescueRequestRow.deal_id == deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    rescue = session.execute(rescue_stmt).scalar_one_or_none()
    if rescue is None:
        raise LookupError(f"Rescue request {rescue_id} not found")

    # 1. Checks: only old deal's client
    if user_id != old_deal.client_id:
        raise AccessDenied("Only the client can confirm a rescue")

    # 2. Rescue is matched
    if rescue.status != RescueStatus.MATCHED:
        raise ContractError("Rescue request must be in matched status to confirm")

    # 3. Invite belongs to this rescue and is accepted (locked with_for_update)
    inv_stmt = (
        select(RescueInviteRow)
        .where(RescueInviteRow.id == invite_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    invite = session.execute(inv_stmt).scalar_one_or_none()
    if invite is None:
        raise LookupError("Invite not found")
    if invite.rescue_id != rescue.id or invite.deal_id != deal_id:
        raise ContractError("Invite does not belong to this rescue")
    if invite.status != InviteStatus.ACCEPTED:
        raise ContractError("Invite must be accepted to confirm")

    # 4. Freelancer profile still open_to_rescue
    profile = session.get(FreelancerProfileRow, invite.freelancer_id)
    if profile is None or not profile.open_to_rescue:
        raise ContractError("Freelancer is no longer open to rescue")

    # 5. No milestone is disputed
    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    old_milestones = list(session.execute(stmt).scalars().all())
    if any(m.status == MilestoneStatus.DISPUTED for m in old_milestones):
        raise ContractError("A dispute is open on the deal")

    # 6. Re-run build_role and check movable count
    today_date = now.date()
    role = build_role(session, deal_id, today=now)
    if role.get("movable_count", 0) < 1:
        unfinished = [
            m
            for m in old_milestones
            if m.status
            not in (MilestoneStatus.PAID, MilestoneStatus.REFUNDED, MilestoneStatus.TRANSFERRED)
        ]
        if any(m.has_submission for m in unfinished):
            raise ContractError(
                "Nothing can move yet: unpaid submitted work needs a dispute decision first"
            )
        raise ContractError("Nothing can move yet: no milestones are movable")

    # 7. Take movable milestones. Funded clause-6 milestones are marked ghosted first.
    movable_positions = {m["position"] for m in role.get("milestones", []) if m.get("movable")}
    movable_milestones = [m for m in old_milestones if m.position in movable_positions]
    movable_milestones.sort(key=lambda m: m.position)

    for m in movable_milestones:
        if m.status == MilestoneStatus.FUNDED:
            perform_action(session, deal_id, m.id, Action.MARK_GHOSTED, None, now)
            session.refresh(m)

    # 8. Create new deal
    count = len(movable_milestones)
    start_date = today_date + timedelta(days=7)
    deadline_str = role.get("deadline")
    deadline_date = date.fromisoformat(str(deadline_str)[:10]) if deadline_str else start_date
    if deadline_date < start_date:
        deadline_date = start_date

    if count == 1:
        due_dates = [deadline_date]
    else:
        total_days = (deadline_date - start_date).days
        due_dates = [
            start_date + timedelta(days=round(i * total_days / (count - 1))) for i in range(count)
        ]

    new_milestone_domains = [
        Milestone(
            title=m.title,
            done_when=tuple(m.done_when),
            price=Money(m.price_amount, old_deal.currency),
            due_date=due_dates[idx],
            status=MilestoneStatus.DRAFT,
        )
        for idx, m in enumerate(movable_milestones)
    ]

    if old_deal.locked_version_id is not None:
        locked_version = session.get(DealVersion, old_deal.locked_version_id)
        old_terms = (
            deal_from_content(locked_version.content).terms if locked_version else ContractTerms()
        )
    else:
        old_terms = ContractTerms()

    new_deal_domain = Deal(
        title="Rescue: " + old_deal.title,
        country=old_deal.country,
        currency=old_deal.currency,
        milestones=tuple(new_milestone_domains),
        terms=old_terms,
    )
    new_deal_row = create_deal(
        session,
        client_id=old_deal.client_id,
        freelancer_id=invite.freelancer_id,
        deal=new_deal_domain,
        now=now,
        clarity_required=False,
    )

    # 9. Link new deal and configure rescue
    new_deal_row.rescued_from_deal_id = old_deal.id
    rescue.status = RescueStatus.CONFIRMED
    rescue.new_deal_id = new_deal_row.id
    rescue.updated_at = now

    transfer_plan = [
        {
            "old_milestone_id": str(m.id),
            "new_position": idx,
            "amount": m.price_amount,
        }
        for idx, m in enumerate(movable_milestones, start=1)
    ]
    updated_role = dict(rescue.role)
    updated_role["transfer_plan"] = transfer_plan
    rescue.role = updated_role
    session.flush()

    # 10. Withdraw every other invited invite of this rescue
    other_stmt = select(RescueInviteRow).where(
        RescueInviteRow.rescue_id == rescue.id,
        RescueInviteRow.id != invite.id,
        RescueInviteRow.status == InviteStatus.INVITED,
    )
    for other_inv in session.execute(other_stmt).scalars().all():
        other_inv.status = InviteStatus.WITHDRAWN
        other_inv.display_name = None
    session.flush()

    # 11. Write events
    append_event(
        session,
        deal_id=old_deal.id,
        event_type="rescue_confirmed",
        payload={
            "rescue_id": str(rescue.id),
            "new_deal_id": str(new_deal_row.id),
        },
        actor_id=user_id,
    )
    append_event(
        session,
        deal_id=new_deal_row.id,
        event_type="rescue_deal_created",
        payload={
            "rescue_id": str(rescue.id),
            "from_deal_id": str(old_deal.id),
        },
        actor_id=user_id,
    )

    # 12. Handover pack draft preparation in savepoint
    draft_stmt = (
        select(AgentDraftRow)
        .where(
            AgentDraftRow.deal_id == old_deal.id,
            AgentDraftRow.kind == DraftKind.HANDOVER_PACK,
            AgentDraftRow.status == DraftStatus.PENDING,
        )
        .order_by(AgentDraftRow.created_at.desc())
        .limit(1)
    )
    hp_draft = session.execute(draft_stmt).scalar_one_or_none()
    if hp_draft is None:
        try:
            client_to_use = llm if llm is not None else _FallbackLLMClient()
            with session.begin_nested():
                create_handover_pack(
                    client=client_to_use,
                    session=session,
                    deal_id=old_deal.id,
                    user_id=old_deal.client_id,
                    today=today_date,
                )
            hp_draft = session.execute(draft_stmt).scalar_one_or_none()
        except Exception as exc:
            logger.warning("Could not create handover pack at confirm: %s", type(exc).__name__)

    if hp_draft is not None:
        hp_content = dict(hp_draft.content)
        hp_content["to_user_id"] = str(invite.freelancer_id)
        hp_draft.content = hp_content
        session.flush()

    logger.info("Rescue %s confirmed, new deal %s created", rescue.id, new_deal_row.id)
    return rescue


def transfer_on_lock(
    session: Session,
    new_deal_row: DealRow,
    now: datetime,
) -> None:
    """Transfer held escrow funds on locking the confirmed replacement contract."""
    old_deal_id = new_deal_row.rescued_from_deal_id
    if old_deal_id is None:
        raise ContractError("Deal is not a rescue deal")

    # 1. Lock BOTH deal rows in ascending id order
    deal_ids = sorted([old_deal_id, new_deal_row.id])
    deal_rows: dict[UUID, DealRow] = {}
    for d_id in deal_ids:
        d_stmt = (
            select(DealRow)
            .where(DealRow.id == d_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        row = session.execute(d_stmt).scalar_one_or_none()
        if row is not None:
            deal_rows[d_id] = row

    old_deal_row = deal_rows.get(old_deal_id)
    if old_deal_row is None:
        raise LookupError(f"Deal {old_deal_id} not found")

    # 2. Select the rescue with with_for_update()
    rescue_stmt = (
        select(RescueRequestRow)
        .where(
            RescueRequestRow.new_deal_id == new_deal_row.id,
            RescueRequestRow.status == RescueStatus.CONFIRMED,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    rescue = session.execute(rescue_stmt).scalar_one_or_none()
    if rescue is None:
        raise ContractError("Rescue not found or not confirmed")

    # 3. Lock and load the milestone rows in one query over both deals
    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id.in_([old_deal_id, new_deal_row.id]))
        .order_by(MilestoneRow.id.asc())
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    all_milestones = list(session.execute(m_stmt).scalars().all())
    old_milestones = [m for m in all_milestones if m.deal_id == old_deal_id]
    new_milestones = [m for m in all_milestones if m.deal_id == new_deal_row.id]

    # Pre-checks before any posting
    if (
        old_deal_row.status != DealStatus.LOCKED
        or new_deal_row.status != DealStatus.LOCKED
        or old_deal_row.currency != new_deal_row.currency
    ):
        raise ContractError("The held money changed; the rescue cannot complete")

    transfer_plan = rescue.role.get("transfer_plan", [])
    if not transfer_plan:
        raise ContractError("The held money changed; the rescue cannot complete")

    old_ids = [item.get("old_milestone_id") for item in transfer_plan]
    new_positions = [item.get("new_position") for item in transfer_plan]
    if len(old_ids) != len(set(old_ids)) or len(new_positions) != len(set(new_positions)):
        raise ContractError("The held money changed; the rescue cannot complete")

    old_m_by_id = {m.id: m for m in old_milestones}
    new_m_by_pos = {m.position: m for m in new_milestones}

    old_locked_version = session.get(DealVersion, old_deal_row.locked_version_id)
    if old_locked_version is None:
        raise LookupError("Old locked contract version not found")
    old_revisions_allowed = deal_from_content(
        old_locked_version.content
    ).terms.revisions_per_milestone

    new_locked_version = session.get(DealVersion, new_deal_row.locked_version_id)
    if new_locked_version is None:
        raise LookupError("New locked contract version not found")
    new_revisions_allowed = deal_from_content(
        new_locked_version.content
    ).terms.revisions_per_milestone

    plan_items = []
    for item in transfer_plan:
        try:
            old_id = UUID(str(item["old_milestone_id"]))
            new_pos = int(item["new_position"])
            amount = int(item["amount"])
        except (KeyError, ValueError, TypeError):
            raise ContractError("The held money changed; the rescue cannot complete") from None

        old_m = old_m_by_id.get(old_id)
        if old_m is None or old_m.status != MilestoneStatus.GHOSTED or old_m.has_submission:
            raise ContractError("The held money changed; the rescue cannot complete")

        old_account = AccountRef(kind=AccountKind.ESCROW, milestone_id=old_m.id)
        old_balance = account_balance(session, old_account, old_deal_row.currency)
        if old_balance != amount:
            raise ContractError("The held money changed; the rescue cannot complete")

        new_m = new_m_by_pos.get(new_pos)
        if new_m is None or new_m.status != MilestoneStatus.DRAFT or new_m.price_amount != amount:
            raise ContractError("The held money changed; the rescue cannot complete")

        old_context = MilestoneContext(
            status=old_m.status,
            contract_locked=(old_deal_row.status == DealStatus.LOCKED),
            revisions_used=old_m.revisions_used,
            revisions_allowed=old_revisions_allowed,
            has_submission=old_m.has_submission,
        )
        new_context = MilestoneContext(
            status=new_m.status,
            contract_locked=(new_deal_row.status == DealStatus.LOCKED),
            revisions_used=new_m.revisions_used,
            revisions_allowed=new_revisions_allowed,
            has_submission=new_m.has_submission,
        )
        try:
            old_next = next_status(old_context, Action.TRANSFER_OUT, Actor.SYSTEM)
            new_next = next_status(new_context, Action.FUND_BY_TRANSFER, Actor.SYSTEM)
        except TransitionError:
            raise ContractError("The held money changed; the rescue cannot complete") from None

        plan_items.append((old_m, new_m, amount, old_next, new_next))

    # Second loop: post transactions and set precomputed statuses
    for old_m, new_m, amount, old_next, new_next in plan_items:
        money = Money(amount, new_deal_row.currency)
        tx = ledger.transfer(old_m.id, new_m.id, money)
        tx_id = post_transaction(session, new_deal_row.id, tx)

        old_m.status = old_next
        new_m.status = new_next
        session.flush()

        append_event(
            session,
            deal_id=old_deal_row.id,
            event_type="milestone_transfer_out",
            payload={
                "milestone_id": str(old_m.id),
                "position": old_m.position,
                "from_status": MilestoneStatus.GHOSTED.value,
                "to_status": MilestoneStatus.TRANSFERRED.value,
                "ledger_transaction_id": str(tx_id),
            },
            actor_id=None,
        )

        append_event(
            session,
            deal_id=new_deal_row.id,
            event_type="milestone_fund_by_transfer",
            payload={
                "milestone_id": str(new_m.id),
                "position": new_m.position,
                "from_status": MilestoneStatus.DRAFT.value,
                "to_status": MilestoneStatus.FUNDED.value,
                "ledger_transaction_id": str(tx_id),
            },
            actor_id=None,
        )

    final_statuses = {
        MilestoneStatus.PAID,
        MilestoneStatus.REFUNDED,
        MilestoneStatus.TRANSFERRED,
    }
    if all(m.status in final_statuses for m in old_milestones):
        any_paid = any(m.status == MilestoneStatus.PAID for m in old_milestones)
        old_deal_row.status = DealStatus.COMPLETED if any_paid else DealStatus.CANCELLED
        session.flush()

        append_event(
            session,
            deal_id=old_deal_row.id,
            event_type="deal_closed_by_rescue",
            payload={
                "status": old_deal_row.status.value,
                "rescue_id": str(rescue.id),
                "new_deal_id": str(new_deal_row.id),
            },
            actor_id=None,
        )

    rescue.status = RescueStatus.CLOSED
    rescue.updated_at = now
    session.flush()
    logger.info("Rescue %s closed after money transferred on lock", rescue.id)


def on_rescue_deal_cancelled(
    session: Session,
    new_deal_id: UUID,
    *,
    now: datetime,
) -> RescueRequestRow:
    """Reset rescue to matched and withdraw confirmed invite if new deal cancelled pre-lock."""
    deal_stmt = (
        select(DealRow)
        .where(DealRow.id == new_deal_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    new_deal = session.execute(deal_stmt).scalar_one_or_none()
    if new_deal is None:
        raise LookupError(f"Deal {new_deal_id} not found")
    if new_deal.status != DealStatus.CANCELLED:
        raise ContractError("Deal is not cancelled")
    if new_deal.rescued_from_deal_id is None:
        raise ContractError("Deal is not a rescue deal")

    stmt = (
        select(RescueRequestRow)
        .where(
            RescueRequestRow.new_deal_id == new_deal_id,
            RescueRequestRow.status == RescueStatus.CONFIRMED,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    rescue = session.execute(stmt).scalar_one_or_none()
    if rescue is None:
        raise LookupError("Rescue request not found")

    rescue.status = RescueStatus.MATCHED
    rescue.new_deal_id = None
    rescue.updated_at = now

    inv_stmt = (
        select(RescueInviteRow)
        .where(
            RescueInviteRow.rescue_id == rescue.id,
            RescueInviteRow.freelancer_id == new_deal.freelancer_id,
            RescueInviteRow.status == InviteStatus.ACCEPTED,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for inv in session.execute(inv_stmt).scalars().all():
        inv.status = InviteStatus.WITHDRAWN
        inv.answered_at = None
        inv.display_name = None

    session.flush()
    logger.info("Rescue %s reset to matched after new deal %s cancelled", rescue.id, new_deal_id)
    return rescue


def get_shared_handover(
    session: Session,
    new_deal_id: UUID,
    *,
    user_id: UUID,
) -> dict[str, Any]:
    """Retrieve shared handover pack information for a confirmed rescue deal."""
    new_deal = session.get(DealRow, new_deal_id)
    if new_deal is None:
        raise LookupError(f"Deal {new_deal_id} not found")

    role_in_deal(session, new_deal, user_id)
    if user_id not in (new_deal.client_id, new_deal.freelancer_id):
        raise AccessDenied("Only client or freelancer can view handover pack")

    if new_deal.rescued_from_deal_id is None:
        raise LookupError("Not a rescued deal")

    old_deal_id = new_deal.rescued_from_deal_id
    freelancer_id_str = str(new_deal.freelancer_id)

    event_stmt = (
        select(EventRow)
        .where(
            EventRow.deal_id == old_deal_id,
            EventRow.event_type == "handover_pack_shared",
        )
        .order_by(EventRow.seq.desc())
    )
    events = list(session.execute(event_stmt).scalars().all())
    matching_event = next(
        (ev for ev in events if str(ev.payload.get("to_user_id")) == freelancer_id_str),
        None,
    )
    if matching_event is None:
        raise LookupError("Handover pack has not been shared with this freelancer")

    doc_id_val = matching_event.payload.get("document_id")
    if not doc_id_val:
        raise LookupError("Handover document not found")

    doc = session.get(AiDocumentRow, UUID(str(doc_id_val)))
    if doc is None or not isinstance(doc.content, dict):
        raise LookupError("Handover document not found")

    return {
        "agreed": list(doc.content.get("agreed", [])),
        "files_shared": list(doc.content.get("files_shared", [])),
        "links_shared": list(doc.content.get("links_shared", [])),
        "summary": list(doc.content.get("summary", [])),
    }
