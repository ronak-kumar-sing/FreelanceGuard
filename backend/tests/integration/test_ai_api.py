"""Integration tests for AI endpoints and Clarity Gate."""

import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMUnavailable
from app.ai.testing import FakeLLMClient
from app.db.models import AiRun, ClarityCheck
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID
from app.domain.ai_run import AiRunStatus
from app.services.clarity import goal_hash
from tests.integration.conftest import as_user
from tests.integration.test_gate1 import ramen_deal_payload


def test_chat_to_deal_returns_draft_not_deal(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
    db_session: Session,
) -> None:
    """Chat-to-deal returns a draft with 200 and creates no deal row in the database."""
    fake_response = {
        "title": "Cafe Branding",
        "country": "IN",
        "currency": "INR",
        "milestones": [
            {
                "title": "Logo Design",
                "done_when": ["Vector SVG", "PNG 3 sizes"],
                "price_major": 15000,
                "due_date": "2026-12-05",
                "evidence": ["Logo design for 15k"],
            }
        ],
        "missing_info": [],
    }
    fake_llm.responses.append(json.dumps(fake_response))
    deals_before = db_session.query(DealRow).count()

    res = gated_client.post(
        "/ai/chat-to-deal",
        json={"chat_text": "Asha: Can you design a logo for 15000 INR?\nRavi: Yes, I can."},
        headers=as_user(CLIENT_ID),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "Cafe Branding"
    assert data["country"] == "IN"
    assert data["currency"] == "INR"
    assert len(data["milestones"]) == 1
    assert data["milestones"][0]["title"] == "Logo Design"
    assert data["milestones"][0]["price"] == 1_500_000
    assert data["model"] == fake_llm.model
    assert "ai_run_id" in data

    deals_after = db_session.query(DealRow).count()
    assert deals_after == deals_before


def test_chat_to_deal_needs_user_header(gated_client: TestClient) -> None:
    """Missing authentication header returns HTTP 401."""
    res = gated_client.post(
        "/ai/chat-to-deal",
        json={"chat_text": "Asha: Hello"},
    )
    assert res.status_code == 401


def test_clarity_check_saves_results(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
    db_session: Session,
) -> None:
    """Clarity check evaluates goals and saves clarity_checks rows for passed and failed."""
    pass_resp = {"score": 90, "problems": [], "suggested_done_when": []}
    fail_resp = {
        "score": 40,
        "problems": ["Too vague"],
        "suggested_done_when": ["Provide 3 Figma mockups"],
    }
    fake_llm.responses.extend([json.dumps(pass_resp), json.dumps(fail_resp)])

    goals_payload = [
        {
            "title": "Logo Design",
            "done_when": ["3 logo options as PNG", "Final SVG by email"],
        },
        {
            "title": "Website Design",
            "done_when": ["Looks nice on phone"],
        },
    ]

    res = gated_client.post(
        "/ai/clarity-check",
        json={"goals": goals_payload},
        headers=as_user(CLIENT_ID),
    )
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 2
    assert items[0]["title"] == "Logo Design"
    assert items[0]["score"] == 90
    assert items[0]["passed"] is True
    assert items[0]["problems"] == []
    assert items[0]["goal_hash"] == goal_hash(
        goals_payload[0]["title"], goals_payload[0]["done_when"]
    )

    assert items[1]["title"] == "Website Design"
    assert items[1]["score"] == 40
    assert items[1]["passed"] is False
    assert items[1]["problems"] == ["Too vague"]
    assert items[1]["suggested_done_when"] == ["Provide 3 Figma mockups"]
    assert items[1]["goal_hash"] == goal_hash(
        goals_payload[1]["title"], goals_payload[1]["done_when"]
    )

    checks = db_session.query(ClarityCheck).order_by(ClarityCheck.created_at.asc()).all()
    assert len(checks) == 2
    assert checks[0].passed is True
    assert checks[0].score == 90
    assert checks[0].user_id == CLIENT_ID
    assert checks[1].passed is False
    assert checks[1].score == 40
    assert checks[1].user_id == CLIENT_ID


def test_create_deal_blocked_until_goals_pass(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
) -> None:
    """Creation is blocked with 409 until goals pass Clarity Gate, then succeeds with 201."""
    payload = ramen_deal_payload()

    # Attempt to create deal before clarity check -> 409
    res = gated_client.post("/deals", json=payload, headers=as_user(CLIENT_ID))
    assert res.status_code == 409
    assert "Clarity Gate" in res.json()["detail"]

    # Pass clarity check for both goals
    pass_resp1 = {"score": 85, "problems": ["Minor note"], "suggested_done_when": []}
    pass_resp2 = {"score": 95, "problems": [], "suggested_done_when": []}
    fake_llm.responses.extend([json.dumps(pass_resp1), json.dumps(pass_resp2)])

    check_res = gated_client.post(
        "/ai/clarity-check",
        json={
            "goals": [
                {"title": m["title"], "done_when": m["done_when"]}
                for m in payload["milestones"]  # type: ignore[union-attr]
            ]
        },
        headers=as_user(CLIENT_ID),
    )
    assert check_res.status_code == 200

    # Create deal again -> 201
    create_res = gated_client.post("/deals", json=payload, headers=as_user(CLIENT_ID))
    assert create_res.status_code == 201
    deal = create_res.json()
    assert deal["title"] == payload["title"]


def test_edited_goal_needs_new_check(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
) -> None:
    """Editing a goal changes its hash and requires running clarity check again."""
    payload = ramen_deal_payload()
    pass_resp1 = {"score": 85, "problems": ["Minor note"], "suggested_done_when": []}
    pass_resp2 = {"score": 95, "problems": [], "suggested_done_when": []}
    fake_llm.responses.extend([json.dumps(pass_resp1), json.dumps(pass_resp2)])

    check_res = gated_client.post(
        "/ai/clarity-check",
        json={
            "goals": [
                {"title": m["title"], "done_when": m["done_when"]}
                for m in payload["milestones"]  # type: ignore[union-attr]
            ]
        },
        headers=as_user(CLIENT_ID),
    )
    assert check_res.status_code == 200

    # Modify one done_when item in milestone 0
    payload["milestones"][0]["done_when"] = ["Modified wireframes in Figma"]  # type: ignore[index]

    create_res = gated_client.post("/deals", json=payload, headers=as_user(CLIENT_ID))
    assert create_res.status_code == 409
    assert "Clarity Gate" in create_res.json()["detail"]


def test_other_users_check_does_not_count(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
) -> None:
    """A clarity check performed by another user does not satisfy the clarity gate for client."""
    payload = ramen_deal_payload()
    pass_resp1 = {"score": 85, "problems": ["Minor note"], "suggested_done_when": []}
    pass_resp2 = {"score": 95, "problems": [], "suggested_done_when": []}
    fake_llm.responses.extend([json.dumps(pass_resp1), json.dumps(pass_resp2)])

    # Freelancer runs clarity check
    check_res = gated_client.post(
        "/ai/clarity-check",
        json={
            "goals": [
                {"title": m["title"], "done_when": m["done_when"]}
                for m in payload["milestones"]  # type: ignore[union-attr]
            ]
        },
        headers=as_user(FREELANCER_ID),
    )
    assert check_res.status_code == 200

    # Client tries to create the deal -> 409 because client has not run the check
    create_res = gated_client.post("/deals", json=payload, headers=as_user(CLIENT_ID))
    assert create_res.status_code == 409
    assert "Clarity Gate" in create_res.json()["detail"]


class UnavailableClient:
    """Mock client that raises LLMUnavailable."""

    provider: str = "fake"
    model: str = "fake-model"

    def complete_json(self, *args: object, **kwargs: object) -> object:
        raise LLMUnavailable("Model unavailable")


def test_ai_unavailable_returns_503_and_keeps_log(
    gated_client: TestClient,
    db_session: Session,
) -> None:
    """When LLM is unavailable, returns 503 and persists ai_runs log row."""
    from app.api.deps import get_llm_client

    gated_client.app.dependency_overrides[get_llm_client] = lambda: UnavailableClient()

    res = gated_client.post(
        "/ai/chat-to-deal",
        json={"chat_text": "Asha: Hello there"},
        headers=as_user(CLIENT_ID),
    )
    assert res.status_code == 503
    assert res.json() == {"detail": "The AI model is not available right now"}

    runs = db_session.query(AiRun).filter_by(feature="chat_to_deal").all()
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.UNAVAILABLE


def test_invalid_output_returns_502_without_model_text(
    gated_client: TestClient,
    fake_llm: FakeLLMClient,
) -> None:
    """Invalid LLM output returns 502 and does not leak raw model output text."""
    secret = "SECRET_RAW_MODEL_OUTPUT_FORBIDDEN"
    fake_llm.responses.extend([f'{{"text": "{secret}"}}', f'{{"text": "{secret}"}}'])

    res = gated_client.post(
        "/ai/chat-to-deal",
        json={"chat_text": "Asha: Work for 1000"},
        headers=as_user(CLIENT_ID),
    )
    assert res.status_code == 502
    assert secret not in res.text
    assert res.json() == {"detail": "The AI answer was not valid. Try again."}


def test_too_many_goals_returns_422(gated_client: TestClient) -> None:
    """Submitting more than 10 goals returns 422 Unprocessable Entity."""
    too_many = [{"title": f"Goal {i}", "done_when": ["Deliverable item"]} for i in range(11)]
    res = gated_client.post(
        "/ai/clarity-check",
        json={"goals": too_many},
        headers=as_user(CLIENT_ID),
    )
    assert res.status_code == 422
