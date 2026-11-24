"""Integration tests for evidence collection and cryptographic audit chain verification."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import EventRow, MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.hashing import ChainError
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.events import append_event
from app.services.evidence import build_evidence
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_ramen_shop_deal() -> Deal:
    """Create a fake JPY deal for a ramen shop with two milestones."""
    return Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Implementation and deployment",
                done_when=("Site deployed", "Contact form tested"),
                price=Money(120_000, Currency.JPY),
                due_date=date(2026, 12, 25),
            ),
        ),
    )


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the test session."""
    seed_users(db_session)


def build_ramen_deal(db_session: Session) -> DealRow:
    """Build a fake JPY ramen shop deal: locked, topped up, funded, submitted, approved."""
    deal = make_ramen_shop_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 200_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1, m2 = milestones[0], milestones[1]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, NOW)

    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.SUBMIT, FREELANCER_ID, NOW)

    perform_action(db_session, deal_row.id, m1.id, Action.APPROVE, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.APPROVE, CLIENT_ID, NOW)

    return deal_row


def test_one_item_per_event_in_order(db_session: Session) -> None:
    """Evidence contains one E<seq> item per audit event matching seq order."""
    deal_row = build_ramen_deal(db_session)
    evidence = build_evidence(db_session, deal_row.id)

    event_items = [item for item in evidence.items if item.kind == "event"]
    assert len(event_items) == 12

    for seq, item in enumerate(event_items, start=1):
        assert item.ref == f"E{seq}"
        assert item.occurred_at is not None
        assert f"E{seq}" in evidence.refs


def test_clause_and_milestone_items_when_locked(db_session: Session) -> None:
    """Locked Japan deal includes 9 clause items C1..C9 and milestone items M1, M2."""
    deal_row = build_ramen_deal(db_session)
    evidence = build_evidence(db_session, deal_row.id)

    clause_items = [item for item in evidence.items if item.kind == "clause"]
    assert len(clause_items) == 9
    for i, item in enumerate(clause_items, start=1):
        assert item.ref == f"C{i}"
        assert item.occurred_at is None
        assert item.text.startswith(f"Clause {i} ")
        assert f"C{i}" in evidence.refs

    milestone_items = [item for item in evidence.items if item.kind == "milestone"]
    assert len(milestone_items) == 2
    assert [item.ref for item in milestone_items] == ["M1", "M2"]
    assert all(item.occurred_at is None for item in milestone_items)
    assert "M1" in evidence.refs and "M2" in evidence.refs
    assert "¥80,000" in milestone_items[0].text
    assert "¥120,000" in milestone_items[1].text


def test_texts_are_plain_sentences(db_session: Session) -> None:
    """All evidence texts are plain English sentences without raw JSON; fund says 'Money moved.'"""
    deal_row = build_ramen_deal(db_session)
    evidence = build_evidence(db_session, deal_row.id)

    for item in evidence.items:
        assert "{" not in item.text
        assert "}" not in item.text
        assert "payload" not in item.text.lower()

    fund_items = [item for item in evidence.items if "did 'fund'" in item.text]
    assert len(fund_items) == 2
    assert all("Money moved." in item.text for item in fund_items)

    submit_items = [item for item in evidence.items if "did 'submit'" in item.text]
    assert len(submit_items) == 2
    assert all("Money moved." not in item.text for item in submit_items)


def test_actor_names_used(db_session: Session) -> None:
    """Display names are used for known actors; 'System' is used when actor_id is null."""
    deal_row = build_ramen_deal(db_session)

    append_event(
        db_session,
        deal_row.id,
        "health_check",
        {"status": "healthy"},
        actor_id=None,
    )

    evidence = build_evidence(db_session, deal_row.id)

    assert any("Asha Client" in item.text for item in evidence.items)
    assert any("Kenji Freelancer" in item.text for item in evidence.items)

    system_items = [
        item for item in evidence.items if "System recorded 'health_check'." in item.text
    ]
    assert len(system_items) == 1


def test_broken_chain_refuses(db_session: Session) -> None:
    """Tampering with an event payload breaks the hash chain and raises ChainError."""
    deal_row = build_ramen_deal(db_session)

    db_session.execute(
        update(EventRow)
        .where(EventRow.deal_id == deal_row.id, EventRow.seq == 1)
        .values(payload={"title": "Hacked Title"})
    )
    db_session.expire_all()

    with pytest.raises(ChainError):
        build_evidence(db_session, deal_row.id)


def test_chain_head_hash(db_session: Session) -> None:
    """chain_head_hash matches the cryptographic hash of the latest event in the chain."""
    deal_row = build_ramen_deal(db_session)

    last_event = db_session.execute(
        select(EventRow)
        .where(EventRow.deal_id == deal_row.id)
        .order_by(EventRow.seq.desc())
        .limit(1)
    ).scalar_one()

    evidence = build_evidence(db_session, deal_row.id)
    assert evidence.chain_head_hash == last_event.hash


def test_unlocked_deal_has_only_events(db_session: Session) -> None:
    """Unlocked draft deal evidence set contains only event items and no clauses or milestones."""
    deal = make_ramen_shop_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)

    evidence = build_evidence(db_session, deal_row.id)

    assert len(evidence.items) == 2
    assert all(item.kind == "event" for item in evidence.items)
    assert [item.ref for item in evidence.items] == ["E1", "E2"]
    assert evidence.refs == frozenset({"E1", "E2"})
    assert not any(item.kind == "clause" for item in evidence.items)
    assert not any(item.kind == "milestone" for item in evidence.items)
