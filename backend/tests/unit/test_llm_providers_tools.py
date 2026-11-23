"""Unit tests for tool calling in Ollama and Gemini provider adapters."""

import json
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from app.ai.llm_client import LLMUnavailable
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.ollama import OllamaClient
from app.ai.tools import (
    AssistantToolCalls,
    Tool,
    ToolCall,
    ToolResultTurn,
    ToolTurn,
    UserTurn,
)


class PriceQuery(BaseModel):
    """Schema for tool call parameters."""

    item: str


def dummy_handler(args: PriceQuery) -> dict[str, Any]:
    return {"price": 1500000}


dummy_tool = Tool(
    name="get_price",
    description="Look up price",
    args_model=PriceQuery,
    handler=dummy_handler,
)


def test_ollama_tools_request_and_calls() -> None:
    """Ollama sends tools in Ollama shape without format, and parses calls with call_n ids."""
    captured_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_request
        captured_request = request
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_price",
                                "arguments": {"item": "widget"},
                            }
                        },
                        {
                            "function": {
                                "name": "get_inventory",
                                "arguments": {"item": "widget"},
                            }
                        },
                    ],
                },
                "prompt_eval_count": 25,
                "eval_count": 30,
            },
        )

    transport = httpx.MockTransport(handler)
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=30,
        transport=transport,
    )

    history = [UserTurn(text="What is the price of a widget?")]
    step = client.chat_with_tools(
        system="System prompt",
        history=history,
        tools=[dummy_tool],
        max_output_tokens=150,
    )

    assert captured_request is not None
    body = json.loads(captured_request.content)
    assert "format" not in body
    assert body["stream"] is False
    assert body["think"] is False
    assert body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "get_price",
                "description": "Look up price",
                "parameters": PriceQuery.model_json_schema(),
            },
        }
    ]

    assert len(step.calls) == 2
    assert step.calls[0] == ToolCall(id="call_1", name="get_price", arguments={"item": "widget"})
    assert step.calls[1] == ToolCall(
        id="call_2", name="get_inventory", arguments={"item": "widget"}
    )
    assert step.usage.input_tokens == 25
    assert step.usage.output_tokens == 30


def test_ollama_tool_result_message_shape() -> None:
    """Second request contains assistant tool_calls and tool result with tool_name."""
    captured_request: httpx.Request | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_request
        captured_request = request
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "The price is 1500000",
                },
                "prompt_eval_count": 40,
                "eval_count": 10,
            },
        )

    transport = httpx.MockTransport(handler)
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=30,
        transport=transport,
    )

    history = [
        UserTurn(text="Get price"),
        AssistantToolCalls(
            calls=(ToolCall(id="call_1", name="get_price", arguments={"item": "widget"}),)
        ),
        ToolResultTurn(call_id="call_1", name="get_price", result='{"price":1500000}'),
    ]

    client.chat_with_tools(
        system="System prompt",
        history=history,
        tools=[dummy_tool],
        max_output_tokens=150,
    )

    assert captured_request is not None
    body = json.loads(captured_request.content)
    messages = body["messages"]
    assert len(messages) == 4
    assert messages[0] == {"role": "system", "content": "System prompt"}
    assert messages[1] == {"role": "user", "content": "Get price"}
    assert messages[2] == {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "function": {
                    "name": "get_price",
                    "arguments": {"item": "widget"},
                }
            }
        ],
    }
    assert messages[3] == {
        "role": "tool",
        "tool_name": "get_price",
        "content": '{"price":1500000}',
    }


def test_gemini_tools_request_shape() -> None:
    """Gemini request has function tools, store=false, tool_choice=auto, no response_format."""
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
                        "content": [{"type": "text", "text": "No tools needed"}],
                    }
                ],
                "usage": {"total_input_tokens": 10, "total_output_tokens": 5},
            },
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )

    client.chat_with_tools(
        system="System prompt",
        history=[UserTurn(text="Hello")],
        tools=[dummy_tool],
        max_output_tokens=200,
    )

    assert captured_request is not None
    body = json.loads(captured_request.content)
    assert "response_format" not in body
    assert body["store"] is False
    assert body["stream"] is False
    assert body["generation_config"]["tool_choice"] == "auto"
    assert body["tools"] == [
        {
            "type": "function",
            "name": "get_price",
            "description": "Look up price",
            "parameters": PriceQuery.model_json_schema(),
        }
    ]


def test_gemini_requires_action_to_calls() -> None:
    """Gemini status requires_action with function_call steps maps to ToolCall tuple."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "requires_action",
                "steps": [
                    {
                        "type": "function_call",
                        "id": "act_call_999",
                        "name": "get_price",
                        "arguments": {"item": "widget"},
                    }
                ],
                "usage": {
                    "total_input_tokens": 12,
                    "total_output_tokens": 8,
                    "total_thought_tokens": 2,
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

    step = client.chat_with_tools(
        system="System prompt",
        history=[UserTurn(text="Check widget price")],
        tools=[dummy_tool],
        max_output_tokens=200,
    )

    assert len(step.calls) == 1
    assert step.calls[0] == ToolCall(
        id="act_call_999",
        name="get_price",
        arguments={"item": "widget"},
    )
    assert step.text is None
    assert step.usage.input_tokens == 12
    assert step.usage.output_tokens == 8
    assert step.usage.thought_tokens == 2


def test_gemini_function_result_step_shape() -> None:
    """Gemini history maps to user_input, function_call, and function_result steps."""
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
                        "content": [{"type": "text", "text": "Widget price is 1500000"}],
                    }
                ],
                "usage": {"total_input_tokens": 30, "total_output_tokens": 10},
            },
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )

    history = [
        UserTurn(text="Check widget price"),
        AssistantToolCalls(
            calls=(ToolCall(id="act_call_999", name="get_price", arguments={"item": "widget"}),)
        ),
        ToolResultTurn(call_id="act_call_999", name="get_price", result='{"price":1500000}'),
    ]

    client.chat_with_tools(
        system="System prompt",
        history=history,
        tools=[dummy_tool],
        max_output_tokens=200,
    )

    assert captured_request is not None
    body = json.loads(captured_request.content)
    input_steps = body["input"]
    assert len(input_steps) == 3
    assert input_steps[0] == {
        "type": "user_input",
        "content": [{"type": "text", "text": "Check widget price"}],
    }
    assert input_steps[1] == {
        "type": "function_call",
        "id": "act_call_999",
        "name": "get_price",
        "arguments": {"item": "widget"},
    }
    assert input_steps[2] == {
        "type": "function_result",
        "call_id": "act_call_999",
        "name": "get_price",
        "result": '{"price":1500000}',
    }


def test_gemini_failed_status_is_unavailable() -> None:
    """Gemini response with failed status raises LLMUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "failed",
                "steps": [],
                "usage": {"total_input_tokens": 5, "total_output_tokens": 0},
            },
        )

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )

    with pytest.raises(LLMUnavailable, match="Gemini interaction status is 'failed'"):
        client.chat_with_tools(
            system="System prompt",
            history=[UserTurn(text="Check widget price")],
            tools=[dummy_tool],
            max_output_tokens=200,
        )


def test_gemini_echoes_original_function_call_step() -> None:
    """Gemini adapter stores original function_call step in raw and echoes it unchanged."""
    captured_requests: list[httpx.Request] = []
    responses = [
        httpx.Response(
            200,
            json={
                "status": "requires_action",
                "steps": [
                    {
                        "type": "function_call",
                        "id": "act_call_999",
                        "name": "get_price",
                        "arguments": {"item": "widget"},
                        "signature": "abc",
                    }
                ],
                "usage": {"total_input_tokens": 12, "total_output_tokens": 8},
            },
        ),
        httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "Price is 1500000"}],
                    }
                ],
                "usage": {"total_input_tokens": 30, "total_output_tokens": 10},
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return responses.pop(0)

    transport = httpx.MockTransport(handler)
    client = GeminiClient(
        api_key=SecretStr("test-key-not-real"),
        model="gemini-3.5-flash-lite",
        timeout_seconds=30,
        transport=transport,
    )

    history: list[ToolTurn] = [UserTurn(text="Check widget price")]
    step = client.chat_with_tools(
        system="System prompt",
        history=history,
        tools=[dummy_tool],
        max_output_tokens=200,
    )

    assert len(step.calls) == 1
    call = step.calls[0]
    assert call.raw is not None
    assert call.raw.get("signature") == "abc"

    next_history: list[ToolTurn] = [
        UserTurn(text="Check widget price"),
        AssistantToolCalls(calls=(call,)),
        ToolResultTurn(call_id=call.id, name=call.name, result='{"price":1500000}'),
    ]
    client.chat_with_tools(
        system="System prompt",
        history=next_history,
        tools=[dummy_tool],
        max_output_tokens=200,
    )

    assert len(captured_requests) == 2
    body2 = json.loads(captured_requests[1].content)
    input_steps = body2["input"]
    assert len(input_steps) == 3
    echoed_step = input_steps[1]
    assert echoed_step["type"] == "function_call"
    assert echoed_step["id"] == "act_call_999"
    assert echoed_step["name"] == "get_price"
    assert echoed_step["arguments"] == {"item": "widget"}
    assert echoed_step["signature"] == "abc"
