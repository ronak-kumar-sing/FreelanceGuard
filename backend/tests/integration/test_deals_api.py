"""Integration tests for DealGuard deals API endpoints."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client() -> TestClient:
    """Return a TestClient with an isolated test application and fresh repository."""
    return TestClient(create_app(Settings(_env_file=None, app_env="test")))


def deal_payload(**changes: object) -> dict[str, object]:
    """Build a fake deal payload with optional top-level changes."""
    payload: dict[str, object] = {
        "title": "Brand kit for a cafe",
        "country": "JP",
        "currency": "JPY",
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
    response = client.post("/deals", json=deal_payload())
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["total_price"] == 30000
    assert len(data["milestones"]) == 1
    assert data["milestones"][0]["status"] == "draft"


def test_get_deal_by_id(client: TestClient) -> None:
    """Test retrieving an existing deal by id returns the exact same JSON."""
    create_response = client.post("/deals", json=deal_payload())
    assert create_response.status_code == 201
    created_data = create_response.json()
    deal_id = created_data["id"]

    get_response = client.get(f"/deals/{deal_id}")
    assert get_response.status_code == 200
    assert get_response.json() == created_data


def test_list_deals(client: TestClient) -> None:
    """Test listing deals returns created deals in order."""
    res1 = client.post("/deals", json=deal_payload(title="Deal One"))
    res2 = client.post("/deals", json=deal_payload(title="Deal Two"))
    assert res1.status_code == 201
    assert res2.status_code == 201

    response = client.get("/deals")
    assert response.status_code == 200
    deals = response.json()
    assert len(deals) == 2
    assert deals[0]["id"] == res1.json()["id"]
    assert deals[0]["title"] == "Deal One"
    assert deals[1]["id"] == res2.json()["id"]
    assert deals[1]["title"] == "Deal Two"


def test_unknown_deal_returns_404(client: TestClient) -> None:
    """Test retrieving an unknown deal id returns 404."""
    unknown_id = uuid4()
    response = client.get(f"/deals/{unknown_id}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Deal not found"}


def test_invalid_id_returns_422(client: TestClient) -> None:
    """Test retrieving a deal with a non-UUID parameter returns 422."""
    response = client.get("/deals/not-a-uuid")
    assert response.status_code == 422


def test_japan_deal_has_nine_clauses(client: TestClient) -> None:
    """Test clauses endpoint for a Japan deal returns 9 clauses ending with required_terms_jp."""
    create_response = client.post("/deals", json=deal_payload(country="JP"))
    assert create_response.status_code == 201
    deal_id = create_response.json()["id"]

    response = client.get(f"/deals/{deal_id}/clauses")
    assert response.status_code == 200
    clauses = response.json()
    assert len(clauses) == 9
    assert clauses[-1]["type"] == "required_terms_jp"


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
    response = client.post("/deals", json=deal_payload(milestones=milestone_with_float))
    assert response.status_code == 422


def test_blank_title_returns_422_with_message(client: TestClient) -> None:
    """Test creating a deal with whitespace title returns 422 and domain error message."""
    response = client.post("/deals", json=deal_payload(title="   "))
    assert response.status_code == 422
    assert "Deal title cannot be empty" in response.json()["detail"]
