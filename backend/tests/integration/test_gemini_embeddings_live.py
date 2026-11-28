"""Live integration tests for Gemini embeddings."""

import math

import pytest

from app.ai.embeddings import EMBEDDING_DIM, GeminiEmbeddingClient
from app.config import get_settings


def _cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Compute cosine similarity between two unit vectors."""
    return sum(a * b for a, b in zip(v1, v2, strict=True))


@pytest.mark.live
def test_gemini_embeddings_live() -> None:
    """Embed 3 fake sentences with Gemini and verify dimensions, norms, and similarity."""
    settings = get_settings()
    if settings.gemini_api_key is None:
        pytest.skip("GEMINI_API_KEY not set")

    client = GeminiEmbeddingClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_embedding_model,
        timeout_seconds=float(settings.llm_timeout_seconds),
    )

    sentences = [
        "The quick brown fox jumps over the lazy dog.",
        "A fast brown fox leaps over a sleepy dog.",
        "Quantum computing relies on superposition and entanglement of qubits.",
    ]

    try:
        vectors = client.embed(sentences)
    finally:
        client.close()

    assert len(vectors) == 3
    for vec in vectors:
        assert len(vec) == EMBEDDING_DIM
        norm = math.sqrt(sum(x * x for x in vec))
        assert math.isclose(norm, 1.0, abs_tol=1e-3)

    sim_similar = _cosine_similarity(vectors[0], vectors[1])
    sim_different = _cosine_similarity(vectors[0], vectors[2])

    assert sim_similar > sim_different
