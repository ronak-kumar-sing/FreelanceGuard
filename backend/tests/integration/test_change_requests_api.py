"""Integration tests for change request API endpoints."""

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMUnavailable, RawCompletion
from app.ai.testing import FakeLLMClient
from app.ai.tools import Tool, ToolCall, ToolStep, ToolTurn
from app.api.deps import get_llm_client
from app.db.models import AiRun, ChangeRequestRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.ai_run import AiRunStatus
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def setup_locked_deal_and_milestone(db_session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper creating a locked deal with a funded and submitted milestone."""
    deal = Deal(
        title="Brand kit for a cafe",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(
            Milestone(
                title="Logo design",
                done_when=("Initial concepts", "Final vector logo"),
                price=Money(1_500_000, Currency.INR),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 2_000_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().first()
    assert m1 is not None

    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m1.id, Action.SUBMIT, FREELANCER_ID, NOW)
    return deal_row, m1


def test_create_change_request_with_label(client: TestClient, db_session: Session) -> None:
    """Creating a change request returns 201 with AI classification label and confidence."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    verdict_json = json.dumps(
        {
            "label": "revision",
            "reason": "Adjusts colors on final vector logo.",
            "confidence": 90,
            "scope_items": ["Final vector logo"],
        }
    )
    tool_steps = [
        ToolStep(calls=(ToolCall(id="call_1", name="get_locked_scope", arguments={}),)),
    ]
    fake_llm = FakeLLMClient(responses=[verdict_json], tool_steps=tool_steps)
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Change logo color to dark blue."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["ai_label"] == "revision"
    assert data["ai_reason"] == "Adjusts colors on final vector logo."
    assert data["ai_confidence"] == 90
    assert data["ai_error"] is None
    assert data["status"] == "pending"
    assert data["text"] == "Change logo color to dark blue."
    assert data["requested_by_id"] == str(CLIENT_ID)
    assert data["milestone_id"] == str(m1.id)


class FailingLLMClient(FakeLLMClient):
    """Fake client simulating an unavailable AI provider."""

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        raise LLMUnavailable("Ollama service unavailable")

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        raise LLMUnavailable("Ollama service unavailable")


def test_create_change_request_ai_down(client: TestClient, db_session: Session) -> None:
    """When AI is down, change request is still saved (201) with ai_label null and ai_error set."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    failing_llm = FailingLLMClient([])
    client.app.dependency_overrides[get_llm_client] = lambda: failing_llm

    try:
        response = client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Adjust logo font size."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert response.status_code == 201
    data = response.json()
    assert data["ai_label"] is None
    assert data["ai_error"] == "The AI model is not available right now"
    assert data["status"] == "pending"
    assert data["text"] == "Adjust logo font size."

    # Verify change request is saved in the database
    cr_id = uuid.UUID(data["id"])
    saved_cr = db_session.get(ChangeRequestRow, cr_id)
    assert saved_cr is not None
    assert saved_cr.status.value == "pending"

    # Verify ai_runs record is logged with unavailable status
    stmt = select(AiRun).where(AiRun.deal_id == deal_row.id).order_by(AiRun.created_at.desc())
    runs = db_session.execute(stmt).scalars().all()
    assert len(runs) == 1
    assert runs[0].status == AiRunStatus.UNAVAILABLE


def test_list_change_requests(client: TestClient, db_session: Session) -> None:
    """Members and admins can list change requests for a deal, newest first."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    resp1 = json.dumps(
        {
            "label": "revision",
            "reason": "Reason 1",
            "confidence": 80,
            "scope_items": ["Final vector logo"],
        }
    )
    resp2 = json.dumps(
        {
            "label": "new_work",
            "reason": "Reason 2",
            "confidence": 85,
            "scope_items": [],
        }
    )
    fake_llm = FakeLLMClient(responses=[resp1, resp2])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "First change request"},
            headers=as_user(CLIENT_ID),
        )
        client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Second change request"},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    # Client lists requests
    resp = client.get(f"/deals/{deal_row.id}/change-requests", headers=as_user(CLIENT_ID))
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 2
    assert items[0]["created_at"] >= items[1]["created_at"]

    # Freelancer lists requests
    resp_fl = client.get(f"/deals/{deal_row.id}/change-requests", headers=as_user(FREELANCER_ID))
    assert resp_fl.status_code == 200
    assert len(resp_fl.json()) == 2


def test_freelancer_decides_accepted_revision(client: TestClient, db_session: Session) -> None:
    """Freelancer accepts change request as revision, transitioning milestone to revision."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    verdict_json = json.dumps(
        {
            "label": "revision",
            "reason": "Color adjustment on logo.",
            "confidence": 92,
            "scope_items": ["Final vector logo"],
        }
    )
    fake_llm = FakeLLMClient(responses=[verdict_json])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        post_resp = client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Make the logo navy blue."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    assert post_resp.status_code == 201
    cr_id = post_resp.json()["id"]

    # Freelancer decides accepted_revision
    decide_resp = client.post(
        f"/deals/{deal_row.id}/change-requests/{cr_id}/decision",
        json={"decision": "accepted_revision"},
        headers=as_user(FREELANCER_ID),
    )
    assert decide_resp.status_code == 200
    decided_data = decide_resp.json()
    assert decided_data["status"] == "accepted_revision"
    assert decided_data["decided_by_id"] == str(FREELANCER_ID)
    assert decided_data["decided_at"] is not None

    # Check milestone state in database
    db_session.refresh(m1)
    assert m1.status == MilestoneStatus.REVISION
    assert m1.revisions_used == 1


def test_client_requester_deciding_forbidden(client: TestClient, db_session: Session) -> None:
    """Requester attempting to decide their own change request receives 403."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    tweak_resp = json.dumps(
        {
            "label": "revision",
            "reason": "Tweak",
            "confidence": 90,
            "scope_items": ["Final vector logo"],
        }
    )
    fake_llm = FakeLLMClient(responses=[tweak_resp])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    try:
        post_resp = client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Fix typo in logo slogan."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    cr_id = post_resp.json()["id"]

    # Client tries to decide own request
    resp = client.post(
        f"/deals/{deal_row.id}/change-requests/{cr_id}/decision",
        json={"decision": "accepted_revision"},
        headers=as_user(CLIENT_ID),
    )
    assert resp.status_code == 403


def test_stranger_forbidden(client: TestClient, db_session: Session) -> None:
    """Strangers are forbidden (403) from creating, listing, or deciding change requests."""
    deal_row, m1 = setup_locked_deal_and_milestone(db_session)

    stranger = User(
        id=uuid.uuid4(),
        email="outsider@example.test",
        display_name="Outsider",
    )
    db_session.add(stranger)
    db_session.commit()

    # Stranger cannot create change request
    create_resp = client.post(
        f"/deals/{deal_row.id}/change-requests",
        json={"milestone_id": str(m1.id), "text": "Unauthorized request."},
        headers=as_user(stranger.id),
    )
    assert create_resp.status_code == 403

    # Stranger cannot list change requests
    list_resp = client.get(
        f"/deals/{deal_row.id}/change-requests",
        headers=as_user(stranger.id),
    )
    assert list_resp.status_code == 403

    # Create a legitimate change request by client
    tweak_resp = json.dumps(
        {
            "label": "revision",
            "reason": "Tweak",
            "confidence": 90,
            "scope_items": ["Final vector logo"],
        }
    )
    fake_llm = FakeLLMClient(responses=[tweak_resp])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        cr_resp = client.post(
            f"/deals/{deal_row.id}/change-requests",
            json={"milestone_id": str(m1.id), "text": "Valid client request."},
            headers=as_user(CLIENT_ID),
        )
    finally:
        client.app.dependency_overrides.pop(get_llm_client, None)

    cr_id = cr_resp.json()["id"]

    # Stranger cannot decide change request
    decide_resp = client.post(
        f"/deals/{deal_row.id}/change-requests/{cr_id}/decision",
        json={"decision": "accepted_revision"},
        headers=as_user(stranger.id),
    )
    assert decide_resp.status_code == 403
