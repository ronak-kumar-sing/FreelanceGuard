"""Text embedding client interface and Ollama provider for DealGuard."""

from collections.abc import Sequence
from typing import Final, Protocol

import httpx

from app.ai.llm_client import LLMUnavailable

EMBEDDING_DIM: Final = 1024
DEFAULT_BATCH_SIZE: Final = 32


class EmbeddingDimensionError(ValueError):
    """Raised when an embedding vector does not match the expected dimension."""


class EmbeddingClient(Protocol):
    """Protocol for text embedding clients."""

    model: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate embedding vectors for the given texts."""
        ...


class OllamaEmbeddingClient:
    """Client for generating text embeddings using Ollama's /api/embed endpoint."""

    provider: str = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Initialize Ollama embedding client."""
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=float(timeout_seconds),
            transport=transport,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate embeddings for texts, batching at most 32 texts per request."""
        if not texts:
            return []

        results: list[list[float]] = []
        text_list = list(texts)

        for i in range(0, len(text_list), DEFAULT_BATCH_SIZE):
            batch = text_list[i : i + DEFAULT_BATCH_SIZE]
            payload = {
                "model": self.model,
                "input": batch,
                "truncate": True,
            }

            try:
                response = self._client.post("/api/embed", json=payload)
            except httpx.HTTPError as exc:
                raise LLMUnavailable(f"Ollama embedding request failed: {exc}") from exc

            if not response.is_success:
                raise LLMUnavailable(f"Ollama returned HTTP {response.status_code}")

            try:
                data = response.json()
            except Exception as exc:
                raise LLMUnavailable(f"Ollama returned invalid JSON response: {exc}") from exc

            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list):
                raise LLMUnavailable("Ollama response missing embeddings list")

            for vec in embeddings:
                if not isinstance(vec, list) or len(vec) != EMBEDDING_DIM:
                    actual_len = len(vec) if isinstance(vec, list) else "not-a-list"
                    raise EmbeddingDimensionError(
                        f"Expected embedding dimension {EMBEDDING_DIM}, got {actual_len}"
                    )

            results.extend(embeddings)

        return results

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()

    def __enter__(self) -> "OllamaEmbeddingClient":
        """Enter context manager."""
        return self

    def __exit__(self, *args: object) -> None:
        """Exit context manager."""
        self.close()
