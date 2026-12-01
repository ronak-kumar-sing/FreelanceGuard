"""Integration tests for FreelanceGuard database models and constraints."""

from datetime import date

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Deal,
    EventRow,
    LedgerPostingRow,
    LedgerTransactionRow,
    MilestoneRow,
    User,
)
from app.domain.country import Country
from app.domain.deal import DealStatus
from app.domain.ledger import AccountKind, TransactionKind
from app.domain.money import Currency


def make_fake_users(db_session: Session) -> tuple[User, User]:
    """Create and flush client and freelancer test users."""
    client = User(email="client@example.test", display_name="Client")
    freelancer = User(email="freelancer@example.test", display_name="Freelancer")
    db_session.add_all([client, freelancer])
    db_session.flush()
    return client, freelancer


def test_all_tables_exist(db_engine: Engine) -> None:
    """Verify that all seven required tables exist in the database schema."""
    table_names = sa.inspect(db_engine).get_table_names()
    expected = {
        "users",
        "deals",
        "deal_versions",
        "milestones",
        "ledger_transactions",
        "ledger_postings",
        "events",
    }
    assert expected.issubset(set(table_names))


def test_create_user_and_deal(db_session: Session) -> None:
    """Verify creating and reading back a user and deal with default draft status."""
    client, freelancer = make_fake_users(db_session)
    deal = Deal(
        client_id=client.id,
        freelancer_id=freelancer.id,
        title="Website Redesign",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    fetched_deal = db_session.get(Deal, deal.id)
    assert fetched_deal is not None
    assert fetched_deal.status == DealStatus.DRAFT
    assert fetched_deal.title == "Website Redesign"
    assert fetched_deal.client_id == client.id
    assert fetched_deal.freelancer_id == freelancer.id

    fetched_user = db_session.get(User, client.id)
    assert fetched_user is not None
    assert fetched_user.email == "client@example.test"


def test_client_and_freelancer_must_differ(db_session: Session) -> None:
    """Verify that a deal cannot have identical client and freelancer IDs."""
    client = User(email="client@example.test", display_name="Client")
    db_session.add(client)
    db_session.flush()

    deal = Deal(
        client_id=client.id,
        freelancer_id=client.id,
        title="Self Deal",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.flush()


def test_user_email_unique(db_session: Session) -> None:
    """Verify that duplicate user emails violate uniqueness constraint."""
    user1 = User(email="client@example.test", display_name="Client 1")
    db_session.add(user1)
    db_session.flush()

    user2 = User(email="client@example.test", display_name="Client 2")
    db_session.add(user2)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.flush()


def test_milestone_price_must_be_positive(db_session: Session) -> None:
    """Verify that milestone price amount must be greater than zero."""
    client, freelancer = make_fake_users(db_session)
    deal = Deal(
        client_id=client.id,
        freelancer_id=freelancer.id,
        title="Deal",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    milestone = MilestoneRow(
        deal_id=deal.id,
        position=1,
        title="Milestone 1",
        done_when=["Complete deliverable"],
        price_amount=0,
        due_date=date(2026, 12, 31),
    )
    db_session.add(milestone)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.flush()


def test_posting_amount_cannot_be_zero(db_session: Session) -> None:
    """Verify that a ledger posting amount cannot be zero."""
    client, freelancer = make_fake_users(db_session)
    deal = Deal(
        client_id=client.id,
        freelancer_id=freelancer.id,
        title="Deal",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    tx = LedgerTransactionRow(
        deal_id=deal.id,
        kind=TransactionKind.TOP_UP,
        currency=Currency.INR,
    )
    db_session.add(tx)
    db_session.flush()

    posting = LedgerPostingRow(
        transaction_id=tx.id,
        account_kind=AccountKind.CLIENT_WALLET,
        owner_id=client.id,
        amount=0,
    )
    db_session.add(posting)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.flush()


def test_event_seq_unique_per_deal(db_session: Session) -> None:
    """Verify that event sequence numbers are unique per deal."""
    client, freelancer = make_fake_users(db_session)
    deal = Deal(
        client_id=client.id,
        freelancer_id=freelancer.id,
        title="Deal",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    event1 = EventRow(
        deal_id=deal.id,
        seq=1,
        event_type="deal.created",
        payload={"deal_id": str(deal.id)},
        prev_hash="0" * 64,
        hash="1" * 64,
    )
    db_session.add(event1)
    db_session.flush()

    event2 = EventRow(
        deal_id=deal.id,
        seq=1,
        event_type="deal.updated",
        payload={"deal_id": str(deal.id)},
        prev_hash="1" * 64,
        hash="2" * 64,
    )
    db_session.add(event2)
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.flush()


def test_bad_enum_value_rejected(db_session: Session) -> None:
    """Verify that setting an invalid milestone status via raw SQL is rejected."""
    client, freelancer = make_fake_users(db_session)
    deal = Deal(
        client_id=client.id,
        freelancer_id=freelancer.id,
        title="Deal",
        country=Country.IN,
        currency=Currency.INR,
    )
    db_session.add(deal)
    db_session.flush()

    milestone = MilestoneRow(
        deal_id=deal.id,
        position=1,
        title="Milestone 1",
        done_when=["Complete deliverable"],
        price_amount=1000,
        due_date=date(2026, 12, 31),
    )
    db_session.add(milestone)
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                sa.text("UPDATE milestones SET status = :status WHERE id = :id"),
                {"status": "payed", "id": milestone.id},
            )
