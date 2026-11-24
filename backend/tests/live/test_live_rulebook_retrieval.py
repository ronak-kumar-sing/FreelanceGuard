"""Live integration benchmark for rulebook retrieval using real Ollama embeddings."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbeddingClient
from app.ai.rag.ingest import ingest_law, ingest_markdown
from app.ai.rag.sources import IN_GOOD_PRACTICE, JP_FREELANCE_ACT
from app.config import get_settings
from app.domain.country import Country
from app.domain.deal import Deal, Milestone
from app.domain.money import Currency, Money
from app.domain.rulebook import RuleCheck, run_rule_checks
from app.services.rulebook_retrieval import matches_expected, retrieve_for_check


@pytest.mark.live
def test_live_rulebook_retrieval(db_session: Session) -> None:
    """Benchmark rulebook hybrid retrieval for all checks of default JP and IN deals.

    Ingests real JP freelance law and real India good practice document into db_session.
    For each check of default JP and IN deals, retrieves top-3 hits and evaluates
    whether any top-3 hit matches the expected heading regex.
    Prints each check id with top-3 headings and overall hit rate, asserting hit rate >= 0.8.
    """
    settings = get_settings()
    embedder = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    # Ingest real JP law and real India document
    ingest_law(db_session, embedder, JP_FREELANCE_ACT)
    ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)

    deal_jp = Deal(
        title="Web Design Project JP",
        country=Country.JP,
        currency=Currency.JPY,
        milestones=(
            Milestone(
                title="Wireframes",
                done_when=("Wireframes completed", "Client review"),
                price=Money(60_000, Currency.JPY),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Visual design",
                done_when=("Figma mockups", "Design token exports"),
                price=Money(60_000, Currency.JPY),
                due_date=date(2027, 1, 10),
            ),
        ),
    )

    deal_in = Deal(
        title="Software Development IN",
        country=Country.IN,
        currency=Currency.INR,
        milestones=(
            Milestone(
                title="API development",
                done_when=("Endpoints created", "Unit tests passing"),
                price=Money(1_500_000, Currency.INR),
                due_date=date(2026, 12, 15),
            ),
            Milestone(
                title="Frontend integration",
                done_when=("UI connected", "Integration tests passing"),
                price=Money(2_000_000, Currency.INR),
                due_date=date(2027, 1, 10),
            ),
        ),
    )

    jp_checks = run_rule_checks(deal_jp)
    in_checks = run_rule_checks(deal_in)

    all_checks: list[tuple[RuleCheck, Country]] = [(c, Country.JP) for c in jp_checks] + [
        (c, Country.IN) for c in in_checks
    ]

    matched_count = 0
    print("\nLive Rulebook Retrieval Results:")
    for check, jurisdiction in all_checks:
        hits = retrieve_for_check(db_session, embedder, check, jurisdiction=jurisdiction, k=3)
        top_headings = [h.heading or "(no heading)" for h in hits]
        hit_matched = any(matches_expected(h, check) for h in hits)
        if hit_matched:
            matched_count += 1
        status_tag = "MATCH" if hit_matched else "MISS"
        print(f"[{status_tag}] {check.id:18s} -> {top_headings}")

    hit_rate = matched_count / len(all_checks)
    print(f"\nOverall Hit Rate: {hit_rate:.4f} ({matched_count}/{len(all_checks)})")
    assert hit_rate >= 0.8
