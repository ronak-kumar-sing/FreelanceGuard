"""Gate 1 integration tests exercising full deal lifecycle through HTTP API."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.db.seed import CLIENT_ID, FREELANCER_ID
from tests.integration.conftest import as_user


def ramen_deal_payload() -> dict[str, object]:
    """Return fake Japan deal payload for ramen shop website."""
    return {
        "title": "Website for a ramen shop",
        "country": "JP",
        "currency": "JPY",
        "freelancer_id": str(FREELANCER_ID),
        "milestones": [
            {
                "title": "Design mockups",
                "done_when": ["Wireframes in Figma", "Mobile and desktop mockups"],
                "price": 80_000,
                "due_date": "2026-12-15",
            },
            {
                "title": "Built website",
                "done_when": ["Production deployment", "Source repository transfer"],
                "price": 120_000,
                "due_date": "2026-12-29",
            },
        ],
    }


def test_gate1_full_deal_by_api(client: TestClient) -> None:
    """Test full Gate 1 deal lifecycle entirely through the HTTP API."""
    # 1. Client creates the deal -> 201, status draft, version 1 accepted by client only
    create_res = client.post("/deals", json=ramen_deal_payload(), headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal = create_res.json()
    deal_id = deal["id"]
    assert deal["title"] == "Website for a ramen shop"
    assert deal["country"] == "JP"
    assert deal["currency"] == "JPY"
    assert deal["status"] == "draft"
    assert deal["total_price"] == 200_000
    assert deal["milestones"] == []
    assert deal["locked_version_number"] is None

    v1 = deal["latest_version"]
    assert v1["number"] == 1
    assert v1["proposed_by_id"] == str(CLIENT_ID)
    assert v1["client_accepted_at"] is not None
    assert v1["freelancer_accepted_at"] is None
    content_hash = v1["content_hash"]

    # 2. Freelancer reads deal and accepts v1 with content_hash -> locked, 2 milestones in draft
    get_res = client.get(f"/deals/{deal_id}", headers=as_user(FREELANCER_ID))
    assert get_res.status_code == 200
    assert get_res.json()["latest_version"]["content_hash"] == content_hash

    accept_res = client.post(
        f"/deals/{deal_id}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=as_user(FREELANCER_ID),
    )
    assert accept_res.status_code == 200
    locked_deal = accept_res.json()
    assert locked_deal["status"] == "locked"
    assert locked_deal["locked_version_number"] == 1
    assert len(locked_deal["milestones"]) == 2
    assert locked_deal["milestones"][0]["title"] == "Design mockups"
    assert locked_deal["milestones"][0]["price"] == 80_000
    assert locked_deal["milestones"][0]["status"] == "draft"
    assert locked_deal["milestones"][1]["title"] == "Built website"
    assert locked_deal["milestones"][1]["price"] == 120_000
    assert locked_deal["milestones"][1]["status"] == "draft"

    m1_id = locked_deal["milestones"][0]["id"]
    m2_id = locked_deal["milestones"][1]["id"]

    # 3. Client tops up 200_000 -> client wallet 200_000
    topup_res = client.post(
        f"/deals/{deal_id}/top-up",
        json={"amount": 200_000},
        headers=as_user(CLIENT_ID),
    )
    assert topup_res.status_code == 200
    balances = topup_res.json()
    assert balances["client_wallet"] == 200_000
    assert balances["freelancer_wallet"] is None  # the client cannot see it (D29)
    assert balances["escrow"][m1_id] == 0
    assert balances["escrow"][m2_id] == 0

    # 4. Client funds both milestones -> escrows 80_000 and 120_000, client wallet 0
    fund1_res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert fund1_res.status_code == 200

    fund2_res = client.post(
        f"/deals/{deal_id}/milestones/{m2_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert fund2_res.status_code == 200

    bal_res = client.get(f"/deals/{deal_id}/balances", headers=as_user(CLIENT_ID))
    assert bal_res.status_code == 200
    funded_balances = bal_res.json()
    assert funded_balances["client_wallet"] == 0
    assert funded_balances["escrow"][m1_id] == 80_000
    assert funded_balances["escrow"][m2_id] == 120_000

    # 5. Freelancer tries to approve -> 409
    approve_fail = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "approve"},
        headers=as_user(FREELANCER_ID),
    )
    assert approve_fail.status_code == 409

    # 6. Freelancer submits both, client approves both -> completed deal and settled balances
    for milestone_id in (m1_id, m2_id):
        sub_res = client.post(
            f"/deals/{deal_id}/milestones/{milestone_id}/submissions",
            data={"note": "Delivered"},
            headers=as_user(FREELANCER_ID),
        )
        assert sub_res.status_code == 201

    app1_res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "approve"},
        headers=as_user(CLIENT_ID),
    )
    assert app1_res.status_code == 200

    app2_res = client.post(
        f"/deals/{deal_id}/milestones/{m2_id}/actions",
        json={"action": "approve"},
        headers=as_user(CLIENT_ID),
    )
    assert app2_res.status_code == 200
    final_deal = app2_res.json()
    assert final_deal["status"] == "completed"

    final_bal = client.get(f"/deals/{deal_id}/balances", headers=as_user(CLIENT_ID)).json()
    earned = client.get(f"/deals/{deal_id}/balances", headers=as_user(FREELANCER_ID)).json()
    assert earned["freelancer_wallet"] == 200_000
    assert final_bal["client_wallet"] == 0
    assert final_bal["escrow"][m1_id] == 0
    assert final_bal["escrow"][m2_id] == 0

    # 7. GET /deals/{id}/events/verify -> {"valid": true}, and event list has seq 1..n
    verify_res = client.get(f"/deals/{deal_id}/events/verify", headers=as_user(CLIENT_ID))
    assert verify_res.status_code == 200
    assert verify_res.json() == {"valid": True}

    events_res = client.get(f"/deals/{deal_id}/events", headers=as_user(CLIENT_ID))
    assert events_res.status_code == 200
    events = events_res.json()
    assert len(events) > 0
    seqs = [e["seq"] for e in events]
    assert seqs == list(range(1, len(events) + 1))


def test_gate1_cannot_fund_before_lock(client: TestClient) -> None:
    """Test that funding milestones before the contract is locked fails."""
    create_res = client.post("/deals", json=ramen_deal_payload(), headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal = create_res.json()
    assert deal["status"] == "draft"
    assert deal["milestones"] == []

    fake_milestone_id = uuid4()
    fund_res = client.post(
        f"/deals/{deal['id']}/milestones/{fake_milestone_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert fund_res.status_code == 404
    assert fund_res.json() == {"detail": "Milestone not found"}

    bal_res = client.get(f"/deals/{deal['id']}/balances", headers=as_user(CLIENT_ID))
    assert bal_res.status_code == 200
    balances = bal_res.json()
    assert balances["client_wallet"] == 0
    assert balances["escrow"] == {}


def test_gate1_cannot_overspend(client: TestClient) -> None:
    """Test that funding a milestone without sufficient wallet balance returns 409."""
    create_res = client.post("/deals", json=ramen_deal_payload(), headers=as_user(CLIENT_ID))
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
    locked_deal = accept_res.json()
    m1_id = locked_deal["milestones"][0]["id"]

    topup_res = client.post(
        f"/deals/{deal_id}/top-up",
        json={"amount": 50_000},
        headers=as_user(CLIENT_ID),
    )
    assert topup_res.status_code == 200

    fund_res = client.post(
        f"/deals/{deal_id}/milestones/{m1_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert fund_res.status_code == 409
    assert fund_res.json()["detail"] == (
        "Not enough JPY in your wallet. Add money first, then fund this milestone."
    )
    assert "client_wallet" not in fund_res.json()["detail"]

    bal_res = client.get(f"/deals/{deal_id}/balances", headers=as_user(CLIENT_ID))
    assert bal_res.status_code == 200
    balances = bal_res.json()
    assert balances["client_wallet"] == 50_000
    assert balances["escrow"][m1_id] == 0
