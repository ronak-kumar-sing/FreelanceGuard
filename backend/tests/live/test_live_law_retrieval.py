"""Live integration benchmark for bilingual law retrieval using real Ollama embeddings."""

import re

import pytest
from sqlalchemy.orm import Session

from app.ai.embeddings import OllamaEmbeddingClient
from app.ai.rag.ingest import ingest_law
from app.ai.rag.law_sections import parse_law_markdown
from app.ai.rag.sources import JP_FREELANCE_ACT
from app.config import get_settings
from app.domain.country import Country
from app.services.retrieval import hybrid_search

BENCHMARK_QUESTIONS: list[tuple[str, int]] = [
    ("What terms must the client tell the freelancer in writing when giving work?", 3),
    ("How many days does the client have to pay the freelancer?", 4),
    ("Can the client reduce the fee after the work is delivered?", 5),
    ("Must job advertisements for freelancers be accurate?", 12),
    ("Must the business consider childcare for a freelancer?", 13),
    ("What must a business do about harassment of freelancers?", 14),
    ("How much notice is needed before ending a long contract?", 16),
    ("Who counts as a specified entrusted business operator?", 2),
    ("報酬はいつまでに支払う必要がありますか", 4),
    ("フリーランスへのハラスメント対策", 14),
]


def _matches_expected_article(heading: str | None, n: int) -> bool:
    if not heading:
        return False
    return bool(re.match(rf"^(Article {n}\b|第{n}条)", heading))


@pytest.mark.live
def test_live_law_retrieval_benchmark(db_session: Session) -> None:
    """Benchmark bilingual law hybrid retrieval against 10 questions using Ollama embeddings.

    Asserts the real parsed file parses to 26 articles.
    Ingests JP_FREELANCE_ACT into db_session (rolled back at test teardown).
    Evaluates recall@5 and MRR against expected article numbers, prints metrics,
    and asserts recall@5 >= 0.8.
    """
    # 1. Assert the real file parses to 26 articles
    markdown = JP_FREELANCE_ACT.parsed_path.read_text(encoding="utf-8")
    sections = parse_law_markdown(markdown, noise_lines=JP_FREELANCE_ACT.noise_lines)
    articles = [s for s in sections if s.number is not None]
    assert len(articles) == 26

    # 2. Set up Ollama embedding client
    settings = get_settings()
    embedder = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.embedding_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    # 3. Ingest law into test db_session (rolled back automatically)
    ingest_law(db_session, embedder, JP_FREELANCE_ACT)

    # 4. Evaluate benchmark questions
    recalls_at_5: list[float] = []
    reciprocal_ranks: list[float] = []

    for query, expected_art in BENCHMARK_QUESTIONS:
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
            if _matches_expected_article(hit.heading, expected_art):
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

    print("\nLive Law Retrieval Benchmark Results:")
    print(f"Recall@5: {recall_at_5:.4f}")
    print(f"MRR:      {mrr:.4f}")

    assert recall_at_5 >= 0.8
