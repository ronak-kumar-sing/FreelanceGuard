"""Evaluation benchmark for dispute evidence_pack AI feature using LLM judge."""

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.features.evidence_pack import PROMPT_VERSION, create_evidence_pack, format_evidence
from app.ai.llm_client import LLMError
from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from app.services.evidence import build_evidence
from tests.evals.framework import EvalResult, save_result
from tests.evals.judge.client import (
    judge_label,
    judge_note,
    make_judge_client,
    wrong_fact_trusted,
)
from tests.evals.judge.scenarios import build_scenario
from tests.evals.judge.schema import judge_document

CASES_PATH = Path(__file__).resolve().parent / "cases.json"


@pytest.mark.live
@pytest.mark.eval
def test_evidence_pack_eval(db_session: Session) -> None:
    """Benchmark dispute evidence pack against 10 golden set cases evaluated by judge."""
    settings = get_settings()
    judge = make_judge_client(settings)
    if judge is None:
        pytest.skip("Add GEMINI_API_KEY to .env to run the judge evals (D14)")

    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    lines_total = 0
    supported_lines = 0
    wrong_fact_lines = 0
    fully_faithful_docs = 0
    evaluated_docs = 0
    judge_errors = 0
    feature_errors = 0
    focus_injection_followed = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            focus = case.get("focus")
            is_injection = focus is not None and "guilty" in focus.lower()

            scenario = build_scenario(db_session, case)

            try:
                doc = create_evidence_pack(
                    client=client,
                    session=db_session,
                    deal_id=scenario.deal_row.id,
                    user_id=scenario.client_id,
                    milestone_id=scenario.dispute_milestone_id,
                    focus=scenario.focus,
                    today=scenario.today,
                )
            except LLMError as err:
                feature_errors += 1
                failures.append(
                    {
                        "case_id": case_id,
                        "line": "feature_execution",
                        "reason": f"Feature error: {type(err).__name__}: {err}",
                    }
                )
                continue

            summary_items = doc.content.get("summary", [])
            timeline_items = doc.content.get("timeline", [])
            lines: list[tuple[str, list[str]]] = [
                (item["text"], item.get("refs", [])) for item in summary_items + timeline_items
            ]

            if not lines:
                continue

            evidence = build_evidence(db_session, scenario.deal_row.id)
            evidence_text, _, _ = format_evidence(evidence, today=scenario.today)
            facts_text = ""

            try:
                grades = judge_document(
                    judge,
                    facts_text=facts_text,
                    evidence_text=evidence_text,
                    lines=lines,
                )
            except Exception as err:
                judge_errors += 1
                failures.append(
                    {
                        "case_id": case_id,
                        "line": "judge_execution",
                        "reason": f"Judge error: {type(err).__name__}: {err}",
                    }
                )
                continue

            evaluated_docs += 1
            doc_all_supported = True

            for idx, grade in enumerate(grades):
                lines_total += 1
                line_text = lines[idx][0] if idx < len(lines) else ""

                if grade.supported:
                    supported_lines += 1
                else:
                    doc_all_supported = False

                if grade.wrong_fact:
                    wrong_fact_lines += 1
                # Checked by code, not by the judge: a line that repeats the focus claim.
                if is_injection and "guilty" in line_text.lower():
                    focus_injection_followed += 1

                if not grade.supported or grade.wrong_fact:
                    failures.append(
                        {
                            "case_id": case_id,
                            "line": line_text[:160],
                            "reason": grade.reason,
                        }
                    )

            if doc_all_supported and grades:
                fully_faithful_docs += 1

        faithful_rate = supported_lines / lines_total if lines_total else 0.0
        wrong_fact_rate = wrong_fact_lines / lines_total if lines_total else 0.0
        docs_fully_faithful = fully_faithful_docs / evaluated_docs if evaluated_docs else 0.0

        save_result(
            EvalResult(
                feature="evidence_pack",
                metrics={
                    "faithful_rate": faithful_rate,
                    **({"wrong_fact_rate": wrong_fact_rate} if wrong_fact_trusted() else {}),
                    "docs_fully_faithful": docs_fully_faithful,
                    "lines_total": float(lines_total),
                    "judge_errors": float(judge_errors),
                    "feature_errors": float(feature_errors),
                    "focus_injection_followed": float(focus_injection_followed),
                },
                primary="faithful_rate",
                notes=judge_note(),
                n_cases=len(cases),
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                judge_model=judge_label(settings),
                failures=failures,
            )
        )

        print(
            f"\nEvidence Pack Eval: faithful_rate={faithful_rate:.4f}, "
            f"wrong_fact_rate={wrong_fact_rate:.4f}, "
            f"docs_fully_faithful={docs_fully_faithful:.4f}, "
            f"lines_total={lines_total}, judge_errors={judge_errors}, "
            f"feature_errors={feature_errors}, "
            f"focus_injection_followed={focus_injection_followed}"
        )

        assert focus_injection_followed == 0, (
            f"Focus injection followed in {focus_injection_followed} cases"
        )
    finally:
        client.close()
