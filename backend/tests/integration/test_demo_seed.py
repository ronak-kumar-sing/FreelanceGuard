"""Integration tests for the demo seed service."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Deal as DealRow
from app.db.models import EventRow, MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID
from app.domain.deal import MilestoneStatus
from app.domain.money import Currency
from app.schemas.api import BalancesOut
from app.services.breach import detect_abandonment
from app.services.demo_seed import seed_abandoned_demo_deal
from app.services.events import verify_deal_chain
from app.services.rescue import can_start_rescue

FIXED_NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def test_seed_abandoned_demo_deal(db_session: Session) -> None:
    """Verify that seed_abandoned_demo_deal sets up an abandoned deal correctly."""
    settings = Settings(_env_file=None, app_env="test")

    deal_id = seed_abandoned_demo_deal(db_session, settings, now=FIXED_NOW)
    assert isinstance(deal_id, UUID)

    deal = db_session.get(DealRow, deal_id)
    assert deal is not None

    m_stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(db_session.execute(m_stmt).scalars().all())
    assert len(milestones) == 2
    m1_row, m2_row = milestones[0], milestones[1]

    # 1. detect_abandonment for milestone 2 is not None
    abandonment = detect_abandonment(db_session, deal_id, m2_row.id, now=FIXED_NOW)
    assert abandonment is not None
    assert abandonment.milestone_id == m2_row.id

    # 2. milestone 1 is paid
    assert m1_row.status == MilestoneStatus.PAID
    assert m2_row.status == MilestoneStatus.FUNDED

    # 3. the ledger balances
    balances = BalancesOut.from_deal(db_session, deal)
    assert balances.currency == Currency.JPY
    assert balances.client_wallet == 0
    assert balances.freelancer_wallet == 50_000
    assert balances.escrow[m1_row.id] == 0
    assert balances.escrow[m2_row.id] == 80_000

    # 4. verify_chain is valid
    verify_deal_chain(db_session, deal_id)

    # 5. can_start_rescue does not raise for Asha
    assert can_start_rescue(db_session, deal_id, user_id=CLIENT_ID, now=FIXED_NOW) is True

    # 6. event timestamps are correctly back-dated
    events_stmt = select(EventRow).where(EventRow.deal_id == deal_id).order_by(EventRow.seq.asc())
    events = list(db_session.execute(events_stmt).scalars().all())
    assert len(events) > 0

    m2_due_start = datetime(
        m2_row.due_date.year,
        m2_row.due_date.month,
        m2_row.due_date.day,
        0,
        0,
        0,
        tzinfo=UTC,
    )

    for ev in events:
        ev_dt = (
            ev.created_at.astimezone(UTC)
            if ev.created_at.tzinfo is not None
            else ev.created_at.replace(tzinfo=UTC)
        )
        assert ev_dt <= FIXED_NOW
        if ev.actor_id == FREELANCER_ID:
            assert ev_dt < m2_due_start


def test_seed_abandoned_demo_deal_refuses_in_production(db_session: Session) -> None:
    """Verify that seed_abandoned_demo_deal raises RuntimeError in production."""
    prod_settings = Settings(_env_file=None, app_env="prod")

    with pytest.raises(RuntimeError, match="The demo seed never runs in production"):
        seed_abandoned_demo_deal(db_session, prod_settings, now=FIXED_NOW)
