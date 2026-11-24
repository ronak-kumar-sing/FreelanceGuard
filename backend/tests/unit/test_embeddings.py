"""Unit tests for embedding clients and batching."""

import json
import math

import httpx
import pytest

from app.ai.embeddings import (
    EMBEDDING_DIM,
    EmbeddingDimensionError,
    OllamaEmbeddingClient,
)
from app.ai.llm_client import LLMUnavailable
from app.ai.testing import FakeEmbeddingClient


def test_request_body_shape() -> None:
    """OllamaEmbeddingClient posts to /api/embed with the correct JSON payload shape."""
    recorded_requests: list[httpx.Request] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        recorded_requests.append(request)
        return httpx.Response(
            200,
            json={
                "model": "qwen3-embedding:0.6b",
                "embeddings": [[0.0] * EMBEDDING_DIM],
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = OllamaEmbeddingClient(
        base_url="http://localhost:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=30,
        transport=transport,
    )

    results = client.embed(["test input text"])

    assert len(results) == 1
    assert len(results[0]) == EMBEDDING_DIM
    assert len(recorded_requests) == 1

    request = recorded_requests[0]
    assert request.url.path == "/api/embed"
    assert request.method == "POST"

    body = json.loads(request.content)
    assert body == {
        "model": "qwen3-embedding:0.6b",
        "input": ["test input text"],
        "truncate": True,
    }


def test_batching_70_texts_three_requests() -> None:
    """Embedding 70 texts splits into 3 requests of at most 32 texts each."""
    batch_sizes: list[int] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        inputs = body["input"]
        batch_sizes.append(len(inputs))
        return httpx.Response(
            200,
            json={
                "model": "qwen3-embedding:0.6b",
                "embeddings": [[0.0] * EMBEDDING_DIM for _ in inputs],
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = OllamaEmbeddingClient(
        base_url="http://localhost:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=30,
        transport=transport,
    )

    texts = [f"sample text number {i}" for i in range(70)]
    results = client.embed(texts)

    assert len(results) == 70
    assert batch_sizes == [32, 32, 6]


def test_wrong_dimension_raises_embedding_dimension_error() -> None:
    """A returned embedding with wrong dimension raises EmbeddingDimensionError."""

    def handle_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen3-embedding:0.6b",
                "embeddings": [[0.1] * 512],  # Expected 1024
            },
        )

    transport = httpx.MockTransport(handle_request)
    client = OllamaEmbeddingClient(
        base_url="http://localhost:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=30,
        transport=transport,
    )

    with pytest.raises(EmbeddingDimensionError, match="Expected embedding dimension 1024, got 512"):
        client.embed(["some text"])


def test_http_error_raises_llm_unavailable() -> None:
    """HTTP errors and network failures raise LLMUnavailable."""

    def handle_server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "model crashed"})

    transport_500 = httpx.MockTransport(handle_server_error)
    client_500 = OllamaEmbeddingClient(
        base_url="http://localhost:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=30,
        transport=transport_500,
    )

    with pytest.raises(LLMUnavailable, match="Ollama returned HTTP 500"):
        client_500.embed(["some text"])

    def handle_network_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    transport_net = httpx.MockTransport(handle_network_error)
    client_net = OllamaEmbeddingClient(
        base_url="http://localhost:11434",
        model="qwen3-embedding:0.6b",
        timeout_seconds=30,
        transport=transport_net,
    )

    with pytest.raises(LLMUnavailable, match="Ollama embedding request failed"):
        client_net.embed(["some text"])


def test_fake_embedding_client_deterministic_and_unit_length() -> None:
    """FakeEmbeddingClient generates deterministic unit vectors of length 1024."""
    client = FakeEmbeddingClient()

    results_1 = client.embed(["test document chunk"])
    results_2 = client.embed(["test document chunk"])

    assert len(results_1) == 1
    assert len(results_2) == 1

    vec_1 = results_1[0]
    vec_2 = results_2[0]

    # Length matches EMBEDDING_DIM
    assert len(vec_1) == EMBEDDING_DIM
    assert len(vec_2) == EMBEDDING_DIM

    # Deterministic: same text gives identical vector
    assert vec_1 == vec_2

    # Unit length: L2 norm is 1.0
    norm = math.sqrt(sum(x * x for x in vec_1))
    assert math.isclose(norm, 1.0, rel_tol=1e-5)

    # Different text gives different vector
    results_3 = client.embed(["completely different text chunk"])
    vec_3 = results_3[0]
    assert vec_1 != vec_3

    norm_3 = math.sqrt(sum(x * x for x in vec_3))
    assert math.isclose(norm_3, 1.0, rel_tol=1e-5)
