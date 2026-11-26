"""Integration tests for rescue confirm and handover API endpoints."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_now
from app.db.models import AgentDraftRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftKind, DraftStatus
from app.services.agent_drafts import approve_draft
from tests.integration.conftest import as_user
from tests.integration.test_rescue_confirm import setup_confirm_deal

NOW = datetime(2030, 6, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


@pytest.fixture(autouse=True)
def override_clock(client: TestClient) -> None:
    """Override get_now dependency to return NOW in 2030."""
    client.app.dependency_overrides[get_now] = lambda: NOW


def test_confirm_endpoint_200(client: TestClient, db_session: Session) -> None:
    """POST /deals/{deal_id}/rescue/{rescue_id}/confirm returns 200 with new_deal_id."""
    old_deal, _, rescue, invite1, _, _ = setup_confirm_deal(db_session)
    db_session.commit()

    response = client.post(
        f"/deals/{old_deal.id}/rescue/{rescue.id}/confirm",
        json={"invite_id": str(invite1.id)},
        headers=as_user(CLIENT_ID),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "confirmed"
    assert data["new_deal_id"] is not None


def test_freelancer_confirming_403(client: TestClient, db_session: Session) -> None:
    """POST /deals/{deal_id}/rescue/{rescue_id}/confirm by freelancer returns 403."""
    old_deal, _, rescue, invite1, _, _ = setup_confirm_deal(db_session)
    db_session.commit()

    response = client.post(
        f"/deals/{old_deal.id}/rescue/{rescue.id}/confirm",
        json={"invite_id": str(invite1.id)},
        headers=as_user(FREELANCER_ID),
    )

    assert response.status_code == 403


def test_handover_endpoint_404_then_200(client: TestClient, db_session: Session) -> None:
    """GET /deals/{new_deal_id}/handover returns 404 before approval and 200 after."""
    old_deal, _, rescue, invite1, new_freelancer_id, _ = setup_confirm_deal(db_session)
    db_session.commit()

    resp_confirm = client.post(
        f"/deals/{old_deal.id}/rescue/{rescue.id}/confirm",
        json={"invite_id": str(invite1.id)},
        headers=as_user(CLIENT_ID),
    )
    assert resp_confirm.status_code == 200
    new_deal_id = resp_confirm.json()["new_deal_id"]

    # 404 prior to handover pack approval
    resp_before = client.get(
        f"/deals/{new_deal_id}/handover",
        headers=as_user(new_freelancer_id),
    )
    assert resp_before.status_code == 404

    # Client approves the handover pack draft
    stmt = select(AgentDraftRow).where(
        AgentDraftRow.deal_id == old_deal.id,
        AgentDraftRow.kind == DraftKind.HANDOVER_PACK,
        AgentDraftRow.status == DraftStatus.PENDING,
    )
    hp_draft = db_session.execute(stmt).scalar_one()

    approve_draft(db_session, old_deal.id, hp_draft.id, user_id=CLIENT_ID, now=NOW)
    db_session.commit()

    # 200 after approval
    resp_after = client.get(
        f"/deals/{new_deal_id}/handover",
        headers=as_user(new_freelancer_id),
    )
    assert resp_after.status_code == 200
    data = resp_after.json()
    assert "agreed" in data
    assert "files_shared" in data
    assert "links_shared" in data
    assert "summary" in data
    assert "files_withheld" not in data
