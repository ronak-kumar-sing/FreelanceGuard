"""Google Gemini provider adapter using the Interactions API."""

from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import SecretStr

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

    def chat_with_tools(
        self,
        system: str,
        history: Sequence[ToolTurn],
        tools: Sequence[Tool],
        max_output_tokens: int,
    ) -> ToolStep:
        """Post a tool-calling interaction request to Gemini and return the tool step."""
        input_steps: list[dict[str, Any]] = []
        for turn in history:
            if isinstance(turn, UserTurn):
                input_steps.append(
                    {
                        "type": "user_input",
                        "content": [{"type": "text", "text": turn.text}],
                    }
                )
            elif isinstance(turn, AssistantToolCalls):
                for call in turn.calls:
                    if call.raw is not None:
                        input_steps.append(call.raw)
                    else:
                        input_steps.append(
                            {
                                "type": "function_call",
                                "id": call.id,
                                "name": call.name,
                                "arguments": call.arguments,
                            }
                        )
            elif isinstance(turn, ToolResultTurn):
                input_steps.append(
                    {
                        "type": "function_result",
                        "call_id": turn.call_id,
                        "name": turn.name,
                        "result": turn.result,
                    }
                )

        gemini_tools = [
            {
                "type": "function",
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.args_model.model_json_schema(),
            }
            for tool in tools
        ]

        payload = {
            "model": self.model,
            "input": input_steps,
            "system_instruction": system,
            "generation_config": {
                "max_output_tokens": max_output_tokens,
                "thinking_level": "minimal",
                "tool_choice": "auto",
            },
            "tools": gemini_tools,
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
        usage_data = data.get("usage", {})
        input_tokens = usage_data.get("total_input_tokens") or 0
        output_tokens = usage_data.get("total_output_tokens") or 0
        thought_tokens = usage_data.get("total_thought_tokens") or 0
        usage = LLMUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thought_tokens=thought_tokens,
        )

        if status == "requires_action":
            calls: list[ToolCall] = []
            for step in data.get("steps", []):
                if isinstance(step, dict) and step.get("type") == "function_call":
                    calls.append(
                        ToolCall(
                            id=step.get("id", ""),
                            name=step.get("name", ""),
                            arguments=step.get("arguments", {}),
                            raw=step,
                        )
                    )
            return ToolStep(text=None, calls=tuple(calls), usage=usage)

        if status == "completed":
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
            return ToolStep(text=text, calls=(), usage=usage)

        raise LLMUnavailable(f"Gemini interaction status is '{status}'")

    def close(self) -> None:
        """Close underlying httpx client."""
        self._client.close()
