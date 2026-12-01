"""Integration tests for FreelanceGuard deals API endpoints."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID
from tests.integration.conftest import as_user


def deal_payload(**changes: object) -> dict[str, object]:
    """Build a fake deal payload with optional top-level changes."""
    payload: dict[str, object] = {
        "title": "Brand kit for a cafe",
        "country": "JP",
        "currency": "JPY",
        "freelancer_id": str(FREELANCER_ID),
        "milestones": [
            {
                "title": "Logo design",
                "done_when": ["3 logo options as PNG"],
                "price": 30000,
                "due_date": "2026-12-15",
            }
        ],
    }
    payload.update(changes)
    return payload


def test_create_deal_returns_201(client: TestClient) -> None:
    """Test creating a deal returns 201 with generated id, price, and draft status."""
    response = client.post("/deals", json=deal_payload(), headers=as_user(CLIENT_ID))
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["total_price"] == 30000
    assert data["status"] == "draft"
    assert data["client_id"] == str(CLIENT_ID)
    assert data["freelancer_id"] == str(FREELANCER_ID)
    assert data["milestones"] == []
    assert data["latest_version"]["number"] == 1
    assert data["latest_version"]["client_accepted_at"] is not None
    assert data["latest_version"]["freelancer_accepted_at"] is None


def test_unknown_deal_returns_404(client: TestClient) -> None:
    """Test retrieving an unknown deal id returns 404."""
    unknown_id = uuid4()
    response = client.get(f"/deals/{unknown_id}", headers=as_user(CLIENT_ID))
    assert response.status_code == 404
    assert response.json() == {"detail": "Deal not found"}


def test_invalid_id_returns_422(client: TestClient) -> None:
    """Test retrieving a deal with a non-UUID parameter returns 422."""
    response = client.get("/deals/not-a-uuid", headers=as_user(CLIENT_ID))
    assert response.status_code == 422


def test_float_price_returns_422(client: TestClient) -> None:
    """Test creating a deal with a float price returns 422 validation error."""
    milestone_with_float = [
        {
            "title": "Logo design",
            "done_when": ["3 logo options as PNG"],
            "price": 30000.5,
            "due_date": "2026-12-15",
        }
    ]
    response = client.post(
        "/deals",
        json=deal_payload(milestones=milestone_with_float),
        headers=as_user(CLIENT_ID),
    )
    assert response.status_code == 422


def test_blank_title_returns_422_with_message(client: TestClient) -> None:
    """Test creating a deal with whitespace title returns 422 and domain error message."""
    response = client.post("/deals", json=deal_payload(title="   "), headers=as_user(CLIENT_ID))
    assert response.status_code == 422
    assert "Deal title cannot be empty" in response.json()["detail"]


def test_japan_deal_has_nine_clauses(client: TestClient) -> None:
    """Test clauses endpoint for a Japan deal returns 9 clauses ending with required_terms_jp."""
    create_response = client.post(
        "/deals", json=deal_payload(country="JP"), headers=as_user(CLIENT_ID)
    )
    assert create_response.status_code == 201
    deal_id = create_response.json()["id"]

    response = client.get(f"/deals/{deal_id}/clauses", headers=as_user(CLIENT_ID))
    assert response.status_code == 200
    clauses = response.json()
    assert len(clauses) == 9
    assert clauses[-1]["type"] == "required_terms_jp"


def test_missing_user_header_returns_401(client: TestClient) -> None:
    """Test that omitting the X-User-Id header returns 401."""
    response = client.get("/deals")
    assert response.status_code == 401
    assert response.json() == {"detail": "Send X-User-Id (fake login until M10)"}


def test_unknown_user_returns_401(client: TestClient) -> None:
    """Test that providing an unregistered X-User-Id returns 401."""
    unknown_user = uuid4()
    response = client.get("/deals", headers=as_user(unknown_user))
    assert response.status_code == 401
    assert response.json() == {"detail": "Send X-User-Id (fake login until M10)"}


def test_stranger_gets_403(client: TestClient, db_session: Session) -> None:
    """Test that a user who is not a party to the deal gets 403 AccessDenied."""
    create_res = client.post("/deals", json=deal_payload(), headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal_id = create_res.json()["id"]

    stranger = User(
        id=uuid4(),
        email="stranger@example.test",
        display_name="Stranger",
    )
    db_session.add(stranger)
    db_session.flush()

    response = client.get(f"/deals/{deal_id}", headers=as_user(stranger.id))
    assert response.status_code == 403
    assert response.json() == {"detail": "You are not part of this deal"}


def test_list_deals_only_mine(client: TestClient, db_session: Session) -> None:
    """Test that GET /deals returns only deals where the caller is client or freelancer."""
    other_user = User(
        id=uuid4(),
        email="other@example.test",
        display_name="Other User",
    )
    db_session.add(other_user)
    db_session.flush()

    res1 = client.post("/deals", json=deal_payload(title="Deal 1"), headers=as_user(CLIENT_ID))
    assert res1.status_code == 201
    d1_id = res1.json()["id"]

    res2 = client.post(
        "/deals",
        json=deal_payload(title="Deal 2", freelancer_id=str(other_user.id)),
        headers=as_user(CLIENT_ID),
    )
    assert res2.status_code == 201
    d2_id = res2.json()["id"]

    res3 = client.post(
        "/deals",
        json=deal_payload(title="Deal 3", freelancer_id=str(FREELANCER_ID)),
        headers=as_user(other_user.id),
    )
    assert res3.status_code == 201
    d3_id = res3.json()["id"]

    client_deals = client.get("/deals", headers=as_user(CLIENT_ID)).json()
    client_deal_ids = [d["id"] for d in client_deals]
    assert d1_id in client_deal_ids
    assert d2_id in client_deal_ids
    assert d3_id not in client_deal_ids

    other_deals = client.get("/deals", headers=as_user(other_user.id)).json()
    other_deal_ids = [d["id"] for d in other_deals]
    assert d1_id not in other_deal_ids
    assert d2_id in other_deal_ids
    assert d3_id in other_deal_ids


def test_non_uuid_user_returns_401(client: TestClient) -> None:
    """Test that providing a non-UUID value in the X-User-Id header returns 401."""
    response = client.get("/deals", headers={"X-User-Id": "not-a-uuid"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Send X-User-Id (fake login until M10)"}


def test_system_only_action_returns_409(client: TestClient) -> None:
    """Test that system-only actions return 409 when invoked through the API."""
    create_res = client.post("/deals", json=deal_payload(), headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal = create_res.json()
    deal_id = deal["id"]
    content_hash = deal["latest_version"]["content_hash"]

    accept_res = client.post(
        f"/deals/{deal_id}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=as_user(FREELANCER_ID),
    )
    assert accept_res.status_code == 200
    m1_id = accept_res.json()["milestones"][0]["id"]

    res_auto_release = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "auto_release"},
        headers=as_user(CLIENT_ID),
    )
    assert res_auto_release.status_code == 409

    res_ghosted = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "mark_ghosted"},
        headers=as_user(ADMIN_ID),
    )
    assert res_ghosted.status_code == 409
