"""Integration tests for finding extraction across deal milestones."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.agent.findings import gather_findings
from app.db.models import (
    Deal as DealRow,
)
from app.db.models import (
    EventRow,
    MilestoneRow,
    SubmissionRow,
)
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_tables_and_seed(db_session: Session) -> None:
    """Ensure required seed users exist."""
    seed_users(db_session)


def make_test_deal(
    db_session: Session,
    due_date: date = date(2026, 12, 15),
    grace_days: int = 3,
    check_in_every_days: int = 7,
    auto_release_days: int = 7,
) -> tuple[DealRow, MilestoneRow]:
    """Helper to create a locked deal with a funded milestone."""
    deal = Deal(
        title="Web design project",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design phase",
                done_when=("Mockups approved",),
                price=Money(50_000, Currency.JPY),
                due_date=due_date,
            ),
        ),
        terms=ContractTerms(
            abandonment_grace_days=grace_days,
            check_in_every_days=check_in_every_days,
            auto_release_days=auto_release_days,
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 50_000, provider)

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


def test_finding_due_soon(db_session: Session) -> None:
    """Milestone due within 2 days generates due_soon finding."""
    deal_row, m1 = make_test_deal(db_session, due_date=date(2026, 12, 15), check_in_every_days=30)
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

    findings = gather_findings(db_session, deal_row.id, CLIENT_ID, now)
    due_soon_findings = [f for f in findings if f.code == "due_soon"]

    assert len(due_soon_findings) == 1
    f = due_soon_findings[0]
    assert f.milestone_id == m1.id
    assert f.numbers["days_left"] == 1
    assert f.numbers["due_date"] == "2026-12-15"


def test_finding_overdue(db_session: Session) -> None:
    """Milestone past due date before abandonment grace generates overdue finding."""
    deal_row, m1 = make_test_deal(
        db_session,
        due_date=date(2026, 12, 15),
        grace_days=3,
        check_in_every_days=30,
    )
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    findings = gather_findings(db_session, deal_row.id, CLIENT_ID, now)
    overdue_findings = [f for f in findings if f.code == "overdue"]

    assert len(overdue_findings) == 1
    f = overdue_findings[0]
    assert f.milestone_id == m1.id
    assert f.numbers["days_late"] == 2
    assert f.numbers["due_date"] == "2026-12-15"


def test_finding_checkin_missed(db_session: Session) -> None:
    """Silence exceeding check_in_every_days generates checkin_missed finding."""
    deal_row, m1 = make_test_deal(
        db_session,
        due_date=date(2026, 12, 30),
        check_in_every_days=7,
    )
    now = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

    findings = gather_findings(db_session, deal_row.id, CLIENT_ID, now)
    checkin_findings = [f for f in findings if f.code == "checkin_missed"]

    assert len(checkin_findings) == 1
    f = checkin_findings[0]
    assert f.milestone_id == m1.id
    assert f.numbers["days_silent"] == 8
    assert f.numbers["check_in_every_days"] == 7


def test_finding_abandonment(db_session: Session) -> None:
    """Milestone past due date and grace period generates abandonment finding."""
    deal_row, m1 = make_test_deal(
        db_session,
        due_date=date(2026, 12, 15),
        grace_days=3,
    )
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)

    findings = gather_findings(db_session, deal_row.id, CLIENT_ID, now)
    abandonment_findings = [f for f in findings if f.code == "abandonment"]

    assert len(abandonment_findings) == 1
    f = abandonment_findings[0]
    assert f.milestone_id == m1.id
    assert f.numbers["days_overdue"] == 4


def test_finding_review_waiting(db_session: Session) -> None:
    """Milestone submitted for 2 or more days generates review_waiting finding for freelancer."""
    deal_row, m1 = make_test_deal(db_session, auto_release_days=7)

    m1.status = MilestoneStatus.SUBMITTED
    submission = SubmissionRow(
        id=uuid4(),
        deal_id=deal_row.id,
        milestone_id=m1.id,
        submitted_by_id=FREELANCER_ID,
        round=1,
        note="Work ready for review",
        links=[],
        created_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    db_session.add(submission)
    db_session.flush()

    now = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    findings = gather_findings(db_session, deal_row.id, FREELANCER_ID, now)
    review_findings = [f for f in findings if f.code == "review_waiting"]

    assert len(review_findings) == 1
    f = review_findings[0]
    assert f.milestone_id == m1.id
    assert f.numbers["days_waiting"] == 3
    assert f.numbers["auto_release_on"] == "2026-12-08"
