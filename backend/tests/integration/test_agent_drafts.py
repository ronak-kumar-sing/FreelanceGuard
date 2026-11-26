"""Integration tests for agent drafts service and lifecycle."""

import uuid
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import AgentDraftRow, ChangeRequestRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.change_request import ChangeRequestStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, DealStatus, Milestone
from app.domain.money import Currency, Money
from app.services.agent_drafts import (
    approve_draft,
    create_draft,
    list_drafts,
    reject_draft,
)
from app.services.contracts import AccessDenied, ContractError, accept_version, create_deal
from app.services.events import load_chain, verify_deal_chain

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_jpy_deal() -> Deal:
    """Create standard fake JPY deal with one milestone."""
    return Deal(
        title="Tokyo cafe branding",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Logo design",
                done_when=("Concept sketches", "Final vector logo"),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
        ),
    )


@pytest.fixture(autouse=True)
def setup_seed_and_tables(db_session: Session) -> None:
    """Ensure seed users and tables exist in the test session."""
    Base.metadata.create_all(
        bind=db_session.get_bind(),
        tables=[AgentDraftRow.__table__],
        checkfirst=True,
    )
    seed_users(db_session)


def make_locked_jpy_deal(session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper to create a locked deal with milestone 1."""
    deal = make_jpy_deal()
    deal_row = create_deal(session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = session.execute(stmt).scalars().one()
    return deal_row, m1


def test_create_draft_writes_event_without_text(db_session: Session) -> None:
    """Creating a draft writes draft_created event without draft text in payload."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    secret_text = "Highly confidential reminder message"
    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": secret_text},
        source=DraftSource.AGENT,
    )

    assert draft.status == DraftStatus.PENDING
    assert draft.for_user_id == CLIENT_ID

    chain = load_chain(db_session, deal_row.id)
    created_events = [e for e in chain if e.event_type == "draft_created"]
    assert len(created_events) == 1

    ev = created_events[0]
    assert ev.payload["draft_id"] == str(draft.id)
    assert ev.payload["kind"] == "reminder"
    assert ev.payload["for_user_id"] == str(CLIENT_ID)
    assert ev.payload["source"] == "agent"

    # Strictly check that secret text or content is never present in event
    assert "text" not in ev.payload
    assert "content" not in ev.payload
    assert secret_text not in str(ev.payload)

    verify_deal_chain(db_session, deal_row.id)


def test_reminder_to_self_or_stranger_rejected(db_session: Session) -> None:
    """Reminders addressed to oneself or to strangers are rejected."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    # Reminding oneself as client
    with pytest.raises(ValueError, match="reminder to yourself"):
        create_draft(
            db_session,
            deal_row.id,
            kind=DraftKind.REMINDER,
            for_user_id=CLIENT_ID,
            content={"to_user_id": str(CLIENT_ID), "text": "Reminder to self"},
            source=DraftSource.AGENT,
        )

    # Reminding oneself as freelancer
    with pytest.raises(ValueError, match="reminder to yourself"):
        create_draft(
            db_session,
            deal_row.id,
            kind=DraftKind.REMINDER,
            for_user_id=FREELANCER_ID,
            content={"to_user_id": str(FREELANCER_ID), "text": "Reminder to self"},
            source=DraftSource.AGENT,
        )

    # Reminding a stranger
    stranger_id = uuid.uuid4()
    with pytest.raises(ValueError, match="counterparty"):
        create_draft(
            db_session,
            deal_row.id,
            kind=DraftKind.REMINDER,
            for_user_id=CLIENT_ID,
            content={"to_user_id": str(stranger_id), "text": "Reminder to stranger"},
            source=DraftSource.AGENT,
        )


def test_approve_reminder_appends_reminder_sent(db_session: Session) -> None:
    """Approving reminder appends reminder_sent event and records sequence in result_ref."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Please submit deliverable"},
        source=DraftSource.AGENT,
    )

    approved = approve_draft(
        db_session,
        deal_row.id,
        draft.id,
        user_id=CLIENT_ID,
        now=NOW,
    )

    assert approved.status == DraftStatus.APPROVED
    assert approved.decided_at == NOW
    assert approved.result_ref is not None
    assert approved.result_ref.startswith("event:")

    chain = load_chain(db_session, deal_row.id)
    sent_events = [e for e in chain if e.event_type == "reminder_sent"]
    assert len(sent_events) == 1
    sent_ev = sent_events[0]
    assert sent_ev.payload["draft_id"] == str(draft.id)
    assert sent_ev.payload["to_user_id"] == str(FREELANCER_ID)
    assert sent_ev.payload["text"] == "Please submit deliverable"
    assert approved.result_ref == f"event:{sent_ev.seq}"

    app_events = [e for e in chain if e.event_type == "draft_approved"]
    assert len(app_events) == 1
    assert app_events[0].payload["draft_id"] == str(draft.id)
    assert app_events[0].payload["kind"] == "reminder"
    assert app_events[0].payload["edited"] is False

    verify_deal_chain(db_session, deal_row.id)


def test_approve_change_request_creates_it_as_user(db_session: Session) -> None:
    """Approving change request calls create_change_request with approving user as author."""
    deal_row, m1 = make_locked_jpy_deal(db_session)

    cr_text = "Please modify vector colors to navy blue"
    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.CHANGE_REQUEST,
        for_user_id=CLIENT_ID,
        content={"milestone_id": str(m1.id), "text": cr_text},
        source=DraftSource.AGENT,
    )

    approved = approve_draft(
        db_session,
        deal_row.id,
        draft.id,
        user_id=CLIENT_ID,
        now=NOW,
    )

    assert approved.status == DraftStatus.APPROVED
    assert approved.result_ref is not None
    assert approved.result_ref.startswith("change_request:")

    cr_id = UUID(approved.result_ref.split(":")[1])
    cr = db_session.get(ChangeRequestRow, cr_id)
    assert cr is not None
    assert cr.requested_by_id == CLIENT_ID
    assert cr.milestone_id == m1.id
    assert cr.text == cr_text
    assert cr.status == ChangeRequestStatus.PENDING

    verify_deal_chain(db_session, deal_row.id)


def test_approve_with_edited_text(db_session: Session) -> None:
    """Approving draft with edited_text replaces text, marks edited=True, and stores final text."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Original text"},
        source=DraftSource.AGENT,
    )

    edited_msg = "Updated final text by client"
    approved = approve_draft(
        db_session,
        deal_row.id,
        draft.id,
        user_id=CLIENT_ID,
        edited_text=edited_msg,
        now=NOW,
    )

    assert approved.status == DraftStatus.APPROVED
    assert approved.content["text"] == edited_msg
    assert approved.content["edited"] is True

    chain = load_chain(db_session, deal_row.id)
    app_events = [e for e in chain if e.event_type == "draft_approved"]
    assert len(app_events) == 1
    assert app_events[0].payload["edited"] is True

    sent_events = [e for e in chain if e.event_type == "reminder_sent"]
    assert len(sent_events) == 1
    assert sent_events[0].payload["text"] == edited_msg

    verify_deal_chain(db_session, deal_row.id)


def test_invalid_edited_text_keeps_draft_pending(db_session: Session) -> None:
    """Invalid edited_text raises ValueError and keeps the draft pending."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Valid original text"},
        source=DraftSource.AGENT,
    )

    # Empty edited_text
    with pytest.raises(ValueError):
        approve_draft(
            db_session,
            deal_row.id,
            draft.id,
            user_id=CLIENT_ID,
            edited_text="",
            now=NOW,
        )

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING
    assert draft.decided_at is None
    assert draft.result_ref is None
    assert draft.content["text"] == "Valid original text"

    # Too long edited_text for reminder (> 1000)
    with pytest.raises(ValueError):
        approve_draft(
            db_session,
            deal_row.id,
            draft.id,
            user_id=CLIENT_ID,
            edited_text="a" * 1001,
            now=NOW,
        )

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING
    assert draft.decided_at is None


def test_change_request_error_keeps_draft_pending(db_session: Session) -> None:
    """A change request error (deal no longer locked) raises and keeps the draft pending."""
    deal_row, m1 = make_locked_jpy_deal(db_session)
    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.CHANGE_REQUEST,
        for_user_id=CLIENT_ID,
        content={"milestone_id": str(m1.id), "text": "Change something"},
        source=DraftSource.AGENT,
    )
    # The deal is not locked any more when the human clicks approve.
    deal_row.status = DealStatus.CANCELLED
    db_session.flush()

    with pytest.raises(ContractError, match="locked contract"):
        approve_draft(
            db_session,
            deal_row.id,
            draft.id,
            user_id=CLIENT_ID,
            now=NOW,
        )

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING
    assert draft.decided_at is None
    assert draft.result_ref is None


def test_only_for_user_can_decide(db_session: Session) -> None:
    """Only for_user_id can decide; counterparty and admin receive AccessDenied."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder for client to send"},
        source=DraftSource.AGENT,
    )

    # Freelancer attempts to approve
    with pytest.raises(AccessDenied, match="Only client can decide this draft"):
        approve_draft(db_session, deal_row.id, draft.id, user_id=FREELANCER_ID, now=NOW)

    # Admin attempts to approve
    with pytest.raises(AccessDenied, match="Only client can decide this draft"):
        approve_draft(db_session, deal_row.id, draft.id, user_id=ADMIN_ID, now=NOW)

    # Freelancer attempts to reject
    with pytest.raises(AccessDenied, match="Only client can decide this draft"):
        reject_draft(db_session, deal_row.id, draft.id, user_id=FREELANCER_ID, now=NOW)

    # Admin attempts to reject
    with pytest.raises(AccessDenied, match="Only client can decide this draft"):
        reject_draft(db_session, deal_row.id, draft.id, user_id=ADMIN_ID, now=NOW)

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING


def test_cannot_decide_twice(db_session: Session) -> None:
    """A draft cannot be approved or rejected more than once."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder message"},
        source=DraftSource.AGENT,
    )

    approve_draft(db_session, deal_row.id, draft.id, user_id=CLIENT_ID, now=NOW)

    with pytest.raises(ContractError, match="already decided"):
        approve_draft(db_session, deal_row.id, draft.id, user_id=CLIENT_ID, now=NOW)

    with pytest.raises(ContractError, match="already decided"):
        reject_draft(db_session, deal_row.id, draft.id, user_id=CLIENT_ID, now=NOW)


def test_reject_stores_note_not_in_event(db_session: Session) -> None:
    """Rejecting a draft stores the decision note in the table but omits it from the event."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder text"},
        source=DraftSource.AGENT,
    )

    secret_note = "Do not send: resolved in a call"
    rejected = reject_draft(
        db_session,
        deal_row.id,
        draft.id,
        user_id=CLIENT_ID,
        note=secret_note,
        now=NOW,
    )

    assert rejected.status == DraftStatus.REJECTED
    assert rejected.decided_at == NOW
    assert rejected.decision_note == secret_note
    assert rejected.result_ref is None

    chain = load_chain(db_session, deal_row.id)
    rej_events = [e for e in chain if e.event_type == "draft_rejected"]
    assert len(rej_events) == 1
    ev = rej_events[0]
    assert ev.payload["draft_id"] == str(draft.id)
    assert ev.payload["kind"] == "reminder"
    assert "note" not in ev.payload
    assert secret_note not in str(ev.payload)

    verify_deal_chain(db_session, deal_row.id)


def test_list_shows_only_my_drafts(db_session: Session) -> None:
    """Callers see only drafts where they are for_user_id; admins see all; strangers denied."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft_client = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Client reminder"},
        source=DraftSource.AGENT,
    )
    draft_freelancer = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=FREELANCER_ID,
        content={"to_user_id": str(CLIENT_ID), "text": "Freelancer reminder"},
        source=DraftSource.MCP,
    )

    # Client sees only draft_client
    c_list = list_drafts(db_session, deal_row.id, user_id=CLIENT_ID)
    assert len(c_list) == 1
    assert c_list[0].id == draft_client.id

    # Freelancer sees only draft_freelancer
    f_list = list_drafts(db_session, deal_row.id, user_id=FREELANCER_ID)
    assert len(f_list) == 1
    assert f_list[0].id == draft_freelancer.id

    # Admin sees both
    a_list = list_drafts(db_session, deal_row.id, user_id=ADMIN_ID)
    assert len(a_list) == 2
    ids = {d.id for d in a_list}
    assert draft_client.id in ids
    assert draft_freelancer.id in ids

    # Stranger gets AccessDenied
    stranger_id = uuid.uuid4()
    with pytest.raises(AccessDenied, match="not part of this deal"):
        list_drafts(db_session, deal_row.id, user_id=stranger_id)


def test_tampered_content_rejected_at_approval(db_session: Session) -> None:
    """Draft content tampered to an invalid schema raises ValueError upon approval attempt."""
    deal_row, _ = make_locked_jpy_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Original valid reminder"},
        source=DraftSource.AGENT,
    )

    # Tamper with content stored in DB
    draft.content = {"invalid_key": "corrupted", "text": ""}
    db_session.flush()

    with pytest.raises(ValueError):
        approve_draft(
            db_session,
            deal_row.id,
            draft.id,
            user_id=CLIENT_ID,
            now=NOW,
        )

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING
    assert draft.decided_at is None


def test_approve_handover_pack_appends_event(db_session: Session) -> None:
    """Approving a handover pack draft records handover_pack_shared event and result_ref."""
    deal_row, _ = make_locked_jpy_deal(db_session)
    doc_id = uuid.uuid4()

    # M7-09b2 recipient rule
    new_freelancer_id = uuid.uuid4()
    new_user = User(
        id=new_freelancer_id,
        email="rescue-freelancer@example.com",
        display_name="Rescue Freelancer",
        email_verified=True,
    )
    db_session.add(new_user)
    db_session.flush()

    rescue_deal = DealRow(
        id=uuid.uuid4(),
        client_id=CLIENT_ID,
        freelancer_id=new_freelancer_id,
        title="Rescue: Website for a ramen shop",
        country=deal_row.country,
        currency=deal_row.currency,
        status=DealStatus.DRAFT,
        rescued_from_deal_id=deal_row.id,
        created_at=NOW,
    )
    db_session.add(rescue_deal)
    db_session.flush()

    # M7-09b2 recipient rule
    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.HANDOVER_PACK,
        for_user_id=CLIENT_ID,
        content={"document_id": str(doc_id), "to_user_id": str(new_freelancer_id)},
        source=DraftSource.AGENT,
    )

    approved = approve_draft(
        db_session,
        deal_row.id,
        draft.id,
        user_id=CLIENT_ID,
        now=NOW,
    )

    assert approved.status == DraftStatus.APPROVED
    assert approved.result_ref is not None
    assert approved.result_ref.startswith("event:")

    chain = load_chain(db_session, deal_row.id)
    hp_events = [e for e in chain if e.event_type == "handover_pack_shared"]
    assert len(hp_events) == 1
    hp_ev = hp_events[0]
    assert hp_ev.payload["draft_id"] == str(draft.id)
    assert hp_ev.payload["document_id"] == str(doc_id)
    # M7-09b2 recipient rule
    assert hp_ev.payload["to_user_id"] == str(new_freelancer_id)
    assert approved.result_ref == f"event:{hp_ev.seq}"

    verify_deal_chain(db_session, deal_row.id)


def test_supervisor_hardening_checks(db_session: Session) -> None:
    """AI cannot set 'edited', use another deal's milestone, or retarget a reminder."""
    deal_row, m1 = make_locked_jpy_deal(db_session)

    with pytest.raises(ValueError, match="edited"):
        create_draft(
            db_session,
            deal_row.id,
            kind=DraftKind.REMINDER,
            for_user_id=CLIENT_ID,
            content={"to_user_id": str(FREELANCER_ID), "text": "Hi", "edited": True},
            source=DraftSource.AGENT,
        )

    with pytest.raises(ValueError, match="not part of this deal"):
        create_draft(
            db_session,
            deal_row.id,
            kind=DraftKind.CHANGE_REQUEST,
            for_user_id=CLIENT_ID,
            content={"milestone_id": str(uuid.uuid4()), "text": "Change it"},
            source=DraftSource.MCP,
        )

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Please send the logo"},
        source=DraftSource.AGENT,
    )
    draft.content = {"to_user_id": str(uuid.uuid4()), "text": "Please send the logo"}
    db_session.flush()
    with pytest.raises(ValueError, match="counterparty"):
        approve_draft(db_session, deal_row.id, draft.id, user_id=CLIENT_ID, now=NOW)

    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING
    events = [e for e in load_chain(db_session, deal_row.id) if e.event_type == "reminder_sent"]
    assert events == []
