"""Integration tests for contract and milestone lifecycle services."""

import dataclasses
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import DealVersion, MilestoneRow, User
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_content, contract_hash, deal_from_content
from app.domain.country import Country
from app.domain.deal import Deal, DealStatus, Milestone, MilestoneStatus
from app.domain.ledger import AccountKind, AccountRef, InsufficientFundsError
from app.domain.money import Currency, Money
from app.domain.state_machine import Action, TransitionError
from app.services.contracts import (
    AccessDenied,
    ContractError,
    accept_version,
    create_deal,
    propose_version,
)
from app.services.events import load_chain, verify_deal_chain
from app.services.ledger_service import account_balance
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_brand_kit_deal() -> Deal:
    """Create the standard fake INR deal with two milestones."""
    return Deal(
        title="Brand kit for a cafe",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(
            Milestone(
                title="Logo design",
                done_when=("Initial concepts", "Final vector logo"),
                price=Money(1_500_000, Currency.INR),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Menu card",
                done_when=("Menu layout", "Print-ready PDF"),
                price=Money(500_000, Currency.INR),
                due_date=date(2026, 12, 22),
            ),
        ),
    )


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the test session."""
    seed_users(db_session)


def test_create_deal_makes_version_one_accepted_by_client(db_session: Session) -> None:
    """Test that creating a deal produces version 1 accepted by the client."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    assert deal_row.status == DealStatus.DRAFT
    assert deal_row.client_id == CLIENT_ID
    assert deal_row.freelancer_id == FREELANCER_ID
    assert deal_row.locked_version_id is None

    stmt = select(DealVersion).where(DealVersion.deal_id == deal_row.id)
    version = db_session.execute(stmt).scalar_one()
    assert version.number == 1
    assert version.proposed_by_id == CLIENT_ID
    assert version.client_accepted_at == NOW
    assert version.freelancer_accepted_at is None
    assert version.content_hash == contract_hash(deal)

    chain = load_chain(db_session, deal_row.id)
    assert [e.event_type for e in chain] == ["deal_created", "version_proposed"]
    verify_deal_chain(db_session, deal_row.id)


def test_freelancer_accept_locks_and_creates_milestones(db_session: Session) -> None:
    """Test that freelancer acceptance locks the deal and creates milestone rows."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    version = accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    assert deal_row.status == DealStatus.LOCKED
    assert deal_row.locked_version_id == version.id

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = db_session.execute(stmt).scalars().all()
    assert len(milestones) == 2
    assert milestones[0].position == 1
    assert milestones[0].title == "Logo design"
    assert milestones[0].price_amount == 1_500_000
    assert milestones[0].due_date == date(2026, 12, 15)
    assert milestones[0].status == MilestoneStatus.DRAFT

    assert milestones[1].position == 2
    assert milestones[1].title == "Menu card"
    assert milestones[1].price_amount == 500_000
    assert milestones[1].due_date == date(2026, 12, 22)
    assert milestones[1].status == MilestoneStatus.DRAFT

    chain = load_chain(db_session, deal_row.id)
    assert [e.event_type for e in chain] == [
        "deal_created",
        "version_proposed",
        "version_accepted",
        "contract_locked",
    ]
    verify_deal_chain(db_session, deal_row.id)


def test_accept_with_wrong_hash_is_refused(db_session: Session) -> None:
    """Test that accepting a version with an incorrect hash raises ContractError."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    with pytest.raises(ContractError, match="This version changed: read it again before accepting"):
        accept_version(db_session, deal_row.id, FREELANCER_ID, 1, "0" * 64, NOW)


def test_accept_old_version_is_refused(db_session: Session) -> None:
    """Test that accepting a superseded version of a contract is refused."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    v2_deal = dataclasses.replace(deal, title="Brand kit for a cafe (updated)")
    propose_version(db_session, deal_row.id, FREELANCER_ID, v2_deal, NOW, clarity_required=False)

    with pytest.raises(ContractError, match="Only the latest version can be accepted"):
        accept_version(db_session, deal_row.id, CLIENT_ID, 1, contract_hash(deal), NOW)


def test_expired_proposal_is_refused(db_session: Session) -> None:
    """Test that accepting a proposal older than 7 days raises ContractError."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    with pytest.raises(ContractError, match="This proposal expired: propose a new version"):
        accept_version(
            db_session,
            deal_row.id,
            FREELANCER_ID,
            1,
            contract_hash(deal),
            NOW + timedelta(days=8),
        )


def test_stranger_gets_access_denied(db_session: Session) -> None:
    """Test that an unrelated user cannot interact with a deal."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    stranger = User(
        id=uuid.uuid4(),
        email="stranger@example.test",
        display_name="Stranger",
    )
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="You are not part of this deal"):
        accept_version(db_session, deal_row.id, stranger.id, 1, contract_hash(deal), NOW)


def test_admin_cannot_accept(db_session: Session) -> None:
    """Test that an administrator cannot accept a proposed deal version."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    with pytest.raises(ContractError, match="Only the client or the freelancer can do this"):
        accept_version(db_session, deal_row.id, ADMIN_ID, 1, contract_hash(deal), NOW)


def test_cannot_propose_after_lock(db_session: Session) -> None:
    """Test that proposing a new contract version after lock is refused."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    with pytest.raises(ContractError, match="Deal is locked: the contract cannot change"):
        propose_version(db_session, deal_row.id, CLIENT_ID, deal, NOW, clarity_required=False)


def test_cannot_change_currency_in_new_version(db_session: Session) -> None:
    """Test that changing currency in a subsequent proposal raises ContractError."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    jpy_milestone = Milestone(
        title="Logo design",
        done_when=("3 logo options",),
        price=Money(10_000, Currency.JPY),
        due_date=date(2026, 12, 15),
    )
    jpy_deal = Deal(
        title="Brand kit for a cafe",
        country=Country.IN,
        currency=Currency.JPY,
        milestones=(jpy_milestone,),
    )

    with pytest.raises(ContractError, match="Country and currency cannot change in a new version"):
        propose_version(
            db_session, deal_row.id, FREELANCER_ID, jpy_deal, NOW, clarity_required=False
        )


def test_fund_needs_money(db_session: Session) -> None:
    """Test that funding without wallet balance raises InsufficientFundsError."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().all()[0]

    with pytest.raises(InsufficientFundsError):
        perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.DRAFT


def test_full_happy_path(db_session: Session) -> None:
    """Test complete contract lifecycle from lock to completion and verify balances."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 2_000_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = db_session.execute(stmt).scalars().all()
    m1, m2 = milestones[0], milestones[1]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, NOW)

    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.SUBMIT, FREELANCER_ID, NOW)

    perform_action(db_session, deal_row.id, m1.id, Action.APPROVE, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.APPROVE, CLIENT_ID, NOW)

    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)
    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow_1 = AccountRef(AccountKind.ESCROW, milestone_id=m1.id)
    escrow_2 = AccountRef(AccountKind.ESCROW, milestone_id=m2.id)

    assert account_balance(db_session, freelancer_wallet, Currency.INR) == 2_000_000
    assert account_balance(db_session, client_wallet, Currency.INR) == 0
    assert account_balance(db_session, escrow_1, Currency.INR) == 0
    assert account_balance(db_session, escrow_2, Currency.INR) == 0

    db_session.refresh(deal_row)
    assert deal_row.status == DealStatus.COMPLETED

    verify_deal_chain(db_session, deal_row.id)


def test_revision_limit_from_terms(db_session: Session) -> None:
    """Test that requesting more revisions than permitted by terms raises TransitionError."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 2_000_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().all()[0]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)

    for _ in range(3):
        perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
        perform_action(db_session, deal_row.id, m1.id, Action.REQUEST_REVISION, CLIENT_ID, NOW)

    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)

    with pytest.raises(TransitionError, match="new work"):
        perform_action(db_session, deal_row.id, m1.id, Action.REQUEST_REVISION, CLIENT_ID, NOW)


def test_cancel_refund_after_ghosted(db_session: Session) -> None:
    """Test that client receives escrow refund after marking milestone ghosted."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 1_500_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().all()[0]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.MARK_GHOSTED, None, NOW)

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.GHOSTED

    perform_action(db_session, deal_row.id, m1.id, Action.CANCEL_REFUND, CLIENT_ID, NOW)

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.REFUNDED

    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow_1 = AccountRef(AccountKind.ESCROW, milestone_id=m1.id)

    assert account_balance(db_session, client_wallet, Currency.INR) == 1_500_000
    assert account_balance(db_session, escrow_1, Currency.INR) == 0


def test_deal_from_content_round_trip() -> None:
    """Test round-trip serialization and deserialization between Deal and contract content."""
    deal = make_brand_kit_deal()
    assert deal_from_content(contract_content(deal)) == deal


def test_same_user_cannot_be_both_sides(db_session: Session) -> None:
    """Test that a user cannot be both client and freelancer on a deal."""
    deal = make_brand_kit_deal()
    with pytest.raises(ContractError, match="Client and freelancer must be different users"):
        create_deal(db_session, CLIENT_ID, CLIENT_ID, deal, NOW, clarity_required=False)


def test_cannot_accept_twice(db_session: Session) -> None:
    """Test that a user cannot accept a contract version they have already accepted."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    with pytest.raises(ContractError, match="You already accepted this version"):
        accept_version(db_session, deal_row.id, CLIENT_ID, 1, contract_hash(deal), NOW)


def test_custom_revision_limit_is_used(db_session: Session) -> None:
    """Test that exceeding custom terms revisions_per_milestone raises TransitionError."""
    deal = dataclasses.replace(
        make_brand_kit_deal(),
        terms=ContractTerms(revisions_per_milestone=1),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 2_000_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().all()[0]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.REQUEST_REVISION, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)

    with pytest.raises(TransitionError, match=r"\(1\)"):
        perform_action(db_session, deal_row.id, m1.id, Action.REQUEST_REVISION, CLIENT_ID, NOW)
