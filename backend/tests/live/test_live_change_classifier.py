"""Live integration test for change request classification against local Ollama."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.features.change_classifier import classify_change
from app.ai.providers.ollama import OllamaClient
from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.change_request import ChangeLabel
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.services.change_requests import create_change_request
from app.services.contracts import accept_version, create_deal

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the test session."""
    seed_users(db_session)


def make_locked_logo_deal(session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper creating a locked deal with a logo design milestone."""
    deal = Deal(
        title="Logo project",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(
            Milestone(
                title="Logo design",
                done_when=("3 logo options as PNG", "Final logo as SVG"),
                price=Money(1_500_000, Currency.INR),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestone_row = session.execute(stmt).scalar_one()
    return deal_row, milestone_row


@pytest.mark.live
def test_live_change_classification_with_ollama(db_session: Session) -> None:
    """Live test running change request classification through local Ollama."""
    deal_row, milestone_row = make_locked_logo_deal(db_session)
    cr = create_change_request(
        db_session,
        deal_row.id,
        milestone_row.id,
        CLIENT_ID,
        "Please change the logo colour from red to blue",
        NOW,
    )

    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=120,
    )
    try:
        result_cr = classify_change(
            client=client,
            session=db_session,
            change_request_id=cr.id,
            today=TODAY,
            user_id=CLIENT_ID,
        )
        assert result_cr.ai_label in (ChangeLabel.REVISION, ChangeLabel.NEW_WORK)
    finally:
        client.close()
