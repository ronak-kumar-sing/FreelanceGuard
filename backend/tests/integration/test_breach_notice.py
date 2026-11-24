"""Integration tests for Breach Notice generation, validation retry, and dispatch."""

import json
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.features.breach_notice import create_breach_notice
from app.ai.testing import FakeLLMClient
from app.db.models import AiDocumentRow, AiRun, EventRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_document import AiDocumentStatus
from app.domain.ai_run import AiRunStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.breach import detect_abandonment, remedies, send_document
from app.services.contracts import AccessDenied, ContractError, accept_version, create_deal
from app.services.events import append_event, load_chain
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def make_funded_deal(
    db_session: Session,
    due_date: date = date(2026, 12, 15),
    grace_days: int = 3,
) -> tuple[DealRow, MilestoneRow]:
    """Create a locked JPY deal with a funded milestone due 2026-12-15 and grace 3 days."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(80_000, Currency.JPY),
                due_date=due_date,
            ),
        ),
        terms=ContractTerms(abandonment_grace_days=grace_days),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 80_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    db_session.execute(
        update(EventRow).where(EventRow.deal_id == deal_row.id).values(created_at=NOW)
    )
    db_session.expire_all()
    return deal_row, m1


def test_not_triggered_before_grace_ends(db_session: Session) -> None:
    """Before grace period expires, abandonment is not triggered and AI is not called."""
    deal_row, m1 = make_funded_deal(db_session)
    now_before = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_before)
    assert facts is None

    fake_llm = FakeLLMClient([])
    with pytest.raises(ContractError, match="Clause 6 is not triggered for this milestone"):
        create_breach_notice(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            milestone_id=m1.id,
            user_id=CLIENT_ID,
            now=now_before,
        )

    assert len(fake_llm.calls) == 0
    assert db_session.query(AiDocumentRow).filter_by(deal_id=deal_row.id).count() == 0


def test_triggered_after_grace(db_session: Session) -> None:
    """After grace period ends without activity, Clause 6 abandonment is triggered."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_after)
    assert facts is not None
    assert facts.days_overdue == 3
    assert facts.milestone_id == m1.id
    assert facts.position == 1
    assert facts.title == "Design and layout"
    assert facts.due_date == date(2026, 12, 15)
    assert facts.grace_days == 3
    assert facts.has_submission is False

    events = (
        db_session.execute(
            select(EventRow).where(EventRow.deal_id == deal_row.id).order_by(EventRow.seq.asc())
        )
        .scalars()
        .all()
    )
    freelancer_events = [ev for ev in events if ev.actor_id == FREELANCER_ID]
    assert freelancer_events
    highest_seq = max(ev.seq for ev in freelancer_events)
    assert facts.last_freelancer_ref == f"E{highest_seq}"
    last_freelancer_ev = next(ev for ev in reversed(events) if ev.actor_id == FREELANCER_ID)
    expected_utc_date = (
        last_freelancer_ev.created_at.astimezone(UTC)
        if last_freelancer_ev.created_at.tzinfo is not None
        else last_freelancer_ev.created_at.replace(tzinfo=UTC)
    ).date()
    assert facts.last_freelancer_activity_on == expected_utc_date
    assert facts.last_freelancer_activity_on == NOW.date()


def test_freelancer_activity_after_due_date_blocks(db_session: Session) -> None:
    """Freelancer event on or after the due date blocks abandonment detection."""
    deal_row, m1 = make_funded_deal(db_session)

    ev = append_event(
        db_session,
        deal_id=deal_row.id,
        event_type="freelancer_check_in",
        payload={"message": "In progress"},
        actor_id=FREELANCER_ID,
    )
    ev.created_at = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    db_session.flush()

    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_after)
    assert facts is None


def test_submitted_milestone_is_not_abandoned(db_session: Session) -> None:
    """Milestone with status submitted cannot be flagged as abandoned."""
    deal_row, m1 = make_funded_deal(db_session)
    perform_action(
        db_session,
        deal_row.id,
        m1.id,
        Action.SUBMIT,
        FREELANCER_ID,
        datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
    )

    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_after)
    assert facts is None


def test_remedies_come_from_code(db_session: Session) -> None:
    """Document remedies are determined by code regardless of model output."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_after)
    assert facts is not None
    expected_remedies = remedies(facts)

    model_reply = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "remedies": ["Pay a penalty of 1,000,000 yen."],
        "paragraphs": [
            {
                "text": "Under Clause 6, work was abandoned by the freelancer.",
                "refs": ["C6", "M1"],
            },
            {
                "text": "The freelancer must pay a penalty of 1,000,000 yen.",
                "refs": ["C6"],
            },
            {
                "text": "The due date was 2026-12-15 and the grace period has passed.",
                "refs": ["M1"],
            },
        ],
    }
    fake_llm = FakeLLMClient([json.dumps(model_reply)])
    doc = create_breach_notice(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        milestone_id=m1.id,
        user_id=CLIENT_ID,
        now=now_after,
    )

    assert doc.content["remedies"] == expected_remedies
    assert doc.content["remedies"] == [
        "Extend the due date through a new accepted contract version.",
        "Find a replacement freelancer through AI Rescue.",
        "Cancel this milestone and get the held money back.",
    ]
    assert not any("penalty" in rem for rem in doc.content["remedies"])


def test_notice_must_cite_c6(db_session: Session) -> None:
    """Draft failing to cite C6 triggers automatic validation retry."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    first_reply = {
        "subject": "Breach Notice: milestone 1",
        "paragraphs": [
            {"text": "Milestone was not delivered on time.", "refs": ["M1"]},
        ],
    }
    second_reply = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [
            {
                "text": "Under Clause 6, work was abandoned.",
                "refs": ["C6"],
            },
            {
                "text": "Due date was 2026-12-15.",
                "refs": ["M1"],
            },
        ],
    }
    fake_llm = FakeLLMClient([json.dumps(first_reply), json.dumps(second_reply)])
    doc = create_breach_notice(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        milestone_id=m1.id,
        user_id=CLIENT_ID,
        now=now_after,
    )

    assert len(fake_llm.calls) == 2
    assert "the notice must cite clause 6 [C6]" in fake_llm.calls[1].user
    assert doc.ai_run_id is not None
    run = db_session.get(AiRun, doc.ai_run_id)
    assert run is not None
    assert run.status == AiRunStatus.OK
    assert run.attempts == 2


def test_only_client_can_start(db_session: Session) -> None:
    """Only the deal client can start a breach notice."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    fake_llm = FakeLLMClient([])

    with pytest.raises(AccessDenied, match="Only the client can start a Breach Notice"):
        create_breach_notice(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            milestone_id=m1.id,
            user_id=FREELANCER_ID,
            now=now_after,
        )

    stranger = User(id=uuid4(), email="stranger@example.test", display_name="Stranger")
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied):
        create_breach_notice(
            client=fake_llm,
            session=db_session,
            deal_id=deal_row.id,
            milestone_id=m1.id,
            user_id=stranger.id,
            now=now_after,
        )


def test_only_client_can_send(db_session: Session) -> None:
    """Only the deal client can send a drafted breach notice."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    valid_reply = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [{"text": "Clause 6 applies.", "refs": ["C6"]}],
    }
    fake_llm = FakeLLMClient([json.dumps(valid_reply)])
    doc = create_breach_notice(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        milestone_id=m1.id,
        user_id=CLIENT_ID,
        now=now_after,
    )

    with pytest.raises(AccessDenied, match="Only the client can send a Breach Notice"):
        send_document(db_session, deal_row.id, doc.id, FREELANCER_ID, now_after)

    stranger = User(id=uuid4(), email="stranger_send@example.test", display_name="Stranger")
    db_session.add(stranger)
    db_session.flush()

    with pytest.raises(AccessDenied):
        send_document(db_session, deal_row.id, doc.id, stranger.id, now_after)


def test_send_marks_sent_and_logs_event(db_session: Session) -> None:
    """Sending a breach notice sets status to sent, records timestamp and event, blocks resend."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    valid_reply = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [{"text": "Clause 6 applies.", "refs": ["C6"]}],
    }
    fake_llm = FakeLLMClient([json.dumps(valid_reply)])
    doc = create_breach_notice(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        milestone_id=m1.id,
        user_id=CLIENT_ID,
        now=now_after,
    )

    assert doc.status == AiDocumentStatus.DRAFT
    assert doc.sent_at is None

    send_time = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
    sent_doc = send_document(db_session, deal_row.id, doc.id, CLIENT_ID, send_time)
    assert sent_doc.status == AiDocumentStatus.SENT
    assert sent_doc.sent_at == send_time

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "breach_notice_sent"
    assert chain[-1].payload == {"document_id": str(doc.id)}

    with pytest.raises(ContractError, match="Document is not in draft status"):
        send_document(db_session, deal_row.id, doc.id, CLIENT_ID, send_time)


def test_detect_abandonment_sets_last_freelancer_activity_on_utc_date(
    db_session: Session,
) -> None:
    """detect_abandonment sets last_freelancer_activity_on to the freelancer event's UTC date."""
    deal_row, m1 = make_funded_deal(db_session)
    ev = append_event(
        db_session,
        deal_id=deal_row.id,
        event_type="freelancer_check_in",
        payload={"message": "Work in progress"},
        actor_id=FREELANCER_ID,
    )
    ev.created_at = datetime(2026, 12, 5, 23, 30, tzinfo=UTC)
    db_session.flush()

    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
    facts = detect_abandonment(db_session, deal_row.id, m1.id, now_after)
    assert facts is not None
    assert facts.last_freelancer_ref == f"E{ev.seq}"
    assert facts.last_freelancer_activity_on == date(2026, 12, 5)


def test_breach_notice_paragraphs_strip_inline_refs(db_session: Session) -> None:
    """Stored breach notice paragraphs have inline refs stripped."""
    deal_row, m1 = make_funded_deal(db_session)
    now_after = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    model_reply = {
        "subject": "Breach Notice: milestone 1 (clause 6, abandonment)",
        "paragraphs": [
            {
                "text": "Under Clause 6 [C6], the freelancer has abandoned the milestone (M1).",
                "refs": ["C6", "M1"],
            },
        ],
    }
    fake_llm = FakeLLMClient([json.dumps(model_reply)])
    doc = create_breach_notice(
        client=fake_llm,
        session=db_session,
        deal_id=deal_row.id,
        milestone_id=m1.id,
        user_id=CLIENT_ID,
        now=now_after,
    )

    stored_text = doc.content["paragraphs"][0]["text"]
    assert stored_text == "Under Clause 6, the freelancer has abandoned the milestone."
    assert "[C6]" not in stored_text
    assert "(M1)" not in stored_text
    assert doc.content["paragraphs"][0]["refs"] == ["C6", "M1"]
