"""Integration tests for freelancer profile HTTP API endpoints."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import FREELANCER_ID, seed_users
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def seed(db_session: Session) -> None:
    """Ensure seed users exist in the test database."""
    seed_users(db_session)


def test_get_profile_before_creation_returns_404(client: TestClient) -> None:
    """GET before any profile exists returns 404."""
    # A 404 rolls back the test session, so this check lives in its own test.
    get_before = client.get("/me/profile", headers=as_user(FREELANCER_ID))
    assert get_before.status_code == 404
    assert get_before.json()["detail"] == "Profile not found"


def test_put_profile_with_bad_skill_returns_422(client: TestClient) -> None:
    """PUT with an unknown skill returns 422."""
    # A 422 also rolls back the test session, so this check lives in its own test.
    headers = as_user(FREELANCER_ID)

    # 2. PUT with invalid skill returns 422
    invalid_payload = {
        "headline": "Invalid Skill Profile",
        "skills": ["unsupported-magic-skill"],
        "languages": ["en"],
        "currency": "INR",
        "rate_min": 100000,
        "rate_max": 200000,
        "available_from": "2026-12-05",
        "hours_per_week": 30,
        "open_to_rescue": True,
    }
    put_invalid = client.put("/me/profile", headers=headers, json=invalid_payload)
    assert put_invalid.status_code == 422


def test_profile_api_lifecycle(client: TestClient) -> None:
    """PUT then GET return 200 ProfileOut without the embedding."""
    headers = as_user(FREELANCER_ID)

    # 3. PUT valid profile returns 200 ProfileOut with no embedding key
    valid_payload = {
        "headline": "API and Cloud Backend Engineer",
        "skills": ["python", "fastapi", "aws"],
        "languages": ["en", "ja"],
        "currency": "JPY",
        "rate_min": 60000,
        "rate_max": 95000,
        "available_from": "2026-12-10",
        "hours_per_week": 40,
        "bio": "Building reliable distributed services.",
        "open_to_rescue": True,
    }
    put_res = client.put("/me/profile", headers=headers, json=valid_payload)
    assert put_res.status_code == 200
    put_data = put_res.json()

    assert put_data["headline"] == "API and Cloud Backend Engineer"
    assert put_data["searchable"] is True
    assert put_data["open_to_rescue"] is True
    assert "trust" in put_data
    assert put_data["trust"]["status"] == "new"
    # Ensure raw embedding vector is never exposed
    assert "embedding" not in put_data

    # 4. GET now returns 200 ProfileOut with matching data
    get_res = client.get("/me/profile", headers=headers)
    assert get_res.status_code == 200
    get_data = get_res.json()

    assert get_data["user_id"] == str(FREELANCER_ID)
    assert get_data["headline"] == "API and Cloud Backend Engineer"
    assert get_data["skills"] == ["python", "fastapi", "aws"]
    assert get_data["searchable"] is True
    assert "embedding" not in get_data
