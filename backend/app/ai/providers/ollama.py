"""Ollama provider adapter for local LLM inference."""

from typing import Any

import httpx

from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion


class OllamaClient:
    """Client for local Ollama chat API."""

    provider: str = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_seconds: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Initialize Ollama client."""
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=float(timeout_seconds),
            transport=transport,
        )

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        """Post a chat request to Ollama and return the raw JSON completion."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": json_schema,
            "think": False,
            "options": {
                "temperature": 0,
                "num_predict": max_output_tokens,
            },
        }

        try:
            response = self._client.post("/api/chat", json=payload)
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"Ollama request failed: {exc}") from exc

        if not response.is_success:
            raise LLMUnavailable(f"Ollama returned HTTP {response.status_code}")

        try:
            data = response.json()
        except Exception as exc:
            raise LLMUnavailable(f"Ollama returned invalid JSON response: {exc}") from exc

        message = data.get("message")
        if not isinstance(message, dict):
            raise LLMUnavailable("Ollama response missing message object")

        content = message.get("content", "")
        input_tokens = data.get("prompt_eval_count") or 0
        output_tokens = data.get("eval_count") or 0

        usage = LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thought_tokens=0,
        )
        return RawCompletion(text=content, usage=usage, model=self.model)

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()
