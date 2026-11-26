"""Integration tests for rescue invites API endpoints."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIM
from app.db.models import Deal as DealRow
from app.db.models import FreelancerProfileRow, MilestoneRow, RescueRequestRow, User
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.rescue import InviteStatus, RescueStatus
from app.services.contracts import accept_version, create_deal
from app.services.rescue_invites import create_invites
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class FakeEmbeddingClient:
    """Deterministic embedding client for integration tests."""

    def __init__(self, model: str = "fake-embed-model") -> None:
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        vec = [0.0] * EMBEDDING_DIM
        vec[0] = 1.0
        return [vec for _ in texts]


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_rescue_data(
    db_session: Session,
) -> tuple[DealRow, RescueRequestRow, FreelancerProfileRow, FreelancerProfileRow]:
    """Helper to set up a deal, two candidate profiles, and a matched rescue."""
    deal = Deal(
        title="Rescue test project",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Unfinished backend work",
                done_when=("API endpoints working", "PostgreSQL database configured"),
                price=Money(100_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    stmt = select(MilestoneRow).where(MilestoneRow.deal_id == deal_row.id)
    milestone = db_session.execute(stmt).scalar_one()
    milestone.status = MilestoneStatus.GHOSTED
    db_session.flush()

    embedder = FakeEmbeddingClient()
    profiles: list[FreelancerProfileRow] = []
    for idx in (1, 2):
        uid = uuid4()
        user = User(
            id=uid,
            email=f"candidate_{idx}@example.com",
            display_name=f"Candidate {idx}",
            email_verified=True,
        )
        db_session.add(user)
        db_session.flush()

        headline = f"Backend Python Developer {idx}"
        vec = embedder.embed([headline])[0]
        prof = FreelancerProfileRow(
            user_id=uid,
            headline=headline,
            skills=["python", "fastapi"],
            languages=["en"],
            currency=Currency.JPY,
            rate_min=50000,
            rate_max=80000,
            available_from=date(2026, 12, 1),
            hours_per_week=40,
            bio="Experienced developer",
            open_to_rescue=True,
            embedding=vec,
            embedding_model=embedder.model,
            updated_at=NOW,
        )
        db_session.add(prof)
        db_session.flush()
        profiles.append(prof)

    candidates: list[dict[str, Any]] = []
    for idx, p in enumerate(profiles, start=1):
        candidates.append(
            {
                "rank": idx,
                "user_id": str(p.user_id),
                "headline": p.headline,
                "skills": list(p.skills),
                "languages": list(p.languages),
                "rate_min": p.rate_min,
                "rate_max": p.rate_max,
                "available_from": p.available_from.isoformat(),
                "hours_per_week": p.hours_per_week,
                "trust": {
                    "completed_milestones": 5,
                    "on_time_percent": 95,
                    "deals_abandoned": 0,
                    "status": "has_history",
                },
                "score": 0.9,
                "parts": {"similarity": 0.9, "overlap": 1.0, "trust": 0.8},
                "why": "Matches needed skills",
                "why_source": "code",
            }
        )

    rescue = RescueRequestRow(
        id=uuid4(),
        deal_id=deal_row.id,
        created_by_id=CLIENT_ID,
        status=RescueStatus.MATCHED,
        role={
            "skills": ["python", "fastapi"],
            "milestones": [
                {
                    "position": 1,
                    "title": "Unfinished backend work",
                    "done_when": ["API endpoints working", "PostgreSQL database configured"],
                }
            ],
            "budget_left": 100_000,
            "currency": "JPY",
            "deadline": "2026-12-20",
        },
        candidates=candidates,
        created_at=NOW,
    )
    db_session.add(rescue)
    db_session.flush()
    db_session.commit()

    return deal_row, rescue, profiles[0], profiles[1]


def test_invite_201(client: TestClient, db_session: Session) -> None:
    """POST /deals/{deal_id}/rescue/{rescue_id}/invites creates invites and returns 201."""
    deal_row, rescue, p1, p2 = setup_rescue_data(db_session)

    resp = client.post(
        f"/deals/{deal_row.id}/rescue/{rescue.id}/invites",
        headers=as_user(CLIENT_ID),
        json={"ranks": [1, 2]},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == 2

    assert data[0]["rank"] == 1
    assert data[0]["status"] == InviteStatus.INVITED
    assert data[0]["headline"] == p1.headline
    assert data[0]["skills"] == ["python", "fastapi"]
    assert data[0]["display_name"] is None

    assert data[1]["rank"] == 2
    assert data[1]["status"] == InviteStatus.INVITED
    assert data[1]["headline"] == p2.headline
    assert data[1]["display_name"] is None


def test_freelancer_list_200(client: TestClient, db_session: Session) -> None:
    """GET /me/rescue-invites returns 200 with brief and hidden private details."""
    deal_row, rescue, p1, _ = setup_rescue_data(db_session)

    create_invites(
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        ranks=[1],
        now=NOW,
    )
    db_session.commit()

    resp = client.get(
        "/me/rescue-invites",
        headers=as_user(p1.user_id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    inv = data[0]
    assert inv["rank"] == 1
    assert inv["status"] == InviteStatus.INVITED
    assert isinstance(inv["brief"], dict)
    assert "skills" in inv["brief"]
    assert "milestones" in inv["brief"]
    assert inv["revealed"] is None


def test_accept_200(client: TestClient, db_session: Session) -> None:
    """POST /me/rescue-invites/{invite_id}/accept returns 200 and reveals deal and client name."""
    deal_row, rescue, p1, _ = setup_rescue_data(db_session)

    invites = create_invites(
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        ranks=[1],
        now=NOW,
    )
    db_session.commit()

    resp = client.post(
        f"/me/rescue-invites/{invites[0].id}/accept",
        headers=as_user(p1.user_id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == InviteStatus.ACCEPTED
    assert data["revealed"] is not None
    assert data["revealed"]["deal_title"] == deal_row.title

    client_user = db_session.get(User, CLIENT_ID)
    assert client_user is not None
    assert data["revealed"]["client_display_name"] == client_user.display_name


def test_decline_200(client: TestClient, db_session: Session) -> None:
    """POST /me/rescue-invites/{invite_id}/decline returns 200 with status declined."""
    deal_row, rescue, p1, _ = setup_rescue_data(db_session)

    invites = create_invites(
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        ranks=[1],
        now=NOW,
    )
    db_session.commit()

    resp = client.post(
        f"/me/rescue-invites/{invites[0].id}/decline",
        headers=as_user(p1.user_id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == InviteStatus.DECLINED
    assert data["revealed"] is None


def test_stranger_answering_404(client: TestClient, db_session: Session) -> None:
    """A stranger answering an invite receives 404 Not Found."""
    deal_row, rescue, p1, _ = setup_rescue_data(db_session)

    invites = create_invites(
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        ranks=[1],
        now=NOW,
    )
    db_session.commit()

    stranger_id = uuid4()
    db_session.add(
        User(
            id=stranger_id,
            email="stranger@example.com",
            display_name="Fake Stranger",
            email_verified=True,
        )
    )
    db_session.commit()
    resp = client.post(
        f"/me/rescue-invites/{invites[0].id}/accept",
        headers=as_user(stranger_id),
    )
    assert resp.status_code == 404
    assert "Invite not found" in resp.json()["detail"]


def test_old_freelancer_inviting_403(client: TestClient, db_session: Session) -> None:
    """The previous freelancer trying to send rescue invites receives 403 Forbidden."""
    deal_row, rescue, _, _ = setup_rescue_data(db_session)

    resp = client.post(
        f"/deals/{deal_row.id}/rescue/{rescue.id}/invites",
        headers=as_user(FREELANCER_ID),
        json={"ranks": [1]},
    )
    assert resp.status_code == 403
    assert "Only the client" in resp.json()["detail"]
