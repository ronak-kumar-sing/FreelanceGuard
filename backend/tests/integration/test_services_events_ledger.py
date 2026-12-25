"""Integration tests for FreelanceGuard events and ledger services."""

import uuid
from datetime import date
from uuid import UUID

import pytest
import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Deal,
    EventRow,
    LedgerPostingRow,
    LedgerTransactionRow,
    MilestoneRow,
    User,
)
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain import ledger
from app.domain.country import Country
from app.domain.hashing import GENESIS_HASH, ChainError, compute_event_hash
from app.domain.ledger import AccountKind, AccountRef, InsufficientFundsError
from app.domain.money import Currency, Money
from app.services.events import append_event, load_chain, verify_deal_chain
from app.services.ledger_service import account_balance, post_transaction
from app.services.payments import SimulatedPaymentProvider


@pytest.fixture
def deal_id(db_session: Session) -> UUID:
    """Seed users, create a deal with one milestone, flush, and return the deal id."""
    seed_users(db_session)
    deal = Deal(
        client_id=CLIENT_ID,
        freelancer_id=FREELANCER_ID,
        title="Brand kit for a cafe",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    milestone = MilestoneRow(
        deal_id=deal.id,
        position=1,
        title="Logo design",
        done_when=["3 logo options as PNG"],
        price_amount=1_500_000,
        due_date=date(2026, 12, 15),
    )
    db_session.add(milestone)
    db_session.flush()
    return deal.id


def test_seed_is_idempotent(db_session: Session) -> None:
    """Running seed_users multiple times produces exactly the three seed users."""
    seed_users(db_session)
    seed_users(db_session)
    users = db_session.execute(select(User)).scalars().all()
    assert len(users) == 3
    assert {u.id for u in users} == {CLIENT_ID, FREELANCER_ID, ADMIN_ID}


def test_first_event_uses_genesis_hash(db_session: Session, deal_id: UUID) -> None:
    """The first event in a deal audit chain uses GENESIS_HASH as its prev_hash."""
    event = append_event(
        db_session,
        deal_id,
        "deal_created",
        {"title": "Brand kit for a cafe"},
        CLIENT_ID,
    )
    assert event.seq == 1
    assert event.prev_hash == GENESIS_HASH
    assert event.hash == compute_event_hash(
        GENESIS_HASH, 1, "deal_created", {"title": "Brand kit for a cafe"}
    )


def test_three_events_form_a_valid_chain(db_session: Session, deal_id: UUID) -> None:
    """Three sequential events form a cryptographically valid audit chain."""
    append_event(db_session, deal_id, "deal_created", {"step": 1}, CLIENT_ID)
    append_event(db_session, deal_id, "contract_signed", {"step": 2}, FREELANCER_ID)
    append_event(db_session, deal_id, "milestone_funded", {"step": 3}, CLIENT_ID)

    chain = load_chain(db_session, deal_id)
    assert len(chain) == 3
    assert [e.seq for e in chain] == [1, 2, 3]
    assert chain[1].prev_hash == chain[0].hash
    assert chain[2].prev_hash == chain[1].hash
    verify_deal_chain(db_session, deal_id)


def test_tampered_event_is_detected(db_session: Session, deal_id: UUID) -> None:
    """Modifying a stored event payload causes chain verification to fail with ChainError."""
    append_event(db_session, deal_id, "step_one", {"val": 1}, CLIENT_ID)
    append_event(db_session, deal_id, "step_two", {"val": 2}, CLIENT_ID)

    db_session.execute(
        sa.update(EventRow)
        .where(EventRow.deal_id == deal_id, EventRow.seq == 2)
        .values(payload={"val": 999})
    )
    db_session.flush()
    db_session.expire_all()

    with pytest.raises(ChainError, match="Event 2"):
        verify_deal_chain(db_session, deal_id)


def test_append_event_unknown_deal(db_session: Session) -> None:
    """Appending an event to a nonexistent deal raises LookupError."""
    unknown_id = uuid.uuid4()
    with pytest.raises(LookupError, match="Deal not found"):
        append_event(db_session, unknown_id, "deal_created", {}, None)


def test_top_up_fund_release_balances(db_session: Session, deal_id: UUID) -> None:
    """Topping up, funding, and releasing updates client, escrow, and freelancer balances."""
    milestone = db_session.execute(
        select(MilestoneRow).where(MilestoneRow.deal_id == deal_id)
    ).scalar_one()

    price = Money(1_500_000, Currency.INR)
    provider = SimulatedPaymentProvider()
    provider.top_up(db_session, deal_id, CLIENT_ID, price)

    client_wallet = AccountRef(AccountKind.CLIENT_WALLET, owner_id=CLIENT_ID)
    escrow = AccountRef(AccountKind.ESCROW, milestone_id=milestone.id)
    freelancer_wallet = AccountRef(AccountKind.FREELANCER_WALLET, owner_id=FREELANCER_ID)

    assert account_balance(db_session, client_wallet, Currency.INR) == 1_500_000

    post_transaction(db_session, deal_id, ledger.fund(CLIENT_ID, milestone.id, price))
    assert account_balance(db_session, client_wallet, Currency.INR) == 0
    assert account_balance(db_session, escrow, Currency.INR) == 1_500_000

    post_transaction(db_session, deal_id, ledger.release(milestone.id, FREELANCER_ID, price))
    assert account_balance(db_session, client_wallet, Currency.INR) == 0
    assert account_balance(db_session, escrow, Currency.INR) == 0
    assert account_balance(db_session, freelancer_wallet, Currency.INR) == 1_500_000


def test_fund_without_money_writes_nothing(db_session: Session, deal_id: UUID) -> None:
    """Funding without sufficient balance raises InsufficientFundsError and writes no rows."""
    milestone = db_session.execute(
        select(MilestoneRow).where(MilestoneRow.deal_id == deal_id)
    ).scalar_one()

    price = Money(1_500_000, Currency.INR)
    with pytest.raises(InsufficientFundsError):
        post_transaction(db_session, deal_id, ledger.fund(CLIENT_ID, milestone.id, price))

    count = db_session.execute(
        select(sa.func.count(LedgerTransactionRow.id)).where(
            LedgerTransactionRow.deal_id == deal_id
        )
    ).scalar_one()
    assert count == 0


def test_postings_balance_in_database(db_session: Session, deal_id: UUID) -> None:
    """All postings for every ledger transaction sum to zero in the database."""
    milestone = db_session.execute(
        select(MilestoneRow).where(MilestoneRow.deal_id == deal_id)
    ).scalar_one()

    price = Money(1_500_000, Currency.INR)
    provider = SimulatedPaymentProvider()
    provider.top_up(db_session, deal_id, CLIENT_ID, price)
    post_transaction(db_session, deal_id, ledger.fund(CLIENT_ID, milestone.id, price))
    post_transaction(db_session, deal_id, ledger.release(milestone.id, FREELANCER_ID, price))

    stmt = (
        select(
            LedgerPostingRow.transaction_id,
            sa.func.sum(LedgerPostingRow.amount).label("total"),
        )
        .join(
            LedgerTransactionRow,
            LedgerPostingRow.transaction_id == LedgerTransactionRow.id,
        )
        .where(LedgerTransactionRow.deal_id == deal_id)
        .group_by(LedgerPostingRow.transaction_id)
    )
    rows = db_session.execute(stmt).all()
    assert len(rows) == 3
    for row in rows:
        assert row.total == 0


def test_release_twice_is_refused(db_session: Session, deal_id: UUID) -> None:
    """Attempting to release funds from an escrow twice raises InsufficientFundsError."""
    milestone = db_session.execute(
        select(MilestoneRow).where(MilestoneRow.deal_id == deal_id)
    ).scalar_one()

    price = Money(1_500_000, Currency.INR)
    provider = SimulatedPaymentProvider()
    provider.top_up(db_session, deal_id, CLIENT_ID, price)
    post_transaction(db_session, deal_id, ledger.fund(CLIENT_ID, milestone.id, price))
    post_transaction(db_session, deal_id, ledger.release(milestone.id, FREELANCER_ID, price))

    with pytest.raises(InsufficientFundsError):
        post_transaction(db_session, deal_id, ledger.release(milestone.id, FREELANCER_ID, price))
