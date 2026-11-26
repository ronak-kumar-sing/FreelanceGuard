"""Evaluation benchmark for rulebook_check AI feature."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbeddingClient
from app.ai.features.rulebook_check import PROMPT_VERSION, create_rulebook_check
from app.ai.providers.ollama import OllamaClient
from app.ai.rag.ingest import ingest_law, ingest_markdown
from app.ai.rag.sources import IN_GOOD_PRACTICE, JP_FREELANCE_ACT
from app.config import get_settings
from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.domain.clauses import ContractTerms
from app.domain.contract import contract_hash
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.rulebook import run_rule_checks
from app.services.contracts import accept_version, create_deal
from app.services.rulebook_retrieval import matches_expected
from tests.evals.framework import EvalResult, save_result

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


class _Hit:
    """Lightweight hit wrapper for matches_expected heading evaluation."""

    def __init__(self, heading: str | None) -> None:
        self.heading = heading


@pytest.mark.live
@pytest.mark.eval
def test_rulebook_check_eval(db_session: Session) -> None:
    """Benchmark rulebook check against 20 golden set cases using local Ollama."""
    seed_users(db_session)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))

    settings = get_settings()
    client = OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
    embedder = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    # 1. Ingest real JP law and India reference documents
    ingest_law(db_session, embedder, JP_FREELANCE_ACT)
    ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)

    total_expected_checks = 0
    correct_status_checks = 0
    status_failures = 0
    expected_missing_count = 0
    found_missing_count = 0

    total_saved_checks = 0
    retrieval_hits = 0
    total_explained_checks = 0
    correct_citation_checks = 0
    total_cited_refs = 0
    correct_cited_refs = 0
    explained_checks_count = 0
    failures: list[dict] = []

    try:
        for case in cases:
            case_id = case["id"]
            country = Country(case["country"])
            currency = Currency(case["currency"])
            terms = ContractTerms(**case.get("terms", {}))
            milestones = tuple(
                Milestone(
                    title=m["title"],
                    done_when=tuple(m["done_when"]),
                    price=Money(m["price_amount"], currency),
                    due_date=date.fromisoformat(m["due_date"]),
                )
                for m in case["milestones"]
            )
            deal = Deal(
                title=case["title"],
                country=country,
                currency=currency,
                milestones=milestones,
                terms=terms,
            )

            # Build locked deal as in live tests
            deal_row = create_deal(
                db_session, CLIENT_ID, FREELANCER_ID, deal, NOW, clarity_required=False
            )
            accept_version(db_session, deal_row.id, FREELANCER_ID, 1, contract_hash(deal), NOW)

            # Execute rulebook check
            doc = create_rulebook_check(
                client=client,
                embedder=embedder,
                session=db_session,
                deal_id=deal_row.id,
                user_id=CLIENT_ID,
                today=TODAY,
            )

            expected_statuses = case["expected"]
            domain_checks = run_rule_checks(deal)
            domain_checks_by_id = {c.id: c for c in domain_checks}
            saved_checks = doc.content.get("checks", [])
            saved_checks_by_id = {sc["id"]: sc for sc in saved_checks}

            # Count status over EXPECTED checks
            for exp_id, exp_status in expected_statuses.items():
                total_expected_checks += 1
                sc = saved_checks_by_id.get(exp_id)
                if sc is None:
                    status_failures += 1
                    failures.append(
                        {
                            "case_id": case_id,
                            "check_id": exp_id,
                            "reason": f"status expected {exp_status}, got absent",
                        }
                    )
                elif sc["status"] != exp_status:
                    status_failures += 1
                    failures.append(
                        {
                            "case_id": case_id,
                            "check_id": exp_id,
                            "reason": f"status expected {exp_status}, got {sc['status']}",
                        }
                    )
                else:
                    correct_status_checks += 1

                # Missing found rate
                if exp_status == "missing":
                    expected_missing_count += 1
                    if sc is not None and sc["status"] == "missing":
                        found_missing_count += 1

            # Count saved checks not in expected as status failure
            for sc in saved_checks:
                saved_id = sc["id"]
                if saved_id not in expected_statuses:
                    status_failures += 1
                    failures.append(
                        {
                            "case_id": case_id,
                            "check_id": saved_id,
                            "reason": f"status expected absent, got {sc.get('status')}",
                        }
                    )

            # Other metrics computed over saved checks
            for sc in saved_checks:
                check_id = sc["id"]
                rule_check = domain_checks_by_id.get(check_id)
                if rule_check is None:
                    continue
                total_saved_checks += 1

                # Retrieval hit@3
                citations = sc.get("citations", [])
                hit_matched = any(
                    matches_expected(_Hit(cit.get("heading")), rule_check) for cit in citations
                )
                if hit_matched:
                    retrieval_hits += 1

                # AI Explanation citations
                explanation = sc.get("explanation")
                if explanation is not None:
                    explained_checks_count += 1
                    total_explained_checks += 1
                    citations_by_ref = {cit["ref"]: cit for cit in citations}
                    cited_refs = sc.get("refs", [])

                    matching_refs = [
                        ref
                        for ref in cited_refs
                        if ref in citations_by_ref
                        and matches_expected(_Hit(citations_by_ref[ref].get("heading")), rule_check)
                    ]

                    if matching_refs:
                        correct_citation_checks += 1
                    else:
                        cited_headings = [
                            citations_by_ref[r].get("heading")
                            for r in cited_refs
                            if r in citations_by_ref
                        ]
                        failures.append(
                            {
                                "case_id": case_id,
                                "check_id": check_id,
                                "reason": (
                                    f"Expected heading {rule_check.expected_heading}, "
                                    f"cited headings: {cited_headings}"
                                ),
                            }
                        )

                    for ref in cited_refs:
                        total_cited_refs += 1
                        if ref in citations_by_ref and matches_expected(
                            _Hit(citations_by_ref[ref].get("heading")), rule_check
                        ):
                            correct_cited_refs += 1

        status_accuracy = (
            max(0, total_expected_checks - status_failures) / total_expected_checks
            if total_expected_checks
            else 0.0
        )
        missing_found_rate = (
            found_missing_count / expected_missing_count if expected_missing_count else 1.0
        )
        retrieval_hit_at_3 = retrieval_hits / total_saved_checks if total_saved_checks else 0.0
        citation_correct_rate = (
            correct_citation_checks / total_explained_checks if total_explained_checks else 0.0
        )
        citation_precision = correct_cited_refs / total_cited_refs if total_cited_refs else 0.0
        explanations_available_rate = (
            explained_checks_count / total_saved_checks if total_saved_checks else 0.0
        )

        save_result(
            EvalResult(
                feature="rulebook_check",
                metrics={
                    "status_accuracy": status_accuracy,
                    "missing_found_rate": missing_found_rate,
                    "retrieval_hit@3": retrieval_hit_at_3,
                    "citation_correct_rate": citation_correct_rate,
                    "citation_precision": citation_precision,
                    "explanations_available_rate": explanations_available_rate,
                },
                primary="citation_correct_rate",
                n_cases=len(cases),
                model=f"{client.provider}/{client.model}",
                prompt_version=PROMPT_VERSION,
                failures=failures,
            )
        )

        print(
            f"\nRulebook Check: status_acc={status_accuracy:.4f}, "
            f"citation_correct_rate={citation_correct_rate:.4f}, "
            f"retrieval_hit@3={retrieval_hit_at_3:.4f}, "
            f"missing_found_rate={missing_found_rate:.4f}"
        )

        assert status_accuracy == 1.0, f"Expected status_accuracy 1.0, got {status_accuracy}"
    finally:
        client.close()
        embedder.close()
