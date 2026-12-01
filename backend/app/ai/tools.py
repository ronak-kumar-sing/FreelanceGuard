"""Tool calling support and execution loop for FreelanceGuard."""

import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from app.ai.llm_client import (
    LLMClient,
    LLMInputTooLong,
    LLMResult,
    LLMUsage,
    generate_structured,
)
from app.domain.hashing import canonical_json

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool call requested by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any]
    raw: dict[str, Any] | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class UserTurn:
    """A user message in the tool history."""

    text: str


@dataclass(frozen=True, slots=True)
class AssistantToolCalls:
    """An assistant response requesting one or more tool calls."""

    calls: tuple[ToolCall, ...]


@dataclass(frozen=True, slots=True)
class ToolResultTurn:
    """A tool execution result turn in the history."""

    call_id: str
    name: str
    result: str


type ToolTurn = UserTurn | AssistantToolCalls | ToolResultTurn


@dataclass(frozen=True, slots=True)
class ToolStep:
    """A single step result from chat_with_tools."""

    text: str | None = None
    calls: tuple[ToolCall, ...] = ()
    usage: LLMUsage = LLMUsage(0, 0, 0)


@dataclass(frozen=True, slots=True)
class Tool:
    """Definition and handler for a tool callable by the model."""

    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[Any], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class ToolLoopResult[T: BaseModel]:
    """Result of running generate_with_tools."""

    structured: LLMResult[T]
    tool_calls: tuple[tuple[str, dict[str, Any], dict[str, Any]], ...]
    usage: LLMUsage
    latency_ms: int


def fence_tool_results(
    tool_calls: Sequence[tuple[str, dict[str, Any], dict[str, Any]]],
) -> str:
    """Format and fence tool results, neutralising any closing tags."""
    if not tool_calls:
        return "<untrusted_tool_results>\n</untrusted_tool_results>"
    lines: list[str] = []
    for name, args, result in tool_calls:
        args_json = canonical_json(args).decode("utf-8")
        res_json = canonical_json(result).decode("utf-8")
        lines.append(f"{name} {args_json} {res_json}")
    content = "\n".join(lines)
    content = re.sub(
        r"</untrusted_tool_results>", "</_untrusted_tool_results>", content, flags=re.IGNORECASE
    )
    return f"<untrusted_tool_results>\n{content}\n</untrusted_tool_results>"


def generate_with_tools[T: BaseModel](
    client: LLMClient,
    *,
    system: str,
    user: str,
    tools: Sequence[Tool],
    schema: type[T],
    max_tool_calls: int = 4,
    max_output_tokens: int,
    max_input_chars: int = 60_000,
    required_tools: Sequence[str] = (),
    validation_context: dict[str, Any] | None = None,
) -> ToolLoopResult[T]:
    """Execute tool calling loop until completion and return structured result."""
    if len(system) + len(user) > max_input_chars:
        raise LLMInputTooLong(
            f"Prompt length ({len(system) + len(user)}) exceeds limit of {max_input_chars}"
        )

    start_time = time.perf_counter()
    tool_map = {tool.name: tool for tool in tools}

    history: list[ToolTurn] = [UserTurn(text=user)]
    recorded_tool_calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    total_input = 0
    total_output = 0
    total_thought = 0
    calls_run = 0

    while calls_run < max_tool_calls:
        step = client.chat_with_tools(
            system=system,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
        )
        total_input += step.usage.input_tokens
        total_output += step.usage.output_tokens
        total_thought += step.usage.thought_tokens

        if not step.calls:
            break

        executed_calls: list[ToolCall] = []
        result_turns: list[ToolResultTurn] = []

        for call in step.calls:
            if calls_run >= max_tool_calls:
                break
            logger.info("Executing tool %s", call.name)
            if call.name not in tool_map:
                res_dict = {"error": "unknown tool"}
            else:
                target_tool = tool_map[call.name]
                try:
                    validated_args = target_tool.args_model.model_validate(call.arguments)
                except ValidationError:
                    res_dict = {"error": "invalid arguments"}
                else:
                    res_dict = target_tool.handler(validated_args)

            recorded_tool_calls.append((call.name, call.arguments, res_dict))
            calls_run += 1
            executed_calls.append(call)
            res_str = canonical_json(res_dict).decode("utf-8")
            result_turns.append(ToolResultTurn(call_id=call.id, name=call.name, result=res_str))

        if executed_calls:
            history.append(AssistantToolCalls(calls=tuple(executed_calls)))
            history.extend(result_turns)

    called_tools = {name for name, _, _ in recorded_tool_calls}
    for req_name in required_tools:
        if req_name not in called_tools:
            logger.info("Executing required tool %s", req_name)
            empty_args: dict[str, Any] = {}
            if req_name not in tool_map:
                res_dict = {"error": "unknown tool"}
            else:
                target_tool = tool_map[req_name]
                try:
                    validated_args = target_tool.args_model.model_validate(empty_args)
                except ValidationError:
                    res_dict = {"error": "invalid arguments"}
                else:
                    res_dict = target_tool.handler(validated_args)
            recorded_tool_calls.append((req_name, empty_args, res_dict))
            called_tools.add(req_name)

    if recorded_tool_calls:
        fenced_results = fence_tool_results(recorded_tool_calls)
        final_user = f"{user}\n\n{fenced_results}"
    else:
        final_user = user

    structured = generate_structured(
        client,
        system=system,
        user=final_user,
        schema=schema,
        max_output_tokens=max_output_tokens,
        max_input_chars=max_input_chars,
        validation_context=validation_context,
    )

    total_input += structured.usage.input_tokens
    total_output += structured.usage.output_tokens
    total_thought += structured.usage.thought_tokens
    latency_ms = int((time.perf_counter() - start_time) * 1000)

    combined_usage = LLMUsage(
        input_tokens=total_input,
        output_tokens=total_output,
        thought_tokens=total_thought,
    )

    return ToolLoopResult(
        structured=structured,
        tool_calls=tuple(recorded_tool_calls),
        usage=combined_usage,
        latency_ms=latency_ms,
    )
