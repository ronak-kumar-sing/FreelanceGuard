"""Unit tests for Gemini embedding client batching, retries, and formatting."""

import json
import math

import httpx
import pytest
from pydantic import SecretStr

from app.ai.embeddings import EMBEDDING_DIM, EmbeddingDimensionError, GeminiEmbeddingClient
from app.ai.llm_client import LLMUnavailable


def test_batching_250_texts_three_requests_in_order() -> None:
    """Embedding 250 texts splits into 3 requests (100, 100, 50) in order with proper payload."""
    recorded_requests: list[httpx.Request] = []
    fake_sleeps: list[float] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        recorded_requests.append(request)
        body = json.loads(request.content)
        reqs = body["requests"]
        val = 2.0 / math.sqrt(EMBEDDING_DIM)
        embeddings = [{"values": [val] * EMBEDDING_DIM} for _ in reqs]
        return httpx.Response(200, json={"embeddings": embeddings})

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-secret-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
        sleep_fn=fake_sleeps.append,
    )

    texts = [f"sample text {i}" for i in range(250)]
    vectors = client.embed(texts)

    assert len(vectors) == 250
    assert len(recorded_requests) == 3
    assert len(fake_sleeps) == 0

    batch_counts = []
    text_offset = 0
    for req in recorded_requests:
        assert "fake-secret-key" not in str(req.url)
        assert req.headers["x-goog-api-key"] == "fake-secret-key"
        assert req.headers["content-type"] == "application/json"
        assert req.url.path == "/v1beta/models/gemini-embedding-001:batchEmbedContents"

        body = json.loads(req.content)
        reqs = body["requests"]
        batch_counts.append(len(reqs))

        for j, item in enumerate(reqs):
            assert item["model"] == "models/gemini-embedding-001"
            assert item["taskType"] == "SEMANTIC_SIMILARITY"
            assert item["outputDimensionality"] == 1024
            assert item["content"]["parts"][0]["text"] == f"sample text {text_offset + j}"

        text_offset += len(reqs)

    assert batch_counts == [100, 100, 50]

    for vec in vectors:
        assert len(vec) == EMBEDDING_DIM
        norm = math.sqrt(sum(x * x for x in vec))
        assert math.isclose(norm, 1.0, abs_tol=1e-5)


def test_wrong_count_raises_embedding_dimension_error() -> None:
    """A response returning fewer embeddings than requested raises EmbeddingDimensionError."""

    def handle_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "embeddings": [{"values": [0.1] * EMBEDDING_DIM}],
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
    )

    with pytest.raises(EmbeddingDimensionError, match="Expected 2 embeddings, got 1"):
        client.embed(["text 1", "text 2"])


def test_wrong_length_raises_embedding_dimension_error() -> None:
    """An embedding with length not equal to 1024 raises EmbeddingDimensionError."""

    def handle_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "embeddings": [{"values": [0.1] * 512}],
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
    )

    with pytest.raises(EmbeddingDimensionError, match="Expected embedding dimension 1024, got 512"):
        client.embed(["text 1"])


def test_rate_limit_429_then_200_retries() -> None:
    """A 429 response is retried with wait time and succeeds when next call returns 200."""
    call_count = 0
    fake_sleeps: list[float] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "3"},
                json={"error": {"message": "Resource exhausted"}},
            )
        return httpx.Response(
            200,
            json={
                "embeddings": [{"values": [1.0 / math.sqrt(EMBEDDING_DIM)] * EMBEDDING_DIM}],
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
        sleep_fn=fake_sleeps.append,
    )

    results = client.embed(["test text"])
    assert len(results) == 1
    assert call_count == 2
    assert fake_sleeps == [3.0]


def test_server_errors_500_retries_and_raises() -> None:
    """Three consecutive 500 responses exhaust retries and raise LLMUnavailable."""
    call_count = 0
    fake_sleeps: list[float] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            500,
            json={"error": {"message": "Internal server error"}},
        )

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
        sleep_fn=fake_sleeps.append,
    )

    with pytest.raises(LLMUnavailable, match="Gemini returned HTTP 500"):
        client.embed(["test text"])

    assert call_count == 4
    assert fake_sleeps == [2.0, 4.0, 8.0]


def test_empty_input_no_request() -> None:
    """Empty input texts return [] immediately without making any HTTP request."""
    call_count = 0

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(200, json={"embeddings": []})

    transport = httpx.MockTransport(handle_request)
    client = GeminiEmbeddingClient(
        api_key=SecretStr("fake-key"),
        model="gemini-embedding-001",
        timeout_seconds=30.0,
        transport=transport,
    )

    results = client.embed([])
    assert results == []
    assert call_count == 0
