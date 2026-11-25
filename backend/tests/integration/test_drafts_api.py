"""Integration tests for agent drafts API endpoints."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import AgentDraftRow, MilestoneRow
from app.db.models import Deal as DealRow
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.services.agent_drafts import approve_draft, create_draft, reject_draft
from app.services.contracts import accept_version, create_deal
from tests.integration.conftest import as_user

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


def setup_locked_deal(session: Session) -> tuple[DealRow, MilestoneRow]:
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


def test_approve_draft_200(client: TestClient, db_session: Session) -> None:
    """Approving draft via API returns 200 with approved draft and updated content."""
    deal_row, _ = setup_locked_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Original reminder text"},
        source=DraftSource.AGENT,
    )
    db_session.commit()

    response = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/approve",
        headers=as_user(CLIENT_ID),
        json={"edited_text": "Approved and edited reminder text"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(draft.id)
    assert data["status"] == "approved"
    assert data["result_ref"] is not None
    assert data["result_ref"].startswith("event:")
    assert data["decided_at"] is not None
    assert data["content"]["text"] == "Approved and edited reminder text"
    assert data["content"]["edited"] is True


def test_reject_draft_200(client: TestClient, db_session: Session) -> None:
    """Rejecting draft via API returns 200 with rejected status."""
    deal_row, _ = setup_locked_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder text"},
        source=DraftSource.AGENT,
    )
    db_session.commit()

    response = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/reject",
        headers=as_user(CLIENT_ID),
        json={"note": "Rejected because client called directly"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(draft.id)
    assert data["status"] == "rejected"
    assert data["decided_at"] is not None
    assert data["result_ref"] is None


def test_approve_twice_returns_409(client: TestClient, db_session: Session) -> None:
    """Approving an already decided draft returns 409 Conflict."""
    deal_row, _ = setup_locked_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder text"},
        source=DraftSource.AGENT,
    )
    db_session.commit()

    # First approval succeeds
    res1 = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/approve",
        headers=as_user(CLIENT_ID),
        json={"edited_text": None},
    )
    assert res1.status_code == 200

    # Second approval fails with 409 Conflict
    res2 = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/approve",
        headers=as_user(CLIENT_ID),
        json={"edited_text": None},
    )
    assert res2.status_code == 409
    assert "already decided" in res2.json()["detail"]


def test_another_user_cannot_decide_returns_403(
    client: TestClient,
    db_session: Session,
) -> None:
    """Only for_user_id can decide; counterparty or admin receives 403 Forbidden."""
    deal_row, _ = setup_locked_deal(db_session)

    draft = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder text"},
        source=DraftSource.AGENT,
    )
    db_session.commit()

    # Freelancer tries to approve client's draft
    res1 = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/approve",
        headers=as_user(FREELANCER_ID),
        json={"edited_text": None},
    )
    assert res1.status_code == 403
    assert "Only client can decide this draft" in res1.json()["detail"]

    # Admin tries to reject client's draft
    res2 = client.post(
        f"/deals/{deal_row.id}/drafts/{draft.id}/reject",
        headers=as_user(ADMIN_ID),
        json={"note": "Admin intervention"},
    )
    assert res2.status_code == 403
    assert "Only client can decide this draft" in res2.json()["detail"]

    # Verify draft remains pending
    db_session.refresh(draft)
    assert draft.status == DraftStatus.PENDING


def test_list_drafts_filter_by_status(client: TestClient, db_session: Session) -> None:
    """Listing drafts filters by status and returns only drafts for current user."""
    deal_row, _ = setup_locked_deal(db_session)

    # Draft 1: Pending
    draft1 = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder 1"},
        source=DraftSource.AGENT,
    )
    # Draft 2: Approved
    draft2 = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder 2"},
        source=DraftSource.AGENT,
    )
    approve_draft(db_session, deal_row.id, draft2.id, user_id=CLIENT_ID, now=NOW)

    # Draft 3: Rejected
    draft3 = create_draft(
        db_session,
        deal_row.id,
        kind=DraftKind.REMINDER,
        for_user_id=CLIENT_ID,
        content={"to_user_id": str(FREELANCER_ID), "text": "Reminder 3"},
        source=DraftSource.MCP,
    )
    reject_draft(db_session, deal_row.id, draft3.id, user_id=CLIENT_ID, note="No", now=NOW)

    db_session.commit()

    # Filter by pending
    res_pending = client.get(
        f"/deals/{deal_row.id}/drafts?status=pending",
        headers=as_user(CLIENT_ID),
    )
    assert res_pending.status_code == 200
    pending_items = res_pending.json()
    assert len(pending_items) == 1
    assert pending_items[0]["id"] == str(draft1.id)
    assert pending_items[0]["status"] == "pending"

    # Filter by approved
    res_approved = client.get(
        f"/deals/{deal_row.id}/drafts?status=approved",
        headers=as_user(CLIENT_ID),
    )
    assert res_approved.status_code == 200
    approved_items = res_approved.json()
    assert len(approved_items) == 1
    assert approved_items[0]["id"] == str(draft2.id)
    assert approved_items[0]["status"] == "approved"

    # Filter by rejected
    res_rejected = client.get(
        f"/deals/{deal_row.id}/drafts?status=rejected",
        headers=as_user(CLIENT_ID),
    )
    assert res_rejected.status_code == 200
    rejected_items = res_rejected.json()
    assert len(rejected_items) == 1
    assert rejected_items[0]["id"] == str(draft3.id)
    assert rejected_items[0]["status"] == "rejected"

    # No filter: returns all 3
    res_all = client.get(
        f"/deals/{deal_row.id}/drafts",
        headers=as_user(CLIENT_ID),
    )
    assert res_all.status_code == 200
    all_items = res_all.json()
    assert len(all_items) == 3
