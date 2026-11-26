"""Integration tests for assistant API endpoints."""

import json
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.testing import FakeLLMClient
from app.api.deps import get_agent_app, get_llm_client
from app.db.models import (
    AgentDraftRow,
    AssistantRunRow,
    EventRow,
    MilestoneRow,
)
from app.db.models import (
    Deal as DealRow,
)
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.agent_draft import DraftStatus
from app.domain.assistant import AssistantRunStatus
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.state_machine import Action
from app.services.contracts import accept_version, create_deal
from app.services.events import append_event
from app.services.milestones import perform_action, top_up
from app.services.payments import SimulatedPaymentProvider
from tests.integration.conftest import as_user

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def setup_tables(db_session: Session) -> None:
    """Ensure database seed users exist."""
    seed_users(db_session)


def make_api_test_deal(db_session: Session) -> tuple[DealRow, MilestoneRow]:
    """Helper to create a funded locked deal due tomorrow (2026-12-02)."""
    deal = Deal(
        title="API test deal",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Deliverable 1",
                done_when=("Checklist done",),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 2),
            ),
        ),
        terms=ContractTerms(check_in_every_days=30),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 50_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    m1 = db_session.execute(stmt).scalars().one()
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    db_session.execute(
        update(EventRow).where(EventRow.deal_id == deal_row.id).values(created_at=NOW)
    )
    db_session.expire_all()
    return deal_row, m1


def make_api_two_milestone_deal(
    db_session: Session,
) -> tuple[DealRow, MilestoneRow, MilestoneRow]:
    """Helper to create a funded locked deal with two milestones for API tests."""
    deal = Deal(
        title="API two milestone deal",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Deliverable 1",
                done_when=("Checklist 1 done",),
                price=Money(50_000, Currency.JPY),
                due_date=date(2026, 12, 2),
            ),
            Milestone(
                title="Deliverable 2",
                done_when=("Checklist 2 done",),
                price=Money(30_000, Currency.JPY),
                due_date=date(2026, 11, 28),
            ),
        ),
        terms=ContractTerms(check_in_every_days=30),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    provider = SimulatedPaymentProvider()
    top_up(db_session, deal_row.id, CLIENT_ID, 80_000, provider)

    stmt = (
        select(MilestoneRow)
        .where(MilestoneRow.deal_id == deal_row.id)
        .order_by(MilestoneRow.position)
    )
    milestones = list(db_session.execute(stmt).scalars().all())
    m1, m2 = milestones[0], milestones[1]
    perform_action(db_session, deal_row.id, m1.id, Action.FUND, CLIENT_ID, NOW)
    perform_action(db_session, deal_row.id, m2.id, Action.FUND, CLIENT_ID, NOW)
    past_date = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
    db_session.execute(
        update(EventRow).where(EventRow.deal_id == deal_row.id).values(created_at=past_date)
    )
    ev = append_event(
        db_session,
        deal_row.id,
        "progress_note",
        {"note": "freelancer activity"},
        actor_id=FREELANCER_ID,
    )
    db_session.execute(
        update(EventRow)
        .where(EventRow.id == ev.id)
        .values(created_at=datetime(2026, 11, 30, 9, 0, tzinfo=UTC))
    )
    db_session.expire_all()
    return deal_row, m1, m2


def test_start_assistant_run_201(client: TestClient, db_session: Session) -> None:
    """POST /deals/{deal_id}/assistant/runs returns 201 with AssistantRunOut."""
    deal_row, _ = make_api_test_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Hello, friendly reminder that {milestone} is due tomorrow. "
                        "Please share an update."
                    ),
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert res.status_code == 201
    data = res.json()
    assert "id" in data
    assert data["status"] == AssistantRunStatus.WAITING.value
    assert len(data["draft_ids"]) == 1
    assert len(data["findings"]) == 1


def test_list_assistant_runs_only_mine(client: TestClient, db_session: Session) -> None:
    """GET /deals/{deal_id}/assistant/runs lists only the caller's runs, newest first."""
    deal_row, _ = make_api_test_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Hello, friendly reminder that {milestone} is due tomorrow. "
                        "Please share an update."
                    ),
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    # Client creates a run
    res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert res.status_code == 201
    run_id = res.json()["id"]

    # Client lists runs
    client_list_res = client.get(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert client_list_res.status_code == 200
    client_runs = client_list_res.json()
    assert len(client_runs) == 1
    assert client_runs[0]["id"] == run_id

    # Freelancer lists runs
    freelancer_list_res = client.get(
        f"/deals/{deal_row.id}/assistant/runs", headers=as_user(FREELANCER_ID)
    )
    assert freelancer_list_res.status_code == 200
    freelancer_runs = freelancer_list_res.json()
    assert len(freelancer_runs) == 0


def test_approving_through_api_moves_run_to_done(client: TestClient, db_session: Session) -> None:
    """Approving pending draft resumes assistant run and sets it to done."""
    deal_row, _ = make_api_test_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Hello, friendly reminder that {milestone} is due tomorrow. "
                        "Please share an update."
                    ),
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    # Start run
    start_res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert start_res.status_code == 201
    run_data = start_res.json()
    draft_id = run_data["draft_ids"][0]

    # Approve draft
    approve_res = client.post(
        f"/deals/{deal_row.id}/drafts/{draft_id}/approve",
        headers=as_user(CLIENT_ID),
        json={},
    )
    assert approve_res.status_code == 200

    # Verify run moved to done
    runs_res = client.get(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert runs_res.status_code == 200
    runs = runs_res.json()
    assert len(runs) == 1
    assert runs[0]["status"] == AssistantRunStatus.DONE.value
    assert runs[0]["outcome"] == {"text_source": "ai", "approved": 1, "rejected": 0}
    assert runs[0]["finished_at"] is not None


def test_approve_kept_when_resume_fails(client: TestClient, db_session: Session) -> None:
    """When graph resume fails, draft decisions are committed and run remains waiting."""
    deal_row, _, _ = make_api_two_milestone_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": "Reminder: {milestone} is overdue, please submit soon.",
                },
                {
                    "proposal_id": "P2",
                    "text": "Reminder: {milestone} is due tomorrow.",
                },
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert res.status_code == 201
    data = res.json()
    run_id = data["id"]
    draft_ids = data["draft_ids"]
    assert len(draft_ids) == 2

    class FailingApp:
        def invoke(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("fake failure")

    old_override = client.app.dependency_overrides.get(get_agent_app)
    client.app.dependency_overrides[get_agent_app] = lambda: FailingApp()
    try:
        # Reject one draft
        rej_res = client.post(
            f"/deals/{deal_row.id}/drafts/{draft_ids[0]}/reject",
            headers=as_user(CLIENT_ID),
            json={"note": "not now"},
        )
        assert rej_res.status_code == 200

        # Approve the other draft
        app_res = client.post(
            f"/deals/{deal_row.id}/drafts/{draft_ids[1]}/approve",
            headers=as_user(CLIENT_ID),
            json={},
        )
        assert app_res.status_code == 200

        # Both drafts keep their new status in the DB
        db_session.expire_all()
        d1 = db_session.get(AgentDraftRow, UUID(draft_ids[0]))
        d2 = db_session.get(AgentDraftRow, UUID(draft_ids[1]))
        assert d1 is not None and d1.status == DraftStatus.REJECTED.value
        assert d2 is not None and d2.status == DraftStatus.APPROVED.value

        # The run is still waiting
        run_row = db_session.get(AssistantRunRow, UUID(run_id))
        assert run_row is not None
        assert run_row.status == AssistantRunStatus.WAITING.value
    finally:
        if old_override is not None:
            client.app.dependency_overrides[get_agent_app] = old_override
        else:
            client.app.dependency_overrides.pop(get_agent_app, None)


def test_decisions_work_without_llm(client: TestClient, db_session: Session) -> None:
    """Approve and reject decisions work even when LLM client is completely unavailable."""
    deal_row, _, _ = make_api_two_milestone_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": "Reminder: {milestone} is overdue, please submit soon.",
                },
                {
                    "proposal_id": "P2",
                    "text": "Reminder: {milestone} is due tomorrow on {due_date}.",
                },
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    # Start run with valid LLM
    start_res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert start_res.status_code == 201
    run_data = start_res.json()
    draft_ids = run_data["draft_ids"]
    assert len(draft_ids) == 2

    # Now override get_llm_client to raise, simulating a broken AI setting
    def broken_llm_client() -> FakeLLMClient:
        raise RuntimeError("LLM client should not be called during decisions")

    client.app.dependency_overrides[get_llm_client] = broken_llm_client

    # Approve draft 0
    app_res = client.post(
        f"/deals/{deal_row.id}/drafts/{draft_ids[0]}/approve",
        headers=as_user(CLIENT_ID),
        json={},
    )
    assert app_res.status_code == 200

    # Reject draft 1
    rej_res = client.post(
        f"/deals/{deal_row.id}/drafts/{draft_ids[1]}/reject",
        headers=as_user(CLIENT_ID),
        json={"note": "not needed"},
    )
    assert rej_res.status_code == 200

    # The run should still finish and move to DONE with outcome
    runs_res = client.get(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert runs_res.status_code == 200
    runs = runs_res.json()
    assert len(runs) == 1
    assert runs[0]["status"] == AssistantRunStatus.DONE.value
    assert runs[0]["outcome"] == {"text_source": "ai", "approved": 1, "rejected": 1}
    assert runs[0]["finished_at"] is not None


def test_approve_kept_when_resume_writes_then_fails(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resume writes to the DB, then raises: the approval stays, the fake write is rolled back."""
    deal_row, _ = make_api_test_deal(db_session)
    llm_response = json.dumps(
        {
            "items": [
                {
                    "proposal_id": "P1",
                    "text": (
                        "Hello, friendly reminder that {milestone} is due tomorrow. "
                        "Please share an update."
                    ),
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([llm_response])
    client.app.dependency_overrides[get_llm_client] = lambda: fake_llm

    start_res = client.post(f"/deals/{deal_row.id}/assistant/runs", headers=as_user(CLIENT_ID))
    assert start_res.status_code == 201
    run_data = start_res.json()
    run_id = UUID(run_data["id"])
    draft_id = UUID(run_data["draft_ids"][0])

    def fake_on_draft_decided(
        app: object,
        session: Session,
        draft: object,
        *,
        now: object,
    ) -> None:
        run = session.get(AssistantRunRow, run_id)
        assert run is not None
        run.outcome = {"fake_corrupted_write": True}
        session.flush()
        raise RuntimeError("resume failed after DB write")

    monkeypatch.setattr("app.api.drafts.on_draft_decided", fake_on_draft_decided)

    # Approve draft
    app_res = client.post(
        f"/deals/{deal_row.id}/drafts/{draft_id}/approve",
        headers=as_user(CLIENT_ID),
        json={},
    )
    assert app_res.status_code == 200

    # Verify the draft is approved in DB
    db_session.expire_all()
    draft = db_session.get(AgentDraftRow, draft_id)
    assert draft is not None
    assert draft.status == DraftStatus.APPROVED.value

    # Verify run row changes from resume were rolled back by savepoint
    run_row = db_session.get(AssistantRunRow, run_id)
    assert run_row is not None
    assert run_row.status == AssistantRunStatus.WAITING.value
    assert run_row.outcome == {"text_source": "ai"}
