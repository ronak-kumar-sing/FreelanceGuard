"""Unit tests for Ollama and Gemini provider adapters and the LLM factory."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.ai.factory import make_llm_client
from app.ai.llm_client import LLMUnavailable
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.ollama import OllamaClient
from app.config import Settings


def test_ollama_request_body() -> None:
    """Ollama client sends the expected JSON request body and parses response."""
    captured_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_request
        captured_request = request
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": '{"name": "Ollama"}'},
                "prompt_eval_count": 15,
                "eval_count": 25,
                "done": True,
            },
        )

    transport = httpx.MockTransport(handler)
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=30,
        transport=transport,
    )
    schema = {"type": "object", "properties": {"name": {"type": "string"}}}
    completion = client.complete_json(
        system="System prompt",
        user="User prompt",
        json_schema=schema,
        max_output_tokens=150,
    )

    assert captured_request is not None
    assert captured_request.url.path == "/api/chat"
    body = json.loads(captured_request.content)
    assert body["model"] == "qwen3:4b"
    assert body["stream"] is False
    assert body["think"] is False
    assert body["format"] == schema
    assert body["options"]["num_predict"] == 150
    assert body["options"]["temperature"] == 0
    assert body["messages"] == [
        {"role": "system", "content": "System prompt"},
        {"role": "user", "content": "User prompt"},
    ]
    assert completion.text == '{"name": "Ollama"}'
    assert completion.usage.input_tokens == 15
    assert completion.usage.output_tokens == 25
    assert completion.usage.thought_tokens == 0
    assert completion.model == "qwen3:4b"


def test_ollama_http_error_is_unavailable() -> None:
    """Ollama HTTP 500 error raises LLMUnavailable containing the status code."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal error"})

    transport = httpx.MockTransport(handler)
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=30,
        transport=transport,
    )
    with pytest.raises(LLMUnavailable) as exc_info:
        client.complete_json(
            system="System",
            user="User",
            json_schema={},
            max_output_tokens=100,
        )
    assert "500" in str(exc_info.value)
    assert "internal error" not in str(exc_info.value)


def test_gemini_request_body_and_headers() -> None:
    """Gemini client sends the expected headers, request body, and parses response."""
    captured_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_request
        captured_request = request
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": '{"result": "ok"}'}],
                    }
                ],
                "usage": {
                    "total_input_tokens": 12,
                    "total_output_tokens": 34,
                    "total_thought_tokens": 5,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )
    schema = {"type": "object", "properties": {"result": {"type": "string"}}}
    completion = client.complete_json(
        system="System instructions",
        user="User input",
        json_schema=schema,
        max_output_tokens=200,
    )

    assert captured_request is not None
    assert captured_request.url.path == "/v1beta/interactions"
    assert captured_request.headers.get("x-goog-api-key") == "test-key-not-real"
    assert captured_request.headers.get("Api-Revision") == "2026-05-20"
    body = json.loads(captured_request.content)
    assert body["model"] == "gemini-3.5-flash-lite"
    assert body["input"] == "User input"
    assert body["system_instruction"] == "System instructions"
    assert body["generation_config"] == {"max_output_tokens": 200, "thinking_level": "minimal"}
    assert body["response_format"] == {
        "type": "text",
        "mime_type": "application/json",
        "schema": schema,
    }
    assert body["stream"] is False
    assert body["store"] is False
    assert completion.text == '{"result": "ok"}'
    assert completion.usage.input_tokens == 12
    assert completion.usage.output_tokens == 34
    assert completion.usage.thought_tokens == 5
    assert completion.model == "gemini-3.5-flash-lite"


def test_gemini_incomplete_status_is_unavailable() -> None:
    """Gemini response with incomplete status raises LLMUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "incomplete",
                "steps": [],
                "usage": {
                    "total_input_tokens": 10,
                    "total_output_tokens": 100,
                    "total_thought_tokens": 0,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )
    with pytest.raises(LLMUnavailable) as exc_info:
        client.complete_json(
            system="System",
            user="User",
            json_schema={},
            max_output_tokens=100,
        )
    assert "incomplete" in str(exc_info.value)


def test_gemini_key_not_in_error_messages() -> None:
    """Gemini error messages never leak the API key even if present in the error payload."""
    secret_val = "test-key-not-real"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"message": f"Resource exhausted, key {secret_val} rate limited"}},
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr(secret_val),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )
    with pytest.raises(LLMUnavailable) as exc_info:
        client.complete_json(
            system="System",
            user="User",
            json_schema={},
            max_output_tokens=100,
        )
    assert secret_val not in str(exc_info.value)
    assert "429" in str(exc_info.value)


def test_factory_gemini_without_key_raises() -> None:
    """make_llm_client raises LLMUnavailable when Gemini is configured without an API key."""
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key=None,
    )
    with pytest.raises(LLMUnavailable, match="Set GEMINI_API_KEY in .env to use Gemini"):
        make_llm_client(settings)


def test_factory_default_is_ollama() -> None:
    """make_llm_client defaults to OllamaClient with qwen3:4b when using default settings."""
    settings = Settings(_env_file=None)
    client = make_llm_client(settings)
    assert isinstance(client, OllamaClient)
    assert client.provider == "ollama"
    assert client.model == "qwen3:4b"
