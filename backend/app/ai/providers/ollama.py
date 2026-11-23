"""Ollama provider adapter for local LLM inference."""

from collections.abc import Sequence
from typing import Any

import httpx

from app.ai.llm_client import LLMUnavailable, LLMUsage, RawCompletion
from app.ai.tools import (
    AssistantToolCalls,
    Tool,
    ToolCall,
    ToolResultTurn,
    ToolStep,
    ToolTurn,
    UserTurn,
)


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

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        """Post a tool-calling chat request to Ollama and return the tool step."""
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for turn in history:
            if isinstance(turn, UserTurn):
                messages.append({"role": "user", "content": turn.text})
            elif isinstance(turn, AssistantToolCalls):
                tool_calls_payload = [
                    {
                        "function": {
                            "name": call.name,
                            "arguments": call.arguments,
                        }
                    }
                    for call in turn.calls
                ]
                messages.append(
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": tool_calls_payload,
                    }
                )
            elif isinstance(turn, ToolResultTurn):
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": turn.name,
                        "content": turn.result,
                    }
                )

        tools_payload = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.args_model.model_json_schema(),
                },
            }
            for tool in tools
        ]

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": 0,
                "num_predict": max_output_tokens,
            },
            "tools": tools_payload,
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

        raw_calls = message.get("tool_calls") or []
        calls: list[ToolCall] = []
        for n, raw_call in enumerate(raw_calls, start=1):
            fn = raw_call.get("function", {})
            calls.append(
                ToolCall(
                    id=f"call_{n}",
                    name=fn.get("name", ""),
                    arguments=fn.get("arguments", {}),
                )
            )

        content = message.get("content") or None
        input_tokens = data.get("prompt_eval_count") or 0
        output_tokens = data.get("eval_count") or 0

        usage = LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thought_tokens=0,
        )
        return ToolStep(text=content, calls=tuple(calls), usage=usage)

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()
