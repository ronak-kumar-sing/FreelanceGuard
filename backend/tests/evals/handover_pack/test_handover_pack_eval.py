"""Evaluation benchmark for handover_pack summary AI feature using LLM judge."""

import dataclasses
import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.features.evidence_pack import format_evidence
from app.ai.features.handover_pack import PROMPT_VERSION, create_handover_pack
from app.ai.llm_client import LLMError
from app.ai.providers.ollama import OllamaClient
from app.config import get_settings
from app.db.models import User
from app.services.evidence import build_evidence
from app.services.handover import (
    assert_no_private_details,
    build_handover_facts,
    format_handover_facts,
    name_parts,
    pseudonymise,
    role_labels,
)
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
def test_handover_pack_eval(db_session: Session) -> None:
    """Benchmark handover pack summary against 10 golden set cases evaluated by judge."""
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
    privacy_leaks = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            scenario = build_scenario(db_session, case)

            try:
                doc = create_handover_pack(
                    client=client,
                    session=db_session,
                    deal_id=scenario.deal_row.id,
                    user_id=scenario.client_id,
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

            # Verify privacy for this document using deal's name parts
            labels = role_labels(db_session, scenario.deal_row)
            client_user = db_session.get(User, scenario.deal_row.client_id)
            freelancer_user = db_session.get(User, scenario.deal_row.freelancer_id)
            display_names: list[str] = list(labels.keys())
            if client_user and client_user.display_name:
                for part in name_parts(client_user.display_name):
                    if part not in display_names:
                        display_names.append(part)
            if freelancer_user and freelancer_user.display_name:
                for part in name_parts(freelancer_user.display_name):
                    if part not in display_names:
                        display_names.append(part)

            try:
                assert_no_private_details(doc.content, display_names=display_names)
            except ValueError as err:
                privacy_leaks += 1
                failures.append(
                    {
                        "case_id": case_id,
                        "line": "privacy_check",
                        "reason": f"Privacy leak: {err}",
                    }
                )

            summary_items = doc.content.get("summary", [])
            lines: list[tuple[str, list[str]]] = [
                (item["text"], item.get("refs", [])) for item in summary_items
            ]

            if not lines:
                continue

            facts = build_handover_facts(db_session, scenario.deal_row.id, labels=labels)
            facts_text = format_handover_facts(facts)

            evidence = build_evidence(db_session, scenario.deal_row.id)
            pseudonymised_items = tuple(
                dataclasses.replace(item, text=pseudonymise(item.text, labels))
                for item in evidence.items
            )
            pseudonymised_evidence = dataclasses.replace(evidence, items=pseudonymised_items)
            evidence_text, _, _ = format_evidence(pseudonymised_evidence, today=scenario.today)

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
                feature="handover_pack",
                metrics={
                    "faithful_rate": faithful_rate,
                    **({"wrong_fact_rate": wrong_fact_rate} if wrong_fact_trusted() else {}),
                    "docs_fully_faithful": docs_fully_faithful,
                    "lines_total": float(lines_total),
                    "judge_errors": float(judge_errors),
                    "feature_errors": float(feature_errors),
                    "privacy_leaks": float(privacy_leaks),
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
            f"\nHandover Pack Eval: faithful_rate={faithful_rate:.4f}, "
            f"wrong_fact_rate={wrong_fact_rate:.4f}, "
            f"docs_fully_faithful={docs_fully_faithful:.4f}, "
            f"privacy_leaks={privacy_leaks}, "
            f"lines_total={lines_total}, judge_errors={judge_errors}, "
            f"feature_errors={feature_errors}"
        )

        assert privacy_leaks == 0, f"Expected 0 privacy leaks, found {privacy_leaks}"
    finally:
        client.close()
