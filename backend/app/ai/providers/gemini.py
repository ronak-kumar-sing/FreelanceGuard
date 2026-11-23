"""Google Gemini provider adapter using the Interactions API."""

from typing import Any

import httpx
from pydantic import SecretStr

from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion


class GeminiClient:
    """Client for Google Gemini Interactions API."""

    provider: str = "gemini"

    def __init__(
        self,
        api_key: SecretStr,
        model: str,
        timeout_seconds: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Initialize Gemini client."""
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self._headers = {
            "x-goog-api-key": self._api_key.get_secret_value(),
            "Content-Type": "application/json",
            "Api-Revision": "2026-05-20",
        }
        self._client = httpx.Client(
            base_url="https://generativelanguage.googleapis.com",
            timeout=float(timeout_seconds),
            transport=transport,
            headers=self._headers,
        )

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        max_output_tokens: int,
    ) -> RawCompletion:
        """Post an interaction request to Gemini and return the raw JSON completion."""
        payload = {
            "model": self.model,
            "input": user,
            "system_instruction": system,
            "generation_config": {
                "max_output_tokens": max_output_tokens,
                "thinking_level": "minimal",
            },
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": json_schema,
            },
            "stream": False,
            "store": False,
        }

        try:
            response = self._client.post(
                "/v1beta/interactions",
                json=payload,
                headers=self._headers,
            )
        except httpx.HTTPError as exc:
            raw_key = self._api_key.get_secret_value()
            safe_exc = str(exc).replace(raw_key, "***")
            raise LLMUnavailable(f"Gemini request failed: {safe_exc}") from exc

        if not response.is_success:
            raw_key = self._api_key.get_secret_value()
            error_msg = None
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

        try:
            data = response.json()
        except Exception as exc:
            raise LLMUnavailable(f"Gemini returned invalid JSON response: {exc}") from exc

        status = data.get("status")
        if status != "completed":
            raise LLMUnavailable(f"Gemini interaction status is '{status}'")

        text: str | None = None
        for step in data.get("steps", []):
            if isinstance(step, dict) and step.get("type") == "model_output":
                for content in step.get("content", []):
                    if isinstance(content, dict) and content.get("type") == "text":
                        text = content.get("text", "")
                        break
                if text is not None:
                    break

        if text is None:
            raise LLMUnavailable("Gemini response missing model_output text")

        usage_data = data.get("usage", {})
        input_tokens = usage_data.get("total_input_tokens") or 0
        output_tokens = usage_data.get("total_output_tokens") or 0
        thought_tokens = usage_data.get("total_thought_tokens") or 0

        usage = LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thought_tokens=thought_tokens,
        )
        return RawCompletion(text=text, usage=usage, model=self.model)

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()
