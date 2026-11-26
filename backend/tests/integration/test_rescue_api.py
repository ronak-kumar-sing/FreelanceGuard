"""Integration tests for AI rescue API endpoints."""

import json
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.testing import FakeLLMClient
from app.api.deps import get_llm_client
from app.db.models import Deal as DealRow
from app.db.models import MilestoneRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.rescue import RescueStatus
from app.services.contracts import accept_version, create_deal
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_locked_deal(db_session: Session) -> tuple[DealRow, MilestoneRow, MilestoneRow]:
    """Helper creating a locked JPY deal with M1 paid, M2 ghosted, M3 funded."""
    deal = Deal(
        title="Website for a ramen shop",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Design and layout",
                done_when=("Wireframes approved", "Figma design ready"),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 10),
            ),
            Milestone(
                title="Backend APIs",
                done_when=("Endpoints implemented", "Tests pass"),
                price=Money(60_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Frontend deployment",
                done_when=("App deployed", "DNS configured"),
                price=Money(70_000, Currency.JPY),
                due_date=date(2026, 12, 20),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position.asc())
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    milestones[0].status = MilestoneStatus.PAID
    milestones[1].status = MilestoneStatus.GHOSTED
    milestones[2].status = MilestoneStatus.FUNDED
    db_session.flush()
    # Commit so an error response (which rolls back) does not remove the setup.
    db_session.commit()

    return deal_row, milestones[1], milestones[2]


def test_post_rescue_endpoint_201(client: TestClient, db_session: Session) -> None:
    """POST /deals/{deal_id}/rescue creates a rescue and returns 201."""
    deal_row, m2, m3 = setup_locked_deal(db_session)

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python", "fastapi"]})])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/rescue",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["deal_id"] == str(deal_row.id)
    assert data["created_by_id"] == str(CLIENT_ID)
    assert data["status"] == RescueStatus.DRAFT
    assert data["role"]["budget_left"] == 60_000  # rule 1 (M7-09b1)
    assert data["role"]["skills"] == ["python", "fastapi"]
    assert data["role"]["skills_source"] == "ai"


def test_get_rescue_endpoint_200_and_404(client: TestClient, db_session: Session) -> None:
    """GET /deals/{deal_id}/rescue returns 404 before rescue and 200 after."""
    deal_row, m2, m3 = setup_locked_deal(db_session)

    # 404 when no rescue exists
    response_404 = client.get(
        f"/deals/{deal_row.id}/rescue",
        headers=as_user(CLIENT_ID),
    )
    assert response_404.status_code == 404

    # Create rescue
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        post_resp = client.post(
            f"/deals/{deal_row.id}/rescue",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
    assert post_resp.status_code == 201
    created_id = post_resp.json()["id"]

    # 200 for client
    response_client = client.get(
        f"/deals/{deal_row.id}/rescue",
        headers=as_user(CLIENT_ID),
    )
    assert response_client.status_code == 200
    assert response_client.json()["id"] == created_id

    # 200 for freelancer (members only)
    response_freelancer = client.get(
        f"/deals/{deal_row.id}/rescue",
        headers=as_user(FREELANCER_ID),
    )
    assert response_freelancer.status_code == 200
    assert response_freelancer.json()["id"] == created_id

    # 403 for non-member
    stranger_id = uuid4()
    response_stranger = client.get(
        f"/deals/{deal_row.id}/rescue",
        headers=as_user(stranger_id),
    )
    assert response_stranger.status_code in (401, 403)


def test_put_skills_endpoint_200(client: TestClient, db_session: Session) -> None:
    """PUT /deals/{deal_id}/rescue/{rescue_id}/skills updates skills and returns 200."""
    deal_row, m2, m3 = setup_locked_deal(db_session)

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        post_resp = client.post(
            f"/deals/{deal_row.id}/rescue",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
    rescue_id = post_resp.json()["id"]

    response = client.put(
        f"/deals/{deal_row.id}/rescue/{rescue_id}/skills",
        json={"skills": ["vue", "typescript"]},
        headers=as_user(CLIENT_ID),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["role"]["skills"] == ["vue", "typescript"]
    assert data["role"]["skills_source"] == "client"


def test_freelancer_gets_403(client: TestClient, db_session: Session) -> None:
    """Freelancer cannot initiate rescue or update skills, receiving 403."""
    deal_row, m2, m3 = setup_locked_deal(db_session)

    # Freelancer cannot start rescue
    post_resp = client.post(
        f"/deals/{deal_row.id}/rescue",
        headers=as_user(FREELANCER_ID),
    )
    assert post_resp.status_code == 403

    # Create rescue as client
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        client_post = client.post(
            f"/deals/{deal_row.id}/rescue",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
    rescue_id = client_post.json()["id"]

    # Freelancer cannot update skills
    put_resp = client.put(
        f"/deals/{deal_row.id}/rescue/{rescue_id}/skills",
        json={"skills": ["vue"]},
        headers=as_user(FREELANCER_ID),
    )
    assert put_resp.status_code == 403


def test_bad_skill_returns_422(client: TestClient, db_session: Session) -> None:
    """A bad skill payload returns 422 Unprocessable Entity."""
    deal_row, m2, m3 = setup_locked_deal(db_session)

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        client_post = client.post(
            f"/deals/{deal_row.id}/rescue",
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)
    rescue_id = client_post.json()["id"]

    # Unknown skill
    resp_unknown = client.put(
        f"/deals/{deal_row.id}/rescue/{rescue_id}/skills",
        json={"skills": ["nonexistent-skill"]},
        headers=as_user(CLIENT_ID),
    )
    assert resp_unknown.status_code == 422

    # Duplicate skills
    resp_dup = client.put(
        f"/deals/{deal_row.id}/rescue/{rescue_id}/skills",
        json={"skills": ["python", "python"]},
        headers=as_user(CLIENT_ID),
    )
    assert resp_dup.status_code == 422

    # 0 skills
    resp_zero = client.put(
        f"/deals/{deal_row.id}/rescue/{rescue_id}/skills",
        json={"skills": []},
        headers=as_user(CLIENT_ID),
    )
    assert resp_zero.status_code == 422
