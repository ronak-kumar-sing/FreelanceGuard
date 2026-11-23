"""Integration tests for change request services and domain rules."""

import dataclasses
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import ChangeRequestRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_run import AiRunStatus
from app.domain.change_request import ChangeLabel, ChangeRequestStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, DealStatus, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action, TransitionError
from app.services.ai_runs import record_ai_run
from app.services.change_requests import (
    create_change_request,
    decide_change_request,
    record_ai_label,
)
from app.services.contracts import (
    AccessDenied,
    ContractError,
    accept_version,
    create_deal,
)
from app.services.events import load_chain, verify_deal_chain
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_brand_kit_deal() -> Deal:
    """Create standard fake INR deal with two milestones."""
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


def make_locked_deal_with_submitted_milestone(
    session: Session,
    revisions_per_milestone: int = 3,
) -> tuple[DealRow, MilestoneRow]:
    """Helper to create a locked deal with funded and submitted milestone 1."""
    deal = make_brand_kit_deal()
    if revisions_per_milestone != 3:
        deal = dataclasses.replace(
            deal,
            terms=ContractTerms(revisions_per_milestone=revisions_per_milestone),
        )
    deal_row = create_deal(session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(session, deal_row.id, CLIENT_ID, 2_000_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = session.execute(stmt).scalars().all()
    m1 = milestones[0]

    perform_action(session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)

    return deal_row, m1


def test_client_requests_change(db_session: Session) -> None:
    """Test that a client can request a change on a live submitted milestone."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)

    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Please use darker blue in the logo.",
        NOW,
    )

    assert cr.status == ChangeRequestStatus.PENDING
    assert cr.deal_id == deal_row.id
    assert cr.milestone_id == m1.id
    assert cr.requested_by_id == CLIENT_ID
    assert cr.text == "Please use darker blue in the logo."
    assert cr.decided_by_id is None
    assert cr.decided_at is None
    assert cr.created_at == NOW

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "change_requested"
    assert chain[-1].payload == {
        "change_request_id": str(cr.id),
        "milestone_id": str(m1.id),
    }
    verify_deal_chain(db_session, deal_row.id)


def test_stranger_cannot_request(db_session: Session) -> None:
    """Test that a stranger cannot create a change request on a deal."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)

    stranger = User(
        id=uuid.uuid4(),
        email="stranger@example.test",
        display_name="Stranger",
    )
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="You are not part of this deal"):
        create_change_request(
            db_session,
            deal_row.id,
            m1.id,
            stranger.id,
            "Unauthorized change request",
            NOW,
        )


def test_cannot_request_on_unlocked_deal(db_session: Session) -> None:
    """Test that a change request cannot be created on an unlocked (draft) deal."""
    deal = make_brand_kit_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    assert deal_row.status == DealStatus.DRAFT

    with pytest.raises(ContractError, match="Changes can be requested only on a locked contract"):
        create_change_request(
            db_session,
            deal_row.id,
            uuid.uuid4(),
            CLIENT_ID,
            "Please revise this draft milestone",
            NOW,
        )


def test_cannot_request_on_paid_milestone(db_session: Session) -> None:
    """Test that a change request cannot be created on a finished (paid) milestone."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    perform_action(db_session, deal_row.id, m1.id, Action.APPROVE, CLIENT_ID, NOW)
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.PAID

    with pytest.raises(ContractError, match="This milestone is finished"):
        create_change_request(
            db_session,
            deal_row.id,
            m1.id,
            CLIENT_ID,
            "Request after approval",
            NOW,
        )


def test_empty_text_rejected(db_session: Session) -> None:
    """Test that change requests with empty or whitespace-only text are rejected."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)

    with pytest.raises(ValueError, match="between 1 and 2000 characters"):
        create_change_request(db_session, deal_row.id, m1.id, CLIENT_ID, "", NOW)

    with pytest.raises(ValueError, match="between 1 and 2000 characters"):
        create_change_request(db_session, deal_row.id, m1.id, CLIENT_ID, "   ", NOW)

    with pytest.raises(ValueError, match="between 1 and 2000 characters"):
        create_change_request(db_session, deal_row.id, m1.id, CLIENT_ID, "x" * 2001, NOW)


def test_record_ai_label(db_session: Session) -> None:
    """Test recording an AI classification label on a pending change request."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Change primary color to dark blue.",
        NOW,
    )

    ai_run = record_ai_run(
        session=db_session,
        feature="change_classify",
        prompt_version="v1",
        provider="fake",
        model="fake-model",
        status=AiRunStatus.OK,
        attempts=1,
        input_tokens=10,
        output_tokens=20,
        thought_tokens=0,
        latency_ms=5,
        on=date(2026, 12, 1),
        deal_id=deal_row.id,
        user_id=None,
    )
    labeled = record_ai_label(
        db_session,
        cr.id,
        ChangeLabel.REVISION,
        "Minor color change within original scope",
        95,
        ai_run.id,
    )

    assert labeled.ai_label == ChangeLabel.REVISION
    assert labeled.ai_reason == "Minor color change within original scope"
    assert labeled.ai_confidence == 95
    assert labeled.ai_run_id == ai_run.id

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "change_labelled"
    assert chain[-1].payload == {
        "change_request_id": str(cr.id),
        "label": "revision",
        "confidence": 95,
    }
    verify_deal_chain(db_session, deal_row.id)


def test_cannot_label_decided_request(db_session: Session) -> None:
    """Test that an already decided change request cannot be re-labeled by AI."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Please fix the logo fonts.",
        NOW,
    )

    decide_change_request(db_session, cr.id, FREELANCER_ID, ChangeRequestStatus.REJECTED, NOW)

    with pytest.raises(ContractError, match="This change request is already decided"):
        record_ai_label(
            db_session,
            cr.id,
            ChangeLabel.REVISION,
            "Attempted late label",
            85,
            None,
        )


def test_freelancer_accepts_as_revision_counts_revision(db_session: Session) -> None:
    """Test freelancer accepting change request as revision transitions milestone and counts it."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Adjust logo spacing.",
        NOW,
    )

    decided = decide_change_request(
        db_session,
        cr.id,
        FREELANCER_ID,
        ChangeRequestStatus.ACCEPTED_REVISION,
        NOW,
    )

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.REVISION
    assert m1.revisions_used == 1
    assert decided.status == ChangeRequestStatus.ACCEPTED_REVISION
    assert decided.decided_by_id == FREELANCER_ID
    assert decided.decided_at == NOW

    chain = load_chain(db_session, deal_row.id)
    assert chain[-2].event_type == "milestone_request_revision"
    assert chain[-1].event_type == "change_decided"
    assert chain[-1].payload == {
        "change_request_id": str(cr.id),
        "decision": "accepted_revision",
    }
    verify_deal_chain(db_session, deal_row.id)


def test_requester_cannot_decide(db_session: Session) -> None:
    """Test that the requester cannot decide their own change request."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Adjust logo spacing.",
        NOW,
    )

    with pytest.raises(AccessDenied, match="The other side decides this change request"):
        decide_change_request(
            db_session,
            cr.id,
            CLIENT_ID,
            ChangeRequestStatus.ACCEPTED_REVISION,
            NOW,
        )


def test_stranger_cannot_decide(db_session: Session) -> None:
    """Test that a stranger cannot decide a change request."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Change color scheme to green.",
        NOW,
    )

    stranger = User(
        id=uuid.uuid4(),
        email="stranger_decide@example.test",
        display_name="Stranger Decider",
    )
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied, match="You are not part of this deal"):
        decide_change_request(
            db_session,
            cr.id,
            stranger.id,
            ChangeRequestStatus.ACCEPTED_REVISION,
            NOW,
        )


def test_accept_new_work_does_not_touch_milestone(db_session: Session) -> None:
    """Test that accepting a change request as new work does not alter milestone status."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Build a full brand guidelines website as well.",
        NOW,
    )

    decided = decide_change_request(
        db_session,
        cr.id,
        FREELANCER_ID,
        ChangeRequestStatus.ACCEPTED_NEW_WORK,
        NOW,
    )

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.SUBMITTED
    assert m1.revisions_used == 0
    assert decided.status == ChangeRequestStatus.ACCEPTED_NEW_WORK
    assert decided.decided_by_id == FREELANCER_ID
    assert decided.decided_at == NOW

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "change_decided"
    assert chain[-1].payload == {
        "change_request_id": str(cr.id),
        "decision": "accepted_new_work",
    }
    verify_deal_chain(db_session, deal_row.id)


def test_revision_over_limit_keeps_request_pending(db_session: Session) -> None:
    """Test that exceeding the revision limit raises TransitionError and leaves request pending."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session, revisions_per_milestone=1)

    cr1 = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "First revision request.",
        NOW,
    )
    decide_change_request(
        db_session,
        cr1.id,
        FREELANCER_ID,
        ChangeRequestStatus.ACCEPTED_REVISION,
        NOW,
    )
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.REVISION
    assert m1.revisions_used == 1

    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.SUBMITTED

    cr2 = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Second revision request exceeding limit.",
        NOW,
    )

    with pytest.raises(TransitionError, match="Revision limit reached"):
        decide_change_request(
            db_session,
            cr2.id,
            FREELANCER_ID,
            ChangeRequestStatus.ACCEPTED_REVISION,
            NOW,
        )

    db_session.refresh(cr2)
    assert cr2.status == ChangeRequestStatus.PENDING
    assert cr2.decided_by_id is None
    assert cr2.decided_at is None


def test_cannot_decide_twice(db_session: Session) -> None:
    """Test that a decided change request cannot be decided again."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Fix color palette.",
        NOW,
    )

    decide_change_request(db_session, cr.id, FREELANCER_ID, ChangeRequestStatus.REJECTED, NOW)

    with pytest.raises(ContractError, match="This change request is already decided"):
        decide_change_request(
            db_session,
            cr.id,
            FREELANCER_ID,
            ChangeRequestStatus.ACCEPTED_REVISION,
            NOW,
        )


def test_confidence_check_in_db(db_session: Session) -> None:
    """Test that the database check constraint enforces ai_confidence between 0 and 100."""
    deal_row, m1 = make_locked_deal_with_submitted_milestone(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        m1.id,
        CLIENT_ID,
        "Fix color palette.",
        NOW,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                update(ChangeRequestRow)
                .where(ChangeRequestRow.id == cr.id)
                .values(ai_confidence=150)
            )
