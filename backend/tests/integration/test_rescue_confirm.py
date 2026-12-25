"""Integration tests for rescue confirmation, replacement deals, and money transfer."""

import uuid
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AgentDraftRow,
    DealVersion,
    FreelancerProfileRow,
    LedgerPostingRow,
    LedgerTransactionRow,
    MilestoneRow,
    RescueInviteRow,
    RescueRequestRow,
    User,
)
from app.db.models import (
    Deal as DealRow,
)
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain import ledger
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, DealStatus, Milestone, MilestoneStatus
from app.domain.ledger import AccountKind, AccountRef, TransactionKind
from app.domain.money import Currency, Money
from app.domain.rescue import InviteStatus, RescueStatus
from app.domain.state_machine import Action
from app.services.agent_drafts import approve_draft, create_draft
from app.services.contracts import (
    AccessDenied,
    ContractError,
    accept_version,
    create_deal,
)
from app.services.events import load_chain
from app.services.ledger_service import account_balance, post_transaction
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.profiles import trust_facts
from app.services.rescue import build_role
from app.services.rescue_confirm import (
    confirm_rescue,
    get_shared_handover,
    on_rescue_deal_cancelled,
    transfer_on_lock,
)
from app.services.submissions import create_submission
from tests.integration.conftest import set_event_times

NOW = datetime(2030, 6, 1, 9, 0, tzinfo=UTC)
TODAY = date(2030, 6, 1)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_confirm_deal(
    db_session: Session,
) -> tuple[
    DealRow,
    list[MilestoneRow],
    RescueRequestRow,
    RescueInviteRow,
    UUID,
    RescueInviteRow,
]:
    """Create a 3-milestone locked deal with M1 paid, M2 ghosted, M3 funded & abandoned."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(50_000, Currency.JPY),
                due_date=date(2030, 5, 1),
            ),
            Milestone(
                title="Backend APIs",
                done_when=("Endpoints implemented", "Tests pass"),
                price=Money(60_000, Currency.JPY),
                due_date=date(2030, 5, 5),
            ),
            Milestone(
                title="Frontend deployment",
                done_when=("App deployed", "DNS configured"),
                price=Money(70_000, Currency.JPY),
                due_date=date(2030, 5, 10),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 200_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1, m2, m3 = milestones[0], milestones[1], milestones[2]

    # M1: fund -> submit -> approve (paid)
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="M1 deliverable",
        files=[("m1.txt", b"M1 Content")],
        now=NOW,
    )
    perform_action(db_session, deal_row.id, m1.id, Action.APPROVE, CLIENT_ID, NOW)

    # M2: fund -> mark ghosted
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.MARK_GHOSTED, None, NOW)

    # M3: fund (past grace period 3 days from 2030-05-10; detect_abandonment triggers)
    perform_action(db_session, deal_row.id, m3.id, Action.FUND, CLIENT_ID, NOW)
    # Before every due date, so M3 counts as abandoned whatever day the test runs.
    set_event_times(db_session, deal_row.id, datetime(2030, 4, 1, tzinfo=UTC))

    # Seed candidate 1 (replacement)
    new_freelancer_id = uuid.uuid4()
    cand1_user = User(
        id=new_freelancer_id,
        email="candidate_1@example.com",
        display_name="Candidate 1",
        email_verified=True,
    )
    db_session.add(cand1_user)
    db_session.flush()

    prof1 = FreelancerProfileRow(
        user_id=new_freelancer_id,
        headline="Backend Specialist 1",
        skills=["python", "fastapi"],
        languages=["en", "ja"],
        currency=Currency.JPY,
        rate_min=50000,
        rate_max=100000,
        available_from=date(2030, 6, 1),
        hours_per_week=40,
        bio="Experienced backend engineer",
        open_to_rescue=True,
        embedding=[0.0] * 1024,
        embedding_model="fake-embed-model",
        updated_at=NOW,
    )
    db_session.add(prof1)

    # Seed candidate 2
    cand2_id = uuid.uuid4()
    cand2_user = User(
        id=cand2_id,
        email="candidate_2@example.com",
        display_name="Candidate 2",
        email_verified=True,
    )
    db_session.add(cand2_user)
    db_session.flush()

    prof2 = FreelancerProfileRow(
        user_id=cand2_id,
        headline="Backend Specialist 2",
        skills=["python", "fastapi"],
        languages=["en"],
        currency=Currency.JPY,
        rate_min=50000,
        rate_max=100000,
        available_from=date(2030, 6, 1),
        hours_per_week=40,
        bio="Fastapi developer",
        open_to_rescue=True,
        embedding=[0.0] * 1024,
        embedding_model="fake-embed-model",
        updated_at=NOW,
    )
    db_session.add(prof2)

    # Build rescue
    role = build_role(db_session, deal_row.id, today=NOW)
    role["skills"] = ["python", "fastapi"]
    candidates = [
        {
            "rank": 1,
            "user_id": str(new_freelancer_id),
            "headline": prof1.headline,
            "skills": prof1.skills,
        },
        {
            "rank": 2,
            "user_id": str(cand2_id),
            "headline": prof2.headline,
            "skills": prof2.skills,
        },
    ]

    rescue = RescueRequestRow(
        id=uuid.uuid4(),
        deal_id=deal_row.id,
        created_by_id=CLIENT_ID,
        status=RescueStatus.MATCHED,
        role=role,
        candidates=candidates,
        ai_run_id=None,
    )
    db_session.add(rescue)
    db_session.flush()

    # Invite 1: accepted
    invite1 = RescueInviteRow(
        id=uuid.uuid4(),
        rescue_id=rescue.id,
        deal_id=deal_row.id,
        freelancer_id=new_freelancer_id,
        rank=1,
        status=InviteStatus.ACCEPTED,
        brief={},
        expires_at=NOW + timedelta(days=3),
        answered_at=NOW,
        created_at=NOW,
    )
    db_session.add(invite1)

    # Invite 2: invited
    invite2 = RescueInviteRow(
        id=uuid.uuid4(),
        rescue_id=rescue.id,
        deal_id=deal_row.id,
        freelancer_id=cand2_id,
        rank=2,
        status=InviteStatus.INVITED,
        brief={},
        expires_at=NOW + timedelta(days=3),
        answered_at=None,
        created_at=NOW,
    )
    db_session.add(invite2)
    db_session.flush()

    return deal_row, milestones, rescue, invite1, new_freelancer_id, invite2


def test_confirm_creates_new_deal_and_moves_no_money(db_session: Session) -> None:
    """Confirm creates 2-milestone deal, ledger is unchanged, and M3 becomes ghosted."""
    old_deal, milestones, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)
    m2, m3 = milestones[1], milestones[2]

    # Pre-confirm balances
    m2_escrow = account_balance(
        db_session,
        AccountRef(kind=AccountKind.ESCROW, milestone_id=m2.id),
        Currency.JPY,
    )
    m3_escrow = account_balance(
        db_session,
        AccountRef(kind=AccountKind.ESCROW, milestone_id=m3.id),
        Currency.JPY,
    )
    tx_count_before = db_session.execute(select(LedgerTransactionRow)).scalars().all()

    confirmed_rescue = confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    assert confirmed_rescue.status == RescueStatus.CONFIRMED
    assert confirmed_rescue.new_deal_id is not None

    new_deal = db_session.get(DealRow, confirmed_rescue.new_deal_id)
    assert new_deal is not None
    assert new_deal.status == DealStatus.DRAFT
    assert new_deal.rescued_from_deal_id == old_deal.id
    assert new_deal.title == "Rescue: Website for a ramen shop"

    latest_version = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()
    raw_m = latest_version.content["milestones"]
    assert len(raw_m) == 2
    assert raw_m[0]["title"] == m2.title
    assert raw_m[0]["price"] == 60_000
    assert raw_m[1]["title"] == m3.title
    assert raw_m[1]["price"] == 70_000

    # M3 was funded; now ghosted with ghosted_at set
    db_session.refresh(m3)
    assert m3.status == MilestoneStatus.GHOSTED
    assert m3.ghosted_at == NOW

    # Ledger unchanged
    tx_count_after = db_session.execute(select(LedgerTransactionRow)).scalars().all()
    assert len(tx_count_after) == len(tx_count_before)
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=m2.id),
            Currency.JPY,
        )
        == m2_escrow
    )
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=m3.id),
            Currency.JPY,
        )
        == m3_escrow
    )


def test_money_moves_only_at_lock(db_session: Session) -> None:
    """Money transfers into new escrows only when replacement freelancer accepts and locks."""
    old_deal, milestones, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)
    m2, m3 = milestones[1], milestones[2]

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    # Freelancer accepts version 1 -> triggers lock and transfer_on_lock
    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    db_session.refresh(new_deal)
    assert new_deal.status == DealStatus.LOCKED

    new_milestones = list(
        db_session.execute(
            select(MilestoneRow)
            .where(MilestoneRow.deal_id == new_deal.id)
            .order_by(MilestoneRow.position.asc())
        )
        .scalars()
        .all()
    )
    assert len(new_milestones) == 2
    assert new_milestones[0].status == MilestoneStatus.FUNDED
    assert new_milestones[1].status == MilestoneStatus.FUNDED

    db_session.refresh(m2)
    db_session.refresh(m3)
    assert m2.status == MilestoneStatus.TRANSFERRED
    assert m3.status == MilestoneStatus.TRANSFERRED

    # Old escrows are 0
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=m2.id),
            Currency.JPY,
        )
        == 0
    )
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=m3.id),
            Currency.JPY,
        )
        == 0
    )

    # New escrows equal prices
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=new_milestones[0].id),
            Currency.JPY,
        )
        == 60_000
    )
    assert (
        account_balance(
            db_session,
            AccountRef(kind=AccountKind.ESCROW, milestone_id=new_milestones[1].id),
            Currency.JPY,
        )
        == 70_000
    )

    # 2 transfer transactions created
    transfers = list(
        db_session.execute(
            select(LedgerTransactionRow).where(
                LedgerTransactionRow.deal_id == new_deal.id,
                LedgerTransactionRow.kind == TransactionKind.TRANSFER,
            )
        )
        .scalars()
        .all()
    )
    assert len(transfers) == 2


def test_total_money_conserved(db_session: Session) -> None:
    """Total money across all accounts is preserved and each transaction sums to zero."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    all_postings_before = list(db_session.execute(select(LedgerPostingRow)).scalars().all())
    total_before = sum(p.amount for p in all_postings_before)
    assert total_before == 0
    # Supervisor: wallets and escrows only (WORLD excluded), so a leak would show.
    held_before = sum(p.amount for p in all_postings_before if p.account_kind != AccountKind.WORLD)
    assert held_before > 0

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    all_postings_after = list(db_session.execute(select(LedgerPostingRow)).scalars().all())
    total_after = sum(p.amount for p in all_postings_after)
    assert total_after == 0
    held_after = sum(p.amount for p in all_postings_after if p.account_kind != AccountKind.WORLD)
    assert held_after == held_before
    world_after = sum(p.amount for p in all_postings_after if p.account_kind == AccountKind.WORLD)
    world_before = sum(p.amount for p in all_postings_before if p.account_kind == AccountKind.WORLD)
    assert world_after == world_before

    all_txs = list(db_session.execute(select(LedgerTransactionRow)).scalars().all())
    for tx in all_txs:
        postings = list(
            db_session.execute(
                select(LedgerPostingRow).where(LedgerPostingRow.transaction_id == tx.id)
            )
            .scalars()
            .all()
        )
        assert sum(p.amount for p in postings) == 0


def test_client_not_charged_twice(db_session: Session) -> None:
    """Client wallet balance remains unchanged when transferring funds into new deal."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    client_acc = AccountRef(kind=AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    bal_initial = account_balance(db_session, client_acc, Currency.JPY)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )
    assert account_balance(db_session, client_acc, Currency.JPY) == bal_initial

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    assert account_balance(db_session, client_acc, Currency.JPY) == bal_initial


def test_old_deal_closed_and_rescue_closed(db_session: Session) -> None:
    """Old deal is completed (since M1 was paid) and rescue is closed."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    db_session.refresh(old_deal)
    db_session.refresh(rescue)
    assert old_deal.status == DealStatus.COMPLETED
    assert rescue.status == RescueStatus.CLOSED

    old_chain = load_chain(db_session, old_deal.id)
    closed_events = [e for e in old_chain if e.event_type == "deal_closed_by_rescue"]
    assert len(closed_events) == 1
    assert closed_events[0].payload["status"] == "completed"


def test_cannot_transfer_twice(db_session: Session) -> None:
    """Calling transfer_on_lock a second time raises ContractError without new transactions."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    tx_count_before = len(db_session.execute(select(LedgerTransactionRow)).scalars().all())

    with pytest.raises(ContractError, match="Rescue not found or not confirmed"):
        transfer_on_lock(db_session, new_deal, NOW)

    tx_count_after = len(db_session.execute(select(LedgerTransactionRow)).scalars().all())
    assert tx_count_after == tx_count_before


def test_changed_escrow_blocks_transfer(db_session: Session) -> None:
    """If old escrow balance changed prior to lock, transfer fails and rolls back."""
    old_deal, milestones, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)
    m2, m3 = milestones[1], milestones[2]

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    # Client refunds M2 first
    refund_tx = ledger.refund(m2.id, CLIENT_ID, Money(60_000, Currency.JPY))
    post_transaction(db_session, old_deal.id, refund_tx)

    with pytest.raises(ContractError, match="The held money changed; the rescue cannot complete"):
        with db_session.begin_nested():
            accept_version(
                db_session,
                new_deal.id,
                new_freelancer_id,
                1,
                v1.content_hash,
                NOW,
            )

    db_session.expire_all()

    reloaded_new_deal = db_session.get(DealRow, new_deal.id)
    assert reloaded_new_deal is not None
    assert reloaded_new_deal.status == DealStatus.DRAFT
    assert reloaded_new_deal.locked_version_id is None

    new_ms = list(
        db_session.execute(select(MilestoneRow).where(MilestoneRow.deal_id == new_deal.id))
        .scalars()
        .all()
    )
    assert len(new_ms) == 0

    transfers = list(
        db_session.execute(
            select(LedgerTransactionRow).where(
                LedgerTransactionRow.deal_id == new_deal.id,
                LedgerTransactionRow.kind == TransactionKind.TRANSFER,
            )
        )
        .scalars()
        .all()
    )
    assert len(transfers) == 0

    db_session.refresh(m2)
    assert m2.status == MilestoneStatus.GHOSTED

    m3_balance = account_balance(
        db_session,
        AccountRef(kind=AccountKind.ESCROW, milestone_id=m3.id),
        Currency.JPY,
    )
    assert m3_balance == 70_000


def test_submitted_unpaid_work_blocks_confirm(db_session: Session) -> None:
    """Unpaid submitted work with no other movable milestones blocks confirmation."""
    old_deal, milestones, rescue, invite1, _, _ = setup_confirm_deal(db_session)
    m2, m3 = milestones[1], milestones[2]

    # M2 is submitted with work and unpaid
    m2.status = MilestoneStatus.SUBMITTED
    m2.has_submission = True

    # M3 is already paid
    m3.status = MilestoneStatus.PAID
    db_session.flush()

    with pytest.raises(
        ContractError,
        match="Nothing can move yet: unpaid submitted work needs a dispute decision first",
    ):
        confirm_rescue(
            db_session,
            old_deal.id,
            rescue.id,
            user_id=CLIENT_ID,
            invite_id=invite1.id,
            now=NOW,
        )


def test_dispute_blocks_confirm(db_session: Session) -> None:
    """An open dispute on any milestone blocks rescue confirmation."""
    old_deal, milestones, rescue, invite1, _, _ = setup_confirm_deal(db_session)
    milestones[1].status = MilestoneStatus.DISPUTED
    db_session.flush()

    with pytest.raises(ContractError, match="dispute"):
        confirm_rescue(
            db_session,
            old_deal.id,
            rescue.id,
            user_id=CLIENT_ID,
            invite_id=invite1.id,
            now=NOW,
        )


def test_only_client_confirms(db_session: Session) -> None:
    """Only the client of the old deal can confirm a rescue."""
    old_deal, _, rescue, invite1, _, _ = setup_confirm_deal(db_session)

    # Freelancer attempts
    with pytest.raises(AccessDenied, match="Only the client can confirm a rescue"):
        confirm_rescue(
            db_session,
            old_deal.id,
            rescue.id,
            user_id=FREELANCER_ID,
            invite_id=invite1.id,
            now=NOW,
        )

    # Stranger attempts
    with pytest.raises(AccessDenied, match="Only the client can confirm a rescue"):
        confirm_rescue(
            db_session,
            old_deal.id,
            rescue.id,
            user_id=uuid.uuid4(),
            invite_id=invite1.id,
            now=NOW,
        )


def test_invite_must_be_accepted(db_session: Session) -> None:
    """An invite that is not accepted cannot be confirmed."""
    old_deal, _, rescue, invite1, _, _ = setup_confirm_deal(db_session)

    invite1.status = InviteStatus.INVITED
    invite1.answered_at = None
    db_session.flush()

    with pytest.raises(ContractError, match="Invite must be accepted"):
        confirm_rescue(
            db_session,
            old_deal.id,
            rescue.id,
            user_id=CLIENT_ID,
            invite_id=invite1.id,
            now=NOW,
        )


def test_other_invites_withdrawn(db_session: Session) -> None:
    """Confirming one invite withdraws all other invited candidate invitations."""
    old_deal, _, rescue, invite1, _, invite2 = setup_confirm_deal(db_session)

    assert invite2.status == InviteStatus.INVITED

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    db_session.refresh(invite2)
    assert invite2.status == InviteStatus.WITHDRAWN


def test_cancelled_new_deal_returns_rescue_to_matched(db_session: Session) -> None:
    """Cancelling a pre-lock new deal resets rescue to matched and withdraws invite."""
    old_deal, _, rescue, invite1, _, _ = setup_confirm_deal(db_session)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    new_deal.status = DealStatus.CANCELLED
    db_session.flush()

    on_rescue_deal_cancelled(db_session, new_deal.id, now=NOW)

    db_session.refresh(rescue)
    assert rescue.status == RescueStatus.MATCHED
    assert rescue.new_deal_id is None

    db_session.refresh(invite1)
    assert invite1.status == InviteStatus.WITHDRAWN


def test_old_freelancer_still_counted_abandoned(db_session: Session) -> None:
    """The original freelancer's abandoned deals count remains 1 after the transfer."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None
    v1 = db_session.execute(
        select(DealVersion).where(DealVersion.deal_id == new_deal.id)
    ).scalar_one()

    accept_version(
        db_session,
        new_deal.id,
        new_freelancer_id,
        1,
        v1.content_hash,
        NOW,
    )

    tf = trust_facts(db_session, user_id=FREELANCER_ID)
    assert tf.deals_abandoned == 1


def test_handover_recipient_required(db_session: Session) -> None:
    """Approving a handover pack with no to_user_id or invalid recipient raises ContractError."""
    old_deal, _, _, _, _, _ = setup_confirm_deal(db_session)

    draft = create_draft(
        db_session,
        old_deal.id,
        kind=DraftKind.HANDOVER_PACK,
        for_user_id=CLIENT_ID,
        content={"document_id": str(uuid.uuid4()), "to_user_id": None},
        source=DraftSource.AGENT,
    )

    with pytest.raises(ContractError, match="This Handover Pack has no valid recipient"):
        approve_draft(db_session, old_deal.id, draft.id, user_id=CLIENT_ID, now=NOW)

    # Stranger recipient without rescue deal also rejected
    draft.content = {"document_id": str(uuid.uuid4()), "to_user_id": str(uuid.uuid4())}
    db_session.flush()

    with pytest.raises(ContractError, match="This Handover Pack has no valid recipient"):
        approve_draft(db_session, old_deal.id, draft.id, user_id=CLIENT_ID, now=NOW)


def test_new_freelancer_sees_files_only_after_approval(db_session: Session) -> None:
    """Handover files are inaccessible (404) until approved, and exclude withheld files."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)

    confirm_rescue(
        db_session,
        old_deal.id,
        rescue.id,
        user_id=CLIENT_ID,
        invite_id=invite1.id,
        now=NOW,
    )

    new_deal = db_session.get(DealRow, rescue.new_deal_id)
    assert new_deal is not None

    # Before approval -> LookupError (404)
    with pytest.raises(LookupError):
        get_shared_handover(db_session, new_deal.id, user_id=new_freelancer_id)

    # Client approves the handover pack draft
    stmt = select(AgentDraftRow).where(
        AgentDraftRow.deal_id == old_deal.id,
        AgentDraftRow.kind == DraftKind.HANDOVER_PACK,
        AgentDraftRow.status == DraftStatus.PENDING,
    )
    hp_draft = db_session.execute(stmt).scalar_one()

    approve_draft(db_session, old_deal.id, hp_draft.id, user_id=CLIENT_ID, now=NOW)

    handover = get_shared_handover(db_session, new_deal.id, user_id=new_freelancer_id)
    assert "agreed" in handover
    assert "files_shared" in handover
    assert "links_shared" in handover
    assert "summary" in handover
    assert "files_withheld" not in handover
    assert len(handover["files_shared"]) >= 1

    # Stranger receives AccessDenied
    with pytest.raises(AccessDenied):
        get_shared_handover(db_session, new_deal.id, user_id=uuid.uuid4())
