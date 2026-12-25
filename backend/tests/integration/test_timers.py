"""Integration tests for scheduled and on-read milestone timers."""

from datetime import date, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Deal as DealRow
from app.db.models import EventRow, LedgerTransactionRow, MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, DealStatus, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.schemas.api import BalancesOut
from app.services.change_requests import create_change_request
from app.services.contracts import accept_version, create_deal
from app.services.demo_seed import seed_abandoned_demo_deal
from app.services.events import verify_deal_chain
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from app.services.submissions import create_submission
from app.services.timers import run_timers
from tests.integration.conftest import FIXED_NOW, as_user


def _backdate_new_events(
    session: Session,
    deal_id: UUID,
    after_seq: int,
    when: datetime,
) -> int:
    """Set created_at on events with seq > after_seq and return the max seq."""
    session.execute(
        update(EventRow)
        .where(EventRow.deal_id == deal_id, EventRow.seq > after_seq)
        .values(created_at=when)
    )
    session.flush()
    max_seq = session.execute(
        select(func.max(EventRow.seq)).where(EventRow.deal_id == deal_id)
    ).scalar()
    return max_seq if max_seq is not None else after_seq


def _create_locked_funded_deal(
    session: Session,
    *,
    now: datetime,
    due_date: date,
    price_amount: int = 50_000,
    created_days_ago: int = 20,
    funded_days_ago: int = 15,
) -> tuple[DealRow, MilestoneRow, int]:
    """Create a locked, funded single-milestone deal with back-dated events."""
    seed_users(session)
    created_at = now - timedelta(days=created_days_ago)
    funded_at = now - timedelta(days=funded_days_ago)

    deal = Deal(
        title="Timer test deal",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Deliverable",
                done_when=("Passes integration checks",),
                price=Money(price_amount, Currency.JPY),
                due_date=due_date,
            ),
        ),
    )

    last_seq = 0
    deal_row = create_deal(
        session,
        CLIENT_ID,
        FREELANCER_ID,
        deal,
        created_at,
        clarity_required=False,
    )
    accept_version(
        session,
        deal_row.id,
        FREELANCER_ID,
        1,
        contract_hash(deal),
        created_at,
    )
    last_seq = _backdate_new_events(session, deal_row.id, last_seq, created_at)

    top_up(session, deal_row.id, CLIENT_ID, price_amount, SimulatedPaymentProvider())
    last_seq = _backdate_new_events(session, deal_row.id, last_seq, created_at)

    m_row = session.execute(
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position.asc())
    ).scalar_one()

    perform_action(session, deal_row.id, m_row.id, Action.FUND, CLIENT_ID, funded_at)
    last_seq = _backdate_new_events(session, deal_row.id, last_seq, funded_at)
    return deal_row, m_row, last_seq


def test_auto_release_after_8_days(db_session: Session) -> None:
    """A submitted milestone 8 days after submission is paid by the system."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )

    submitted_at = FIXED_NOW - timedelta(days=8)
    create_submission(
        db_session,
        deal_row.id,
        m_row.id,
        user_id=FREELANCER_ID,
        note="Round 1 deliverable",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, submitted_at)

    report = run_timers(db_session, now=FIXED_NOW)
    assert report.auto_released == [m_row.id]
    assert report.ghosted == []

    db_session.refresh(m_row)
    db_session.refresh(deal_row)
    assert m_row.status == MilestoneStatus.PAID
    assert deal_row.status == DealStatus.COMPLETED

    balances = BalancesOut.from_deal(db_session, deal_row)
    assert balances.freelancer_wallet == 50_000
    assert balances.escrow[m_row.id] == 0

    events = list(
        db_session.execute(
            select(EventRow).where(EventRow.deal_id == deal_row.id).order_by(EventRow.seq.asc())
        )
        .scalars()
        .all()
    )
    auto_events = [ev for ev in events if ev.event_type == "milestone_auto_release"]
    assert len(auto_events) == 1
    assert auto_events[0].actor_id is None
    assert auto_events[0].payload["milestone_id"] == str(m_row.id)

    verify_deal_chain(db_session, deal_row.id)


def test_auto_release_not_due_at_6_days(db_session: Session) -> None:
    """At 6 days after submission, auto-release does not run."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )

    submitted_at = FIXED_NOW - timedelta(days=6)
    create_submission(
        db_session,
        deal_row.id,
        m_row.id,
        user_id=FREELANCER_ID,
        note="Submitted 6 days ago",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, submitted_at)

    report = run_timers(db_session, now=FIXED_NOW)
    assert report.auto_released == []
    assert report.ghosted == []

    db_session.refresh(m_row)
    assert m_row.status == MilestoneStatus.SUBMITTED

    balances = BalancesOut.from_deal(db_session, deal_row)
    assert balances.freelancer_wallet == 0
    assert balances.escrow[m_row.id] == 50_000


def test_revision_and_newer_round_use_latest_round_time(db_session: Session) -> None:
    """Milestones in revision do not auto-release, and re-submission resets the clock."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=10)).date(),
    )

    round1_at = FIXED_NOW - timedelta(days=10)
    create_submission(
        db_session,
        deal_row.id,
        m_row.id,
        user_id=FREELANCER_ID,
        note="Round 1",
        now=round1_at,
    )
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, round1_at)

    revision_at = FIXED_NOW - timedelta(days=8)
    perform_action(
        db_session,
        deal_row.id,
        m_row.id,
        Action.REQUEST_REVISION,
        CLIENT_ID,
        revision_at,
    )
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, revision_at)

    # In revision: not auto-released even though round 1 was 10 days ago
    report_rev = run_timers(db_session, now=FIXED_NOW)
    assert report_rev.auto_released == []
    assert report_rev.ghosted == []
    db_session.refresh(m_row)
    assert m_row.status == MilestoneStatus.REVISION

    # Round 2 submitted 3 days ago: uses latest round's time, so not due yet
    round2_at = FIXED_NOW - timedelta(days=3)
    create_submission(
        db_session,
        deal_row.id,
        m_row.id,
        user_id=FREELANCER_ID,
        note="Round 2",
        now=round2_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, round2_at)

    report_round2 = run_timers(db_session, now=FIXED_NOW)
    assert report_round2.auto_released == []
    assert report_round2.ghosted == []
    db_session.refresh(m_row)
    assert m_row.status == MilestoneStatus.SUBMITTED

    # 7 days after round 2: now due and auto-released
    report_due = run_timers(db_session, now=FIXED_NOW + timedelta(days=4))
    assert report_due.auto_released == [m_row.id]
    db_session.refresh(m_row)
    assert m_row.status == MilestoneStatus.PAID


def test_ghosting_demo_seed_abandoned_milestone(db_session: Session) -> None:
    """The abandoned milestone from the demo seed becomes ghosted with ghosted_at set."""
    settings = Settings(_env_file=None, app_env="test")
    deal_id = seed_abandoned_demo_deal(db_session, settings, now=FIXED_NOW)

    milestones = list(
        db_session.execute(
            select(MilestoneRow)
            .where(MilestoneRow.deal_id == deal_id)
            .order_by(MilestoneRow.position.asc())
        )
        .scalars()
        .all()
    )
    m2_row = milestones[1]

    report = run_timers(db_session, now=FIXED_NOW)
    assert report.auto_released == []
    assert report.ghosted == [m2_row.id]

    db_session.refresh(m2_row)
    assert m2_row.status == MilestoneStatus.GHOSTED
    assert m2_row.ghosted_at == FIXED_NOW
    verify_deal_chain(db_session, deal_id)


def test_ghosting_skips_milestone_with_recent_freelancer_activity(db_session: Session) -> None:
    """A funded milestone past due date stays funded if freelancer acted since due date."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW - timedelta(days=8)).date(),
    )

    recent_at = FIXED_NOW - timedelta(days=2)
    create_change_request(
        db_session,
        deal_row.id,
        m_row.id,
        FREELANCER_ID,
        "Wrapping up final changes now.",
        recent_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, recent_at)

    report = run_timers(db_session, now=FIXED_NOW)
    assert report.auto_released == []
    assert report.ghosted == []

    db_session.refresh(m_row)
    assert m_row.status == MilestoneStatus.FUNDED
    assert m_row.ghosted_at is None


def test_running_timers_twice_changes_nothing_second_time(db_session: Session) -> None:
    """Running run_timers twice is idempotent and writes no duplicate events or postings."""
    seed_users(db_session)
    created_at = FIXED_NOW - timedelta(days=20)
    funded_at = FIXED_NOW - timedelta(days=15)
    submitted_at = FIXED_NOW - timedelta(days=8)

    deal = Deal(
        title="Idempotency deal",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Milestone 1",
                done_when=("Delivered",),
                price=Money(40_000, Currency.JPY),
                due_date=(FIXED_NOW + timedelta(days=5)).date(),
            ),
            Milestone(
                title="Milestone 2",
                done_when=("Delivered",),
                price=Money(60_000, Currency.JPY),
                due_date=(FIXED_NOW - timedelta(days=5)).date(),
            ),
        ),
    )

    last_seq = 0
    deal_row = create_deal(
        db_session,
        CLIENT_ID,
        FREELANCER_ID,
        deal,
        created_at,
        clarity_required=False,
    )
    accept_version(
        db_session,
        deal_row.id,
        FREELANCER_ID,
        1,
        contract_hash(deal),
        created_at,
    )
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, created_at)

    top_up(db_session, deal_row.id, CLIENT_ID, 100_000, SimulatedPaymentProvider())
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, created_at)

    milestones = list(
        db_session.execute(
            select(MilestoneRow)
            .where(MilestoneRow.deal_id == deal_row.id)
            .order_by(MilestoneRow.position.asc())
        )
        .scalars()
        .all()
    )
    m1, m2 = milestones[0], milestones[1]

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, funded_at)
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, funded_at)
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, funded_at)

    create_submission(
        db_session,
        deal_row.id,
        m1.id,
        user_id=FREELANCER_ID,
        note="M1 work",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, submitted_at)

    first = run_timers(db_session, now=FIXED_NOW)
    assert first.auto_released == [m1.id]
    assert first.ghosted == [m2.id]

    event_count_after_first = len(
        db_session.execute(select(EventRow).where(EventRow.deal_id == deal_row.id)).scalars().all()
    )
    tx_count_after_first = len(
        db_session.execute(
            select(LedgerTransactionRow).where(LedgerTransactionRow.deal_id == deal_row.id)
        )
        .scalars()
        .all()
    )

    second = run_timers(db_session, now=FIXED_NOW)
    assert second.auto_released == []
    assert second.ghosted == []

    event_count_after_second = len(
        db_session.execute(select(EventRow).where(EventRow.deal_id == deal_row.id)).scalars().all()
    )
    tx_count_after_second = len(
        db_session.execute(
            select(LedgerTransactionRow).where(LedgerTransactionRow.deal_id == deal_row.id)
        )
        .scalars()
        .all()
    )
    assert event_count_after_second == event_count_after_first
    assert tx_count_after_second == tx_count_after_first
    verify_deal_chain(db_session, deal_row.id)


def test_deal_id_limits_run_to_one_deal(db_session: Session) -> None:
    """Passing deal_id restricts run_timers to that deal only."""
    submitted_at = FIXED_NOW - timedelta(days=8)

    deal_a, m_a, seq_a = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )
    create_submission(
        db_session,
        deal_a.id,
        m_a.id,
        user_id=FREELANCER_ID,
        note="Deal A submission",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_a.id, seq_a, submitted_at)

    deal_b, m_b, seq_b = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )
    create_submission(
        db_session,
        deal_b.id,
        m_b.id,
        user_id=FREELANCER_ID,
        note="Deal B submission",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_b.id, seq_b, submitted_at)

    report = run_timers(db_session, now=FIXED_NOW, deal_id=deal_a.id)
    assert report.auto_released == [m_a.id]
    assert report.ghosted == []

    db_session.refresh(m_a)
    db_session.refresh(m_b)
    assert m_a.status == MilestoneStatus.PAID
    assert m_b.status == MilestoneStatus.SUBMITTED


def test_get_deal_applies_due_auto_release(client: TestClient, db_session: Session) -> None:
    """GET /deals/{id} triggers due auto-release before returning the deal."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )
    submitted_at = FIXED_NOW - timedelta(days=8)
    create_submission(
        db_session,
        deal_row.id,
        m_row.id,
        user_id=FREELANCER_ID,
        note="Ready for review",
        now=submitted_at,
    )
    _backdate_new_events(db_session, deal_row.id, last_seq, submitted_at)
    db_session.flush()

    resp = client.get(f"/deals/{deal_row.id}", headers=as_user(CLIENT_ID))
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["milestones"][0]["status"] == "paid"

    bal_resp = client.get(f"/deals/{deal_row.id}/balances", headers=as_user(FREELANCER_ID))
    assert bal_resp.status_code == 200
    assert bal_resp.json()["freelancer_wallet"] == 50_000
    assert bal_resp.json()["escrow"][str(m_row.id)] == 0

    ver_resp = client.get(f"/deals/{deal_row.id}/events/verify", headers=as_user(CLIENT_ID))
    assert ver_resp.status_code == 200
    assert ver_resp.json() == {"valid": True}


def test_get_deal_continues_when_timers_fail(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Errors from run_timers are logged and do not break GET /deals/{id}."""
    deal_row, _, _ = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW + timedelta(days=5)).date(),
    )
    db_session.flush()

    def _boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("app.api.deals.run_timers", _boom)

    resp = client.get(f"/deals/{deal_row.id}", headers=as_user(CLIENT_ID))
    assert resp.status_code == 200
    assert resp.json()["id"] == str(deal_row.id)


def test_extend_gives_the_freelancer_a_new_grace_period(db_session: Session) -> None:
    """After 'extend', the milestone must not be ghosted again at once (clause 6, D29)."""
    deal_row, m_row, last_seq = _create_locked_funded_deal(
        db_session,
        now=FIXED_NOW,
        due_date=(FIXED_NOW - timedelta(days=10)).date(),
    )
    assert run_timers(db_session, now=FIXED_NOW).ghosted == [m_row.id]
    last_seq = _backdate_new_events(db_session, deal_row.id, last_seq, FIXED_NOW)

    perform_action(db_session, deal_row.id, m_row.id, Action.EXTEND, CLIENT_ID, FIXED_NOW)
    _backdate_new_events(db_session, deal_row.id, last_seq, FIXED_NOW)

    # The default grace period is 3 days, counted from the extension.
    assert run_timers(db_session, now=FIXED_NOW + timedelta(days=2)).ghosted == []
    assert run_timers(db_session, now=FIXED_NOW + timedelta(days=3)).ghosted == [m_row.id]
