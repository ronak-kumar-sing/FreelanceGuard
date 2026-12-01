"""Text embedding client interface, Ollama, and Gemini providers for FreelanceGuard."""

import logging
import math
import time
from collections.abc import Callable, Sequence
from typing import Final, Protocol

import httpx
from pydantic import SecretStr

from app.ai.llm_client import LLMUnavailable

logger = logging.getLogger(__name__)

EMBEDDING_DIM: Final = 1024
DEFAULT_BATCH_SIZE: Final = 32
GEMINI_BATCH_SIZE: Final = 100
GEMINI_RETRY_WAITS: Final = (2.0, 4.0, 8.0)
GEMINI_MAX_RETRIES: Final = 3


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


class GeminiEmbeddingClient:
    """Client for generating text embeddings using Google Gemini's batchEmbedContents."""

    provider: str = "gemini"

    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        timeout_seconds: float,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        """Initialize Gemini embedding client."""
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._sleep_fn = sleep_fn
        self._headers = {
            "x-goog-api-key": self._api_key.get_secret_value(),
            "Content-Type": "application/json",
        }
        self._client = httpx.Client(
            base_url="https://generativelanguage.googleapis.com",
            timeout=float(timeout_seconds),
            transport=transport,
            headers=self._headers,
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate embeddings for texts, batching at most 100 texts per request."""
        if not texts:
            return []

        results: list[list[float]] = []
        text_list = list(texts)
        model_name = self.model.removeprefix("models/")
        endpoint = f"/v1beta/models/{model_name}:batchEmbedContents"

        for i in range(0, len(text_list), GEMINI_BATCH_SIZE):
            batch = text_list[i : i + GEMINI_BATCH_SIZE]
            payload = {
                "requests": [
                    {
                        "model": f"models/{model_name}",
                        "content": {"parts": [{"text": t}]},
                        "taskType": "SEMANTIC_SIMILARITY",
                        "outputDimensionality": EMBEDDING_DIM,
                    }
                    for t in batch
                ]
            }

            response: httpx.Response | None = None
            for attempt in range(GEMINI_MAX_RETRIES + 1):
                try:
                    response = self._client.post(
                        endpoint,
                        json=payload,
                        headers=self._headers,
                    )
                except httpx.HTTPError as exc:
                    raw_key = self._api_key.get_secret_value()
                    safe_exc = str(exc).replace(raw_key, "***")
                    raise LLMUnavailable(f"Gemini embedding request failed: {safe_exc}") from exc

                if response.is_success:
                    break

                status_code = response.status_code
                if (
                    status_code == 429 or 500 <= status_code < 600
                ) and attempt < GEMINI_MAX_RETRIES:
                    wait_time = GEMINI_RETRY_WAITS[attempt]
                    retry_after = response.headers.get("Retry-After")
                    if retry_after is not None:
                        try:
                            wait_time = float(retry_after)
                        except ValueError:
                            pass
                    logger.info(
                        "Gemini embedding HTTP %d, retrying in %.1fs (attempt %d/%d)",
                        status_code,
                        wait_time,
                        attempt + 1,
                        GEMINI_MAX_RETRIES,
                    )
                    self._sleep_fn(wait_time)
                    continue

                raw_key = self._api_key.get_secret_value()
                error_msg: str | None = None
                try:
                    err_json = response.json()
                    if isinstance(err_json, dict) and "error" in err_json:
                        err_obj = err_json["error"]
                        if isinstance(err_obj, dict):
                            error_msg = err_obj.get("message")
                        elif isinstance(err_obj, str):
                            error_msg = err_obj
                except Exception:
                    pass

                if error_msg:
                    safe_msg = str(error_msg).replace(raw_key, "***")
                    raise LLMUnavailable(f"Gemini returned HTTP {response.status_code}: {safe_msg}")
                raise LLMUnavailable(f"Gemini returned HTTP {response.status_code}")

            if response is None or not response.is_success:
                raise LLMUnavailable("Gemini embedding request failed after retries")

            try:
                data = response.json()
            except Exception as exc:
                raise LLMUnavailable(f"Gemini returned invalid JSON response: {exc}") from exc

            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list):
                raise LLMUnavailable("Gemini response missing embeddings list")

            if len(embeddings) != len(batch):
                raise EmbeddingDimensionError(
                    f"Expected {len(batch)} embeddings, got {len(embeddings)}"
                )

            for item in embeddings:
                if not isinstance(item, dict) or "values" not in item:
                    raise LLMUnavailable("Gemini embedding item missing values")
                values = item["values"]
                if not isinstance(values, list) or len(values) != EMBEDDING_DIM:
                    actual_len = len(values) if isinstance(values, list) else "not-a-list"
                    raise EmbeddingDimensionError(
                        f"Expected embedding dimension {EMBEDDING_DIM}, got {actual_len}"
                    )

                norm = math.sqrt(sum(x * x for x in values))
                normed = [x / norm for x in values] if norm > 0.0 else list(values)
                results.append(normed)

        return results

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()

    def __enter__(self) -> "GeminiEmbeddingClient":
        """Enter context manager."""
        return self

    def __exit__(self, *args: object) -> None:
        """Exit context manager."""
        self.close()
