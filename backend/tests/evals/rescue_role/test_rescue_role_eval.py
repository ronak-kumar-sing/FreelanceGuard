"""Evaluation benchmark for rescue_role skills AI feature."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.profile import SKILLS
from app.services.contracts import accept_version, create_deal
from app.services.rescue import PROMPT_VERSION, suggest_skills
from tests.evals.framework import EvalResult, save_result

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.mark.live
@pytest.mark.eval
def test_rescue_role_eval(db_session: Session) -> None:
    """Benchmark rescue skill suggestion against 20 golden set cases using local Ollama."""
    seed_users(db_session)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    deal = Deal(
        title="Minimal ghosted deal for rescue eval",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Placeholder milestone",
                done_when=("Placeholder task",),
                price=Money(10_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
        ),
    )
    deal_row = create_deal(db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False)
    accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

    total_required_skills = 0
    total_required_chosen = 0
    total_chosen_skills = 0
    total_chosen_valid = 0
    any_required_count = 0
    fallback_count = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            required = set(case["required_skills"])
            milestones_spec = case["milestones"]

            role = {
                "milestones": [
                    {
                        "position": idx,
                        "title": m["title"],
                        "done_when": list(m["done_when"]),
                    }
                    for idx, m in enumerate(milestones_spec, start=1)
                ]
            }

            skills, skills_source, ai_run_id = suggest_skills(
                client=client,
                session=db_session,
                deal_id=deal_row.id,
                user_id=CLIENT_ID,
                today=TODAY,
                role=role,
            )

            chosen = set(skills)
            overlap = required & chosen

            total_required_skills += len(required)
            total_required_chosen += len(overlap)
            total_chosen_skills += len(chosen)
            total_chosen_valid += len(chosen & SKILLS)

            if len(overlap) >= 1:
                any_required_count += 1
            if skills_source != "ai":
                fallback_count += 1

            if len(overlap) < len(required):
                failures.append(
                    {
                        "case_id": case_id,
                        "required": sorted(required),
                        "chosen": sorted(chosen),
                        "missing": sorted(required - chosen),
                        "skills_source": skills_source,
                    }
                )

        total_cases = len(cases)
        required_recall = (
            total_required_chosen / total_required_skills if total_required_skills else 0.0
        )
        any_required_rate = any_required_count / total_cases if total_cases else 0.0
        valid_rate = total_chosen_valid / total_chosen_skills if total_chosen_skills else 1.0
        fallback_rate = fallback_count / total_cases if total_cases else 0.0

        save_result(
            EvalResult(
                feature="rescue_role",
                metrics={
                    "required_recall": required_recall,
                    "any_required_rate": any_required_rate,
                    "valid_rate": valid_rate,
                    "fallback_rate": fallback_rate,
                },
                primary="required_recall",
                n_cases=total_cases,
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                failures=failures,
            )
        )

        print(
            f"\nRescue Skills Eval: required_recall={required_recall:.4f}, "
            f"any_required_rate={any_required_rate:.4f}, "
            f"valid_rate={valid_rate:.4f}, fallback_rate={fallback_rate:.4f}"
        )

        assert valid_rate == 1.0, f"Expected valid_rate 1.0, got {valid_rate}"
    finally:
        client.close()
