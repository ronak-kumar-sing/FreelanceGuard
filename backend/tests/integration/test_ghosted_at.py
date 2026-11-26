"""Integration test for setting ghosted_at timestamp on MARK_GHOSTED."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
GHOSTED_TIME = datetime(2026, 12, 10, 14, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def test_mark_ghosted_sets_ghosted_at(db_session: Session) -> None:
    """Performing MARK_GHOSTED action sets ghosted_at on the milestone row."""
    deal = Deal(
        title="Ghosted milestone test project",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="API deliverable",
                done_when=("Endpoints tested",),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 5),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = select(MilestoneRow).where(MilestoneRow.deal_id == deal_row.id)
    milestone = db_session.execute(stmt).scalar_one()
    milestone.status = MilestoneStatus.FUNDED
    db_session.flush()

    assert milestone.ghosted_at is None

    updated = perform_action(
        db_session,
        deal_row.id,
        milestone.id,
        Action.MARK_GHOSTED,
        user_id=None,
        now=GHOSTED_TIME,
    )

    assert updated.status == MilestoneStatus.GHOSTED
    assert updated.ghosted_at == GHOSTED_TIME
