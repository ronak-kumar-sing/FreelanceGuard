"""Integration tests for MCP tokens API endpoints."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def seed(db_session: Session) -> None:
    """Ensure seed users exist."""
    seed_users(db_session)


def test_create_token_201_with_token(client: TestClient) -> None:
    """POST /me/mcp-tokens creates a token and returns plain token in 201 response."""
    res = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": "My laptop"},
    )
    assert res.status_code == 201
    data = res.json()
    assert "id" in data
    assert data["name"] == "My laptop"
    assert "prefix" in data
    assert "expires_at" in data
    assert "token" in data
    assert data["token"].startswith("fgp_")
    assert data["token"][4:12] == data["prefix"]


def test_list_tokens_never_contains_token_or_token_hash(client: TestClient) -> None:
    """GET /me/mcp-tokens returns tokens list without secret token or token_hash."""
    create_res = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": "Dev machine"},
    )
    assert create_res.status_code == 201

    list_res = client.get(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
    )
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) >= 1
    for item in items:
        assert "token" not in item
        assert "token_hash" not in item
        assert "id" in item
        assert "name" in item
        assert "prefix" in item
        assert "created_at" in item
        assert "expires_at" in item
        assert "revoked_at" in item
        assert "active" in item
        assert item["active"] is True


def test_delete_token_200(client: TestClient) -> None:
    """DELETE /me/mcp-tokens/{token_id} returns 200 with active=False."""
    create_res = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": "Disposable token"},
    )
    token_id = create_res.json()["id"]

    del_res = client.delete(
        f"/me/mcp-tokens/{token_id}",
        headers=as_user(CLIENT_ID),
    )
    assert del_res.status_code == 200
    del_data = del_res.json()
    assert del_data["id"] == token_id
    assert del_data["revoked_at"] is not None
    assert del_data["active"] is False


def test_another_user_delete_returns_404(client: TestClient) -> None:
    """Attempting to delete another user's token returns 404."""
    create_res = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": "Private token"},
    )
    token_id = create_res.json()["id"]

    del_res = client.delete(
        f"/me/mcp-tokens/{token_id}",
        headers=as_user(FREELANCER_ID),
    )
    assert del_res.status_code == 404


def test_empty_name_returns_422(client: TestClient) -> None:
    """Submitting an empty name returns 422 Unprocessable Entity."""
    res_empty = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": ""},
    )
    assert res_empty.status_code == 422


def test_whitespace_name_returns_422(client: TestClient) -> None:
    """Submitting a whitespace-only name returns 422 (own test: a 422 rolls back the seed)."""
    res_whitespace = client.post(
        "/me/mcp-tokens",
        headers=as_user(CLIENT_ID),
        json={"name": "   "},
    )
    assert res_whitespace.status_code == 422
