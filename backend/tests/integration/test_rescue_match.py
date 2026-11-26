"""Integration tests for AI rescue matching, ranking, and candidate storage."""

import json
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import EMBEDDING_DIM
from app.ai.testing import FakeLLMClient
from app.db.models import AgentDraftRow, FreelancerProfileRow, MilestoneRow, User
from app.db.models import Deal as DealRow
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone, MilestoneStatus
from app.domain.money import Currency, Money
from app.domain.rescue import RescueStatus
from app.services.contracts import AccessDenied, ContractError, accept_version, create_deal
from app.services.events import load_chain
from app.services.rescue import set_role_skills, start_rescue
from app.services.rescue_match import find_candidates, run_match

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


class FakeEmbeddingClient:
    """Deterministic embedding client for integration tests."""

    def __init__(self, model: str = "fake-embed-model") -> None:
        self.model = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Return simple normalized vector
        vec = [0.0] * EMBEDDING_DIM
        vec[0] = 1.0
        return [vec for _ in texts]


@pytest.fixture(autouse=True)
def setup_seed_users(db_session: Session) -> None:
    """Ensure seed users exist in the database."""
    seed_users(db_session)


def make_ghosted_deal(
    db_session: Session,
    *,
    client_id: UUID = CLIENT_ID,
    freelancer_id: UUID = FREELANCER_ID,
    currency: Currency = Currency.JPY,
    budget: int = 100_000,
    due_date: date = date(2026, 12, 15),
) -> DealRow:
    """Create a locked deal with a ghosted milestone."""
    deal = Deal(
        title="Rescue test project",
        country=Country.JP if currency == Currency.JPY else Country.IN,
        currency=currency,
        milestones=(
            Milestone(
                title="Unfinished backend work",
                done_when=("API endpoints working", "PostgreSQL database configured"),
                price=Money(budget, currency),
                due_date=due_date,
            ),
        ),
    )
    deal_row = create_deal(db_session, client_id, freelancer_id, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, freelancer_id, 1, contract_hash(deal), NOW)

    stmt = select(MilestoneRow).where(MilestoneRow.deal_id == deal_row.id)
    milestone = db_session.execute(stmt).scalar_one()
    milestone.status = MilestoneStatus.GHOSTED
    db_session.flush()
    return deal_row


def make_profile(
    db_session: Session,
    embedder: FakeEmbeddingClient,
    *,
    user_id: UUID | None = None,
    headline: str = "Backend Python Developer",
    skills: list[str] | None = None,
    currency: Currency = Currency.JPY,
    rate_min: int = 50000,
    rate_max: int = 80000,
    available_from: date = date(2026, 12, 1),
    hours_per_week: int = 40,
    open_to_rescue: bool = True,
    embedding_model: str | None = None,
) -> FreelancerProfileRow:
    """Create a profile with embedding in the database."""
    uid = user_id or uuid4()
    if db_session.get(User, uid) is None:
        user = User(
            id=uid,
            email=f"{uid}@example.com",
            display_name=f"Developer {uid.hex[:6]}",
            email_verified=True,
        )
        db_session.add(user)
        db_session.flush()

    skills_list = skills or ["python", "fastapi"]
    model = embedding_model if embedding_model is not None else embedder.model
    vec = embedder.embed([headline])[0] if model == embedder.model else [0.0] * EMBEDDING_DIM

    profile = FreelancerProfileRow(
        user_id=uid,
        headline=headline,
        skills=skills_list,
        languages=["en"],
        currency=currency,
        rate_min=rate_min,
        rate_max=rate_max,
        available_from=available_from,
        hours_per_week=hours_per_week,
        bio="Experienced developer",
        open_to_rescue=open_to_rescue,
        embedding=vec,
        embedding_model=model,
        updated_at=NOW,
    )
    db_session.add(profile)
    db_session.flush()
    return profile


# --- Hard filter tests ---


def test_filter_not_open_to_rescue(db_session: Session) -> None:
    """Profiles with open_to_rescue=False are excluded from candidate search."""
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder, open_to_rescue=False)

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    assert profile.user_id not in [c.user_id for c in candidates]


def test_filter_other_currency(db_session: Session) -> None:
    """Profiles with a different currency than the role are excluded."""
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder, currency=Currency.INR)

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    assert profile.user_id not in [c.user_id for c in candidates]


def test_filter_excluded_user(db_session: Session) -> None:
    """Excluded users (client and previous freelancer) are filtered out."""
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder)

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(
        db_session,
        embedder,
        role,
        exclude_user_ids={profile.user_id},
        today=TODAY,
    )
    assert profile.user_id not in [c.user_id for c in candidates]


def test_filter_too_expensive(db_session: Session) -> None:
    """Profiles whose rate_min exceeds role budget_left are filtered out."""
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder, rate_min=90000, rate_max=120000)

    role = {
        "currency": "JPY",
        "budget_left": 60000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    assert profile.user_id not in [c.user_id for c in candidates]


def test_filter_available_too_late(db_session: Session) -> None:
    """Profiles whose available_from is after deadline - 3 days are excluded."""
    embedder = FakeEmbeddingClient()
    # deadline is 2026-12-15 -> cutoff is 2026-12-12
    late_profile = make_profile(db_session, embedder, available_from=date(2026, 12, 13))
    ontime_profile = make_profile(db_session, embedder, available_from=date(2026, 12, 12))

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    c_ids = [c.user_id for c in candidates]
    assert late_profile.user_id not in c_ids
    assert ontime_profile.user_id in c_ids


def test_filter_no_shared_skill(db_session: Session) -> None:
    """Profiles without at least one skill in common with role skills are excluded."""
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder, skills=["logo-design", "figma"])

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python", "fastapi"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    assert profile.user_id not in [c.user_id for c in candidates]


def test_filter_other_embedding_model(db_session: Session) -> None:
    """Profiles embedded with a different model are excluded."""
    embedder = FakeEmbeddingClient(model="embed-v1")
    profile = make_profile(db_session, embedder, embedding_model="other-model")

    role = {
        "currency": "JPY",
        "budget_left": 100000,
        "deadline": "2026-12-15",
        "skills": ["python"],
        "milestones": [{"title": "API work", "done_when": []}],
    }
    candidates = find_candidates(db_session, embedder, role, today=TODAY)
    assert profile.user_id not in [c.user_id for c in candidates]


# --- Service and match tests ---


def test_match_stores_top5_and_status_matched(db_session: Session) -> None:
    """Matching finds candidates, stores at most 5, and updates status to matched."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()

    # Seed 7 candidates
    for i in range(7):
        make_profile(db_session, embedder, skills=["python", "fastapi"], rate_min=50000 + i * 1000)

    fake_llm_start = FakeLLMClient([json.dumps({"skills": ["python", "fastapi"]})])
    rescue = start_rescue(fake_llm_start, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    # Why responses for 5 candidates
    why_reply = json.dumps(
        {
            "lines": [
                {"candidate": f"C{i}", "text": "Has strong experience with python and fastapi."}
                for i in range(1, 6)
            ]
        }
    )
    fake_llm_match = FakeLLMClient([why_reply])

    matched_rescue = run_match(
        fake_llm_match,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert matched_rescue.status == RescueStatus.MATCHED
    assert len(matched_rescue.candidates) == 5

    # Check rank order and fields
    for idx, cand in enumerate(matched_rescue.candidates, start=1):
        assert cand["rank"] == idx
        assert "score" in cand
        assert "parts" in cand
        assert "similarity" in cand["parts"]
        assert "overlap" in cand["parts"]
        assert "trust" in cand["parts"]
        assert cand["why_source"] == "ai"
        assert cand["why"] != ""


def test_candidates_have_no_names_or_emails(db_session: Session) -> None:
    """Stored candidates never include display names or email addresses."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    make_profile(db_session, embedder, skills=["python"])

    why_reply = json.dumps(
        {
            "lines": [
                {
                    "candidate": "C1",
                    "text": "Solid python backend developer.",
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]}), why_reply])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    matched = run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    cand = matched.candidates[0]
    for forbidden_key in ("name", "display_name", "email"):
        assert forbidden_key not in cand


def test_prompt_has_no_names_or_rates(db_session: Session) -> None:
    """Prompt sent to LLM contains no user display names, emails, user IDs, or rates."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    profile = make_profile(db_session, embedder, skills=["python"], rate_min=55000)

    user = db_session.get(User, profile.user_id)
    assert user is not None

    why_reply = json.dumps(
        {"lines": [{"candidate": "C1", "text": "Skilled python developer for backend."}]}
    )
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]}), why_reply])

    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    match_call = fake_llm.calls[1]
    prompt_text = match_call.user

    # No freelancer display name or email
    assert user.display_name not in prompt_text
    assert user.email not in prompt_text
    # No user UUID
    assert str(profile.user_id) not in prompt_text
    # No rate numbers
    assert "55000" not in prompt_text
    assert "rate" not in prompt_text.lower()


def test_ai_failure_uses_code_lines(db_session: Session) -> None:
    """When the LLM fails, why lines are generated by code and why_source is 'code'."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    make_profile(db_session, embedder, skills=["python", "fastapi"])

    # First call: skills for start_rescue; next two calls: invalid replies for explain_candidates
    fake_llm = FakeLLMClient(
        [
            json.dumps({"skills": ["python", "fastapi"]}),
            "invalid-json",
            "still-invalid",
        ]
    )
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    matched = run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert matched.status == RescueStatus.MATCHED
    assert len(matched.candidates) == 1
    cand = matched.candidates[0]
    assert cand["why_source"] == "code"
    assert cand["why"].startswith("Matches the needed skills: ")
    assert "python" in cand["why"]


def test_zero_candidates_is_valid(db_session: Session) -> None:
    """When zero candidates match, candidates is empty list and role has note."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    # No matching profiles exist

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    matched = run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    assert matched.status == RescueStatus.MATCHED
    assert matched.candidates == []
    expected_note = "No open freelancer matches yet. Try fewer or different skills."
    assert matched.role.get("note") == expected_note

    chain = load_chain(db_session, deal_row.id)
    assert chain[-1].event_type == "rescue_matched"
    assert chain[-1].payload["candidates"] == 0
    assert chain[-1].payload["why_source"] == "none"


def test_skills_required(db_session: Session) -> None:
    """Matching without at least one skill raises ContractError without calling AI."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()

    # Model fails to suggest skills -> role["skills"] is empty
    fake_llm = FakeLLMClient(["invalid", "still-invalid"])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    assert rescue.role["skills"] == []

    match_llm = FakeLLMClient([])
    with pytest.raises(ContractError) as exc:
        run_match(
            match_llm,
            embedder,
            db_session,
            deal_row.id,
            rescue.id,
            user_id=CLIENT_ID,
            today=TODAY,
        )
    assert "Choose at least one skill before matching" in str(exc.value)
    assert len(match_llm.calls) == 0


def test_only_client_can_match(db_session: Session) -> None:
    """Non-clients cannot trigger rescue matching."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()

    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]})])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)

    with pytest.raises(AccessDenied) as exc:
        run_match(
            fake_llm,
            embedder,
            db_session,
            deal_row.id,
            rescue.id,
            user_id=FREELANCER_ID,
            today=TODAY,
        )
    assert "Only the client can match" in str(exc.value)


def test_changing_skills_resets_to_draft(db_session: Session) -> None:
    """Updating role skills on a matched rescue resets status to draft and candidates to None."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    make_profile(db_session, embedder, skills=["python"])

    why_reply = json.dumps(
        {
            "lines": [
                {
                    "candidate": "C1",
                    "text": "Skilled python backend engineer.",
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]}), why_reply])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    matched = run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )
    assert matched.status == RescueStatus.MATCHED
    assert matched.candidates is not None

    updated = set_role_skills(
        db_session,
        deal_row.id,
        matched.id,
        user_id=CLIENT_ID,
        skills=["fastapi", "postgres"],
    )
    assert updated.status == RescueStatus.DRAFT
    assert updated.candidates is None
    assert updated.role["skills"] == ["fastapi", "postgres"]


def test_match_sends_nothing(db_session: Session) -> None:
    """Rescue matching does not create agent drafts or emit invite events."""
    deal_row = make_ghosted_deal(db_session)
    embedder = FakeEmbeddingClient()
    make_profile(db_session, embedder, skills=["python"])

    why_reply = json.dumps(
        {
            "lines": [
                {
                    "candidate": "C1",
                    "text": "Experienced python developer.",
                }
            ]
        }
    )
    fake_llm = FakeLLMClient([json.dumps({"skills": ["python"]}), why_reply])
    rescue = start_rescue(fake_llm, db_session, deal_row.id, user_id=CLIENT_ID, today=TODAY)
    run_match(
        fake_llm,
        embedder,
        db_session,
        deal_row.id,
        rescue.id,
        user_id=CLIENT_ID,
        today=TODAY,
    )

    # Assert no agent drafts created
    drafts = list(db_session.execute(select(AgentDraftRow)).scalars().all())
    assert len(drafts) == 0

    # Assert event chain contains only rescue_started and rescue_matched
    chain = load_chain(db_session, deal_row.id)
    event_types = [e.event_type for e in chain]
    assert "rescue_matched" in event_types
    assert not any("invite" in et for et in event_types)
