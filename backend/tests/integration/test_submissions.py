"""Integration tests for milestone deliverable submission service."""

import hashlib
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow, SubmissionRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action, TransitionError
from app.domain.submission import TextStatus
from app.services.contracts import AccessDenied, accept_version, create_deal
from app.services.events import load_chain, verify_deal_chain
from app.services.file_text import FileRejected
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import (
    create_submission,
    list_submissions,
)

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "submissions"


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


def make_funded_jpy_milestone(session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper to create a locked deal with a funded JPY milestone."""
    seed_users(session)
    deal = make_jpy_deal()
    deal_row = create_deal(session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(session, deal_row.id, CLIENT_ID, 100_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = session.execute(stmt).scalars().one()

    perform_action(session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    return deal_row, m1


def test_freelancer_submits_note_link_and_files(db_session: Session) -> None:
    """Test freelancer submitting note, link, and files persists rows and writes event."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)
    pdf_bytes = (FIXTURES_DIR / "fake_text.pdf").read_bytes()

    sub = create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="Here is my work",
        links=["https://github.com/example/repo"],
        files=[("logo.pdf", pdf_bytes)],
        now=NOW,
    )

    assert sub.round == 1
    assert sub.note == "Here is my work"
    assert sub.links == ["https://github.com/example/repo"]
    assert len(sub.files) == 1

    file_row = sub.files[0]
    assert file_row.filename == "logo.pdf"
    assert file_row.text_status == TextStatus.OK
    assert file_row.text is not None and "Fake logo delivered" in file_row.text
    assert file_row.sha256 == hashlib.sha256(pdf_bytes).hexdigest()
    assert file_row.size_bytes == len(pdf_bytes)
    assert file_row.page_count == 1

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.SUBMITTED
    assert m1.has_submission is True

    chain = load_chain(db_session, deal_row.id)
    sub_events = [e for e in chain if e.event_type == "submission_created"]
    assert len(sub_events) == 1

    ev = sub_events[0]
    assert ev.payload["submission_id"] == str(sub.id)
    assert ev.payload["milestone_id"] == str(m1.id)
    assert ev.payload["round"] == 1
    assert ev.payload["links"] == 1
    assert ev.payload["files"] == [
        {
            "filename": "logo.pdf",
            "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
            "size_bytes": len(pdf_bytes),
            "text_status": "ok",
        }
    ]
    # Verify no file text, raw data, or note in event payload
    assert "note" not in ev.payload
    assert "text" not in ev.payload
    assert "data" not in ev.payload
    for f in ev.payload["files"]:
        assert "text" not in f
        assert "data" not in f

    verify_deal_chain(db_session, deal_row.id)


def test_round_increments_after_revision(db_session: Session) -> None:
    """Test that round number increments when submitting after client requested revision."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)

    sub1 = create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="First delivery",
        now=NOW,
    )
    assert sub1.round == 1

    # Client requests revision
    perform_action(db_session, deal_row.id, m1.id, Action.REQUEST_REVISION, CLIENT_ID, NOW)
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.REVISION

    # Freelancer submits revision
    sub2 = create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="Second delivery after revision",
        now=NOW,
    )
    assert sub2.round == 2

    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.SUBMITTED

    subs = list_submissions(db_session, deal_row.id, m1.id, FREELANCER_ID)
    assert len(subs) == 2
    assert subs[0].round == 2
    assert subs[1].round == 1


def test_client_cannot_submit(db_session: Session) -> None:
    """Test that client cannot submit work for a milestone."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)

    with pytest.raises(AccessDenied, match="Only the freelancer can submit work"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=CLIENT_ID,
            note="Client attempting submission",
            now=NOW,
        )


def test_empty_submission_rejected(db_session: Session) -> None:
    """Test that a submission with no note, links, or files is rejected."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)

    with pytest.raises(ValueError, match="Send a note, a link or a file"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            note=None,
            links=[],
            files=[],
            now=NOW,
        )

    with pytest.raises(ValueError, match="Send a note, a link or a file"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            note="   ",
            links=[],
            files=[],
            now=NOW,
        )


def test_bad_file_rejects_whole_submission(db_session: Session) -> None:
    """Test that an invalid file aborts the entire submission without mutating milestone."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)

    with pytest.raises(FileRejected):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            note="Submission with malware",
            files=[("exploit.exe", b"MZ\x00\x00\x00")],
            now=NOW,
        )

    # Verify no rows written
    subs = (
        db_session.execute(select(SubmissionRow).where(SubmissionRow.milestone_id == m1.id))
        .scalars()
        .all()
    )
    assert len(subs) == 0

    # Milestone status unchanged
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.FUNDED
    assert m1.has_submission is False


def test_link_must_be_http(db_session: Session) -> None:
    """Test that links must begin with http:// or https:// and have a host."""
    deal_row, m1 = make_funded_jpy_milestone(db_session)

    with pytest.raises(ValueError, match="must start with http:// or https://"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            links=["ftp://files.example.com/item.zip"],
            now=NOW,
        )

    with pytest.raises(ValueError, match="must start with http:// or https://"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            links=["javascript:alert(1)"],
            now=NOW,
        )

    with pytest.raises(ValueError, match="must start with http:// or https://"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            links=["http://"],
            now=NOW,
        )


def test_cannot_submit_unfunded_milestone(db_session: Session) -> None:
    """Test that a milestone in draft status cannot receive a submission."""
    seed_users(db_session)
    deal = make_jpy_deal()
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    assert m1.status == MilestoneStatus.DRAFT

    with pytest.raises(TransitionError, match="Cannot submit a milestone that is draft"):
        create_submission(
            db_session,
            deal_row.id,
            m1.id,
            user_id=FREELANCER_ID,
            note="Premature submission",
            now=NOW,
        )
