"""Live integration benchmark for hybrid retrieval using real Ollama embeddings."""

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbeddingClient
from app.config import get_settings
from app.domain.country import Country
from app.services.markdown_sections import parse_sections
from app.services.retrieval import hybrid_search
from app.services.rulebook_store import add_document


@pytest.mark.live
def test_live_retrieval_benchmark(db_session: Session) -> None:
    """Benchmark hybrid retrieval against 8 questions on fake rulebook using Ollama embeddings.

    Ingests the fake rulebook, runs all 8 questions, computes recall@5 and MRR,
    prints both metrics, and asserts recall@5 >= 0.75.
    """
    settings = get_settings()
    embedder = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model="qwen3-embedding:0.6b",
        timeout_seconds=settings.llm_timeout_seconds,
    )

    fixture_dir = Path(__file__).parents[1] / "fixtures" / "rulebook"
    sample_rules_path = fixture_dir / "sample_rules.md"
    questions_path = fixture_dir / "questions.json"

    markdown_text = sample_rules_path.read_text(encoding="utf-8")
    sections = parse_sections(markdown_text)

    add_document(
        db_session,
        embedder,
        slug="sample-rules-live",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Fake rulebook for live retrieval evaluation.",
        file_sha256="0" * 64,
        sections=sections,
    )

    questions_data = json.loads(questions_path.read_text(encoding="utf-8"))
    assert len(questions_data) == 8

    recalls_at_5: list[float] = []
    reciprocal_ranks: list[float] = []

    for item in questions_data:
        query = item["q"]
        expected_heading = item["expected"]

        hits = hybrid_search(
            db_session,
            embedder,
            query,
            jurisdiction=Country.JP,
            k=5,
            candidates=20,
        )

        found_rank: int | None = None
        for rank, hit in enumerate(hits, start=1):
            if hit.heading == expected_heading:
                found_rank = rank
                break

        if found_rank is not None and found_rank <= 5:
            recalls_at_5.append(1.0)
            reciprocal_ranks.append(1.0 / found_rank)
        else:
            recalls_at_5.append(0.0)
            reciprocal_ranks.append(0.0)

    recall_at_5 = sum(recalls_at_5) / len(recalls_at_5)
    mrr = sum(reciprocal_ranks) / len(reciprocal_ranks)

    print("\nLive Retrieval Benchmark Results:")
    print(f"Recall@5: {recall_at_5:.4f}")
    print(f"MRR:      {mrr:.4f}")

    assert recall_at_5 >= 0.75
