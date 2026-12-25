"""Regression tests for bugs found in the December 2026 review (decision D29)."""

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMUnavailable
from app.ai.testing import FakeEmbeddingClient
from app.api.deps import get_embedding_client, get_llm_client
from app.config import Settings
from app.db.models import FreelancerProfileRow, SubmissionRow, User
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID
from app.services.demo_seed import seed_abandoned_demo_deal
from app.services.rescue import build_role
from app.services.rescue_match import find_candidates
from app.services.rescue_seed import seed_rescue_profiles
from tests.integration.conftest import FIXED_NOW, as_user
from tests.integration.test_gate1 import ramen_deal_payload


def _funded_milestone(client: TestClient) -> tuple[str, str]:
    """Create, lock, top up and fund one deal; return (deal_id, first milestone id)."""
    deal = client.post("/deals", json=ramen_deal_payload(), headers=as_user(CLIENT_ID)).json()
    content_hash = deal["latest_version"]["content_hash"]
    locked = client.post(
        f"/deals/{deal['id']}/versions/1/accept",
        json={"content_hash": content_hash},
        headers=as_user(FREELANCER_ID),
    ).json()
    milestone_id = locked["milestones"][0]["id"]
    client.post(f"/deals/{deal['id']}/top-up", json={"amount": 200_000}, headers=as_user(CLIENT_ID))
    funded = client.post(
        f"/deals/{deal['id']}/milestones/{milestone_id}/actions",
        json={"action": "fund"},
        headers=as_user(CLIENT_ID),
    )
    assert funded.status_code == 200
    return deal["id"], milestone_id


def _submit_note(client: TestClient, deal_id: str, milestone_id: str) -> None:
    res = client.post(
        f"/deals/{deal_id}/milestones/{milestone_id}/submissions",
        data={"note": "First delivery"},
        headers=as_user(FREELANCER_ID),
    )
    assert res.status_code == 201


def _status(client: TestClient, deal_id: str) -> str:
    deal = client.get(f"/deals/{deal_id}", headers=as_user(CLIENT_ID)).json()
    return deal["milestones"][0]["status"]


def test_submit_without_work_is_refused(client: TestClient) -> None:
    """A milestone cannot become 'submitted' without a note, link or file."""
    deal_id, milestone_id = _funded_milestone(client)

    res = client.post(
        f"/deals/{deal_id}/milestones/{milestone_id}/actions",
        json={"action": "submit"},
        headers=as_user(FREELANCER_ID),
    )

    assert res.status_code == 409
    assert _status(client, deal_id) == "funded"


def test_empty_resubmit_after_revision_does_not_release_money(
    client: TestClient, db_session: Session
) -> None:
    """An empty 'submit' used to reuse the old delivery date and pay at once."""
    deal_id, milestone_id = _funded_milestone(client)
    _submit_note(client, deal_id, milestone_id)
    client.post(
        f"/deals/{deal_id}/milestones/{milestone_id}/actions",
        json={"action": "request_revision"},
        headers=as_user(CLIENT_ID),
    )
    db_session.execute(
        update(SubmissionRow)
        .where(SubmissionRow.milestone_id == UUID(milestone_id))
        .values(created_at=FIXED_NOW - timedelta(days=8))
    )
    db_session.commit()

    res = client.post(
        f"/deals/{deal_id}/milestones/{milestone_id}/actions",
        json={"action": "submit"},
        headers=as_user(FREELANCER_ID),
    )

    assert res.status_code == 409
    assert _status(client, deal_id) == "revision"
    balances = client.get(f"/deals/{deal_id}/balances", headers=as_user(FREELANCER_ID)).json()
    assert balances["freelancer_wallet"] == 0
    assert balances["escrow"][milestone_id] == 80_000


def test_each_side_sees_only_its_own_wallet(client: TestClient) -> None:
    """Wallets add up money from all deals, so the other side must not see them."""
    deal_id, _ = _funded_milestone(client)
    url = f"/deals/{deal_id}/balances"

    as_client = client.get(url, headers=as_user(CLIENT_ID)).json()
    as_freelancer = client.get(url, headers=as_user(FREELANCER_ID)).json()
    as_admin = client.get(url, headers=as_user(ADMIN_ID)).json()

    assert as_client["client_wallet"] == 120_000
    assert as_client["freelancer_wallet"] is None
    assert as_freelancer["client_wallet"] is None
    assert as_freelancer["freelancer_wallet"] == 0
    assert (as_admin["client_wallet"], as_admin["freelancer_wallet"]) == (120_000, 0)


def test_top_up_response_hides_the_freelancer_wallet(client: TestClient) -> None:
    deal_id, _ = _funded_milestone(client)

    res = client.post(f"/deals/{deal_id}/top-up", json={"amount": 1}, headers=as_user(CLIENT_ID))

    assert res.status_code == 200
    assert res.json()["freelancer_wallet"] is None


def test_too_large_amounts_are_rejected_not_crashed(client: TestClient) -> None:
    """Amounts above the database limit used to return 500."""
    deal_id, _ = _funded_milestone(client)
    top_up = client.post(
        f"/deals/{deal_id}/top-up", json={"amount": 2**63}, headers=as_user(CLIENT_ID)
    )
    payload = ramen_deal_payload()
    payload["milestones"][0]["price"] = 2**63  # type: ignore[index]
    new_deal = client.post("/deals", json=payload, headers=as_user(CLIENT_ID))

    assert top_up.status_code == 422
    assert new_deal.status_code == 422


def test_huge_contract_terms_are_rejected(client: TestClient) -> None:
    """A term of a billion days would overflow date arithmetic in the timers."""
    payload = ramen_deal_payload() | {"terms": {"abandonment_grace_days": 10**9}}

    res = client.post("/deals", json=payload, headers=as_user(CLIENT_ID))

    assert res.status_code == 422


def test_nul_character_is_rejected_not_crashed(client: TestClient) -> None:
    """Postgres cannot store a NUL character; it used to return 500."""
    payload = ramen_deal_payload() | {"title": "bad\u0000title"}

    res = client.post("/deals", json=payload, headers=as_user(CLIENT_ID))

    assert res.status_code == 422


class _DownEmbedder:
    model = "fake-embed-model"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise LLMUnavailable("test: embedding model is down")


def test_rulebook_check_answers_503_when_the_model_is_down(client: TestClient) -> None:
    """This endpoint used to return 500, which the web app showed as 'cannot reach the API'."""
    deal_id, _ = _funded_milestone(client)
    client.app.dependency_overrides[get_embedding_client] = _DownEmbedder  # type: ignore[attr-defined]
    client.app.dependency_overrides[get_llm_client] = lambda: None  # type: ignore[attr-defined]

    res = client.post(f"/deals/{deal_id}/rulebook-check", headers=as_user(CLIENT_ID))

    assert res.status_code == 503
    assert res.json() == {"detail": "The AI model is not available right now"}


def test_demo_deal_has_a_react_native_candidate_on_day_one(db_session: Session) -> None:
    """The demo script asks for react-native; a fresh setup used to find nobody."""
    settings = Settings(_env_file=None, app_env="test")
    embedder = FakeEmbeddingClient()
    seed_rescue_profiles(db_session, embedder, settings, now=FIXED_NOW)
    deal_id = seed_abandoned_demo_deal(db_session, settings, now=FIXED_NOW)
    role = build_role(db_session, deal_id, today=FIXED_NOW.date())
    role["skills"] = ["react-native"]

    found = find_candidates(db_session, embedder, role, today=FIXED_NOW.date())

    emails = db_session.execute(
        select(User.email)
        .join(FreelancerProfileRow, FreelancerProfileRow.user_id == User.id)
        .where(User.id.in_([c.user_id for c in found]))
    ).scalars()
    assert "fake.fp31@example.test" in set(emails)
