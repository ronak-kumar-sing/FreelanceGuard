"""Live evaluation benchmark for rescue candidate matching using Ollama embeddings."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbeddingClient
from app.config import get_settings
from app.db.models import FreelancerProfileRow, User
from app.domain.money import Currency
from app.domain.profile import profile_text
from app.services.rescue_match import find_candidates, rank
from tests.evals.framework import EvalResult, save_result

FIXTURE_PATH = (
    Path(__file__).resolve().parent.parent.parent / "fixtures" / "rescue" / "profiles.json"
)
CASES_PATH = Path(__file__).resolve().parent / "cases.json"
BASE_DATE = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _seed_profiles(
    session: Session,
    embedder: OllamaEmbeddingClient,
    profiles_data: list[dict],
) -> tuple[dict[str, User], dict[str, FreelancerProfileRow]]:
    """Seed fixture profiles into the database with real Ollama embeddings."""
    key_to_user: dict[str, User] = {}
    key_to_profile: dict[str, FreelancerProfileRow] = {}

    for item in profiles_data:
        key = item["key"]
        user = User(
            id=uuid4(),
            email=f"{key}@eval.test",
            display_name=item["display_name"],
            email_verified=True,
        )
        session.add(user)
        session.flush()
        key_to_user[key] = user

        # Embed profile text
        text = profile_text(SimpleNamespace(**item))
        vec = embedder.embed([text])[0]

        avail_date = BASE_DATE + timedelta(days=item["available_in_days"])
        profile = FreelancerProfileRow(
            user_id=user.id,
            headline=item["headline"],
            skills=item["skills"],
            languages=item["languages"],
            currency=Currency(item["currency"]),
            rate_min=item["rate_min"],
            rate_max=item["rate_max"],
            available_from=avail_date,
            hours_per_week=item["hours_per_week"],
            bio=item.get("bio"),
            open_to_rescue=item.get("open_to_rescue", False),
            embedding=vec,
            embedding_model=embedder.model,
            updated_at=NOW,
        )
        session.add(profile)
        session.flush()
        key_to_profile[key] = profile

    return key_to_user, key_to_profile


def test_supervisor_checks_all_cases_pass_hard_filters() -> None:
    """Supervisor check: ensure every expected_key in cases.json passes all hard filters."""
    profiles_data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    profiles_by_key = {p["key"]: p for p in profiles_data}
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    assert len(cases) == 30, "cases.json must contain exactly 30 test cases"

    for case in cases:
        case_id = case["id"]
        currency = case["currency"]
        budget_left = case["budget_left"]
        deadline_in_days = case["deadline_in_days"]
        skills = case["skills"]
        expected_keys = case["expected_keys"]

        assert 1 <= len(expected_keys) <= 3, f"Case {case_id} must have 1-3 expected keys"

        for key in expected_keys:
            assert key in profiles_by_key, f"Case {case_id}: key {key} not in profiles.json"
            p = profiles_by_key[key]

            # 1. open_to_rescue
            assert p["open_to_rescue"] is True, (
                f"Case {case_id}, key {key}: open_to_rescue is false"
            )

            # 2. currency
            assert p["currency"] == currency, f"Case {case_id}, key {key}: currency mismatch"

            # 3. budget_left
            assert p["rate_min"] <= budget_left, (
                f"Case {case_id}, key {key}: rate_min exceeds budget"
            )

            # 4. availability: available_from <= deadline - 3 days
            assert p["available_in_days"] <= deadline_in_days - 3, (
                f"Case {case_id}, key {key}: available_in_days {p['available_in_days']} "
                f"> deadline_in_days - 3 ({deadline_in_days - 3})"
            )

            # 5. skills overlap
            common = set(skills) & set(p["skills"])
            assert len(common) >= 1, f"Case {case_id}, key {key}: no common skill with {skills}"


@pytest.mark.live
@pytest.mark.eval
def test_rescue_match_eval(db_session: Session) -> None:
    """Benchmark rescue candidate matching against 30 cases with Ollama embeddings."""
    profiles_data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    embedder = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    key_to_user, _ = _seed_profiles(db_session, embedder, profiles_data)
    user_id_to_key = {user.id: key for key, user in key_to_user.items()}

    ranked_hits_at_3: list[float] = []
    vector_hits_at_3: list[float] = []
    ranked_rr: list[float] = []
    vector_rr: list[float] = []
    failures: list[dict] = []

    for case in cases:
        deadline_date = BASE_DATE + timedelta(days=case["deadline_in_days"])
        role = {
            "currency": case["currency"],
            "budget_left": case["budget_left"],
            "deadline": deadline_date.isoformat(),
            "skills": case["skills"],
            "milestones": [{"title": title, "done_when": []} for title in case["work"]],
        }

        candidates = find_candidates(
            db_session,
            embedder,
            role,
            exclude_user_ids=set(),
            today=BASE_DATE,
            limit=20,
        )
        ranked = rank(candidates, role)

        expected_keys = set(case["expected_keys"])

        # Ranked keys
        ranked_keys = [user_id_to_key[r.candidate.user_id] for r in ranked]
        ranked_top3 = ranked_keys[:3]
        hit_ranked = 1.0 if any(k in expected_keys for k in ranked_top3) else 0.0
        ranked_hits_at_3.append(hit_ranked)
        if hit_ranked == 0.0:
            failures.append(
                {
                    "case_id": case["id"],
                    "reason": (
                        f"none of expected {sorted(expected_keys)} in ranked top 3 {ranked_top3}"
                    ),
                }
            )

        # Ranked MRR
        rr_ranked = 0.0
        for rank_idx, k in enumerate(ranked_keys, start=1):
            if k in expected_keys:
                rr_ranked = 1.0 / rank_idx
                break
        ranked_rr.append(rr_ranked)

        # Vector-only keys (ordered by candidate distance)
        vector_keys = [user_id_to_key[c.user_id] for c in candidates]
        vector_top3 = vector_keys[:3]
        hit_vector = 1.0 if any(k in expected_keys for k in vector_top3) else 0.0
        vector_hits_at_3.append(hit_vector)

        # Vector MRR
        rr_vector = 0.0
        for rank_idx, k in enumerate(vector_keys, start=1):
            if k in expected_keys:
                rr_vector = 1.0 / rank_idx
                break
        vector_rr.append(rr_vector)

    mean_ranked_hit3 = sum(ranked_hits_at_3) / len(ranked_hits_at_3)
    mean_ranked_mrr = sum(ranked_rr) / len(ranked_rr)
    mean_vector_hit3 = sum(vector_hits_at_3) / len(vector_hits_at_3)
    mean_vector_mrr = sum(vector_rr) / len(vector_rr)

    print("\n--- Rescue Match Eval Benchmark ---")
    print(f"Ranked List:  hit@3 = {mean_ranked_hit3:.4f}, MRR = {mean_ranked_mrr:.4f}")
    print(f"Vector Only:  hit@3 = {mean_vector_hit3:.4f}, MRR = {mean_vector_mrr:.4f}")

    save_result(
        EvalResult(
            feature="rescue_match",
            metrics={
                "hit@3": mean_ranked_hit3,
                "mrr": mean_ranked_mrr,
                "vector_hit@3": mean_vector_hit3,
                "vector_mrr": mean_vector_mrr,
            },
            primary="hit@3",
            n_cases=30,
            model="ollama/qwen3-embedding:0.6b",
            prompt_version=None,
            notes="ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases.",
            failures=failures,
        )
    )

    assert mean_ranked_hit3 >= 0.8, f"Ranked hit@3 ({mean_ranked_hit3:.4f}) must be >= 0.8"
