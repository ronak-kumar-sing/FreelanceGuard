"""Evaluation benchmark for Clarity Gate AI feature."""

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.features.clarity_gate import PROMPT_VERSION, Goal, check_goal
from app.ai.llm_client import LLMError
from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from tests.evals.framework import EvalResult, save_result

GOALS_PATH = Path(__file__).resolve().parent / "goals.json"


def _compute_cohen_kappa(tp: int, fp: int, tn: int, fn: int) -> float:
    """Compute Cohen's Kappa by hand for binary classification."""
    total = tp + fp + tn + fn
    if total == 0:
        return 0.0
    po = (tp + tn) / total
    p_vague_actual = (tp + fn) / total
    p_vague_pred = (tp + fp) / total
    p_clear_actual = (fp + tn) / total
    p_clear_pred = (tn + fn) / total
    pe = (p_vague_actual * p_vague_pred) + (p_clear_actual * p_clear_pred)
    if pe >= 1.0:
        return 1.0 if po >= 1.0 else 0.0
    return (po - pe) / (1.0 - pe)


@pytest.mark.live
@pytest.mark.eval
def test_clarity_gate_eval(db_session: Session) -> None:
    """Benchmark clarity gate against 50 labelled goals using local Ollama."""
    goals = json.loads(GOALS_PATH.read_text(encoding="utf-8"))

    if any(g.get("label") is None for g in goals):
        pytest.skip("Label the goals first: uv run python -m tests.evals.clarity_gate.label")

    settings = get_settings()
    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    today = date.today()
    tp = 0
    fp = 0
    tn = 0
    fn = 0
    failures: list[dict] = []

    try:
        for item in goals:
            goal_id = item["id"]
            title = item["title"]
            done_when = item["done_when"]
            label = item["label"]

            goal = Goal(title=title, done_when=tuple(done_when))

            try:
                result = check_goal(client, db_session, goal, today=today)
            except LLMError as err:
                failures.append({"case_id": goal_id, "reason": type(err).__name__})
                if label == "vague":
                    fn += 1
                else:
                    fp += 1
                continue

            prediction = "clear" if result.passed else "vague"

            if label == "vague":
                if prediction == "vague":
                    tp += 1
                else:
                    fn += 1
                    failures.append(
                        {
                            "case_id": goal_id,
                            "reason": (
                                f"Disagreed: predicted={prediction}, label={label}, "
                                f"score={result.score}"
                            ),
                        }
                    )
            else:
                if prediction == "clear":
                    tn += 1
                else:
                    fp += 1
                    failures.append(
                        {
                            "case_id": goal_id,
                            "reason": (
                                f"Disagreed: predicted={prediction}, label={label}, "
                                f"score={result.score}"
                            ),
                        }
                    )

        total = tp + fp + tn + fn
        agreement = (tp + tn) / total if total > 0 else 0.0
        vague_recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        vague_precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        cohen_kappa = _compute_cohen_kappa(tp, fp, tn, fn)

        save_result(
            EvalResult(
                feature="clarity_gate",
                metrics={
                    "agreement": agreement,
                    "vague_recall": vague_recall,
                    "vague_precision": vague_precision,
                    "cohen_kappa": cohen_kappa,
                    "tp": float(tp),
                    "fp": float(fp),
                    "tn": float(tn),
                    "fn": float(fn),
                },
                primary="agreement",
                n_cases=len(goals),
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                failures=failures,
            )
        )
    finally:
        client.close()
