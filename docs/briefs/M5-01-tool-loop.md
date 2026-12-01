# Brief M5-01 — Tool calling: provider-neutral tool loop

- **Milestone:** M5. Design doc: AI feature 3 ("Classification with function calling: tools
  read the locked deal and the revision count"). Decision D8.
- **API facts:** `docs/references/llm-apis.md`, section "Function calling" (paste it in).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M5-02 (no shared files).
- **Status:** done 2026-11-23

## Design (Opus)

- **Provider-neutral history** (frozen dataclasses in `app/ai/tools.py`):
  `UserTurn(text)`, `AssistantToolCalls(calls: tuple[ToolCall, ...])`,
  `ToolResultTurn(call_id, name, result: str)`; `ToolCall(id, name, arguments: dict[str, Any])`.
  Ollama gives no call id, so the adapter makes one: `f"call_{n}"` (n counts from 1 per request).
- **One new method on every client:** `chat_with_tools(system, history, tools, max_output_tokens) -> ToolStep`,
  where `ToolStep` has `text: str | None`, `calls: tuple[ToolCall, ...]`, `usage: LLMUsage`.
  No `response_format` / `format` in this request.
- **`Tool`:** `name`, `description`, `args_model: type[BaseModel]` (the JSON schema for
  `parameters` comes from `args_model.model_json_schema()`), and
  `handler: Callable[[BaseModel], dict[str, Any]]`.
- **`generate_with_tools(client, *, system, user, tools, schema, max_tool_calls=4, max_output_tokens, max_input_chars)`**:
  1. loop: `chat_with_tools`; for each call, run it (unknown name → `{"error": "unknown tool"}`;
     arguments that fail `args_model.model_validate` → `{"error": "invalid arguments"}`;
     a handler exception is **not** caught: it is a bug in our code); append the calls and
     results to the history; stop when the model sends no calls, or when `max_tool_calls`
     calls have run (extra calls in the same step are ignored and not run);
  2. final: `generate_structured(client, system=system, user=user + "\n\n" + fenced_results, schema=schema, ...)`
     where `fenced_results` is `"<untrusted_tool_results>\n" + one line per call: name, then
     canonical JSON of the arguments and of the result + "\n</untrusted_tool_results>"`, with
     the closing tag neutralised in the content;
  3. return `ToolLoopResult[T]`: `structured: LLMResult[T]` (from step 2), `tool_calls`
     (tuple of `(name, arguments, result)`), `usage` (loop + final, summed), `latency_ms` (total).
- Errors: same classes as `generate_structured` (`LLMUnavailable` etc.). `LLMInputTooLong`
  is checked on the first request.

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests | Antigravity worker |
| Ruff, pytest (no network), `alembic check` | Supervisor |
| One manual live run with Ollama `qwen3:4b` and a tiny fake tool | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section and the "Function calling" API facts pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use `httpx` and Pydantic v2 only.

**Read first and reuse (do not copy):** `app/ai/llm_client.py`, `app/ai/providers/ollama.py`,
`app/ai/providers/gemini.py`, `app/ai/testing.py`, `app/domain/hashing.py` (`canonical_json`),
`tests/unit/test_llm_providers.py`.

[Supervisor: paste the Design section and the "Function calling" section of docs/references/llm-apis.md here.]

**Edit or create only these files:**

1. `backend/app/ai/tools.py` (new): the dataclasses, `Tool`, `ToolStep`, `ToolLoopResult`,
   `fence_tool_results(...)`, and `generate_with_tools(...)` from the design. `logger.info`
   one line per tool call with the tool **name** only (never arguments or results).
2. `backend/app/ai/llm_client.py` — add `chat_with_tools(...)` to the `LLMClient` Protocol.
   Change nothing else.
3. `backend/app/ai/providers/ollama.py` — implement `chat_with_tools` with the Ollama
   tool-calling format from the API facts (`stream: false`, `think: false`, no `format`).
   History → messages: system, user, `{"role": "assistant", "content": "", "tool_calls": [...]}`,
   `{"role": "tool", "tool_name": ..., "content": ...}`.
4. `backend/app/ai/providers/gemini.py` — implement `chat_with_tools` with the Interactions
   API format (stateless: full Step array in `input`, `store: false`, `tools` resent every
   time, `generation_config.tool_choice: "auto"`, no `response_format`). `requires_action`
   with `function_call` steps → calls; `completed` with a `model_output` text → text; any other
   status → `LLMUnavailable`.
5. `backend/app/ai/testing.py` — `FakeLLMClient` gets an optional `tool_steps: list[ToolStep]`
   queue for `chat_with_tools` and records those calls too. Existing behaviour unchanged.
6. `backend/tests/unit/test_tool_loop.py` (fake client): a fake tool `get_price(item: str)`
   returning `{"price": 1500000}`:
   - `test_no_tool_calls_goes_straight_to_final`
   - `test_one_tool_call_then_final` (final user text contains `<untrusted_tool_results>` and
     `get_price`; tool_calls has one entry)
   - `test_unknown_tool_returns_error_result`
   - `test_invalid_arguments_return_error_result`
   - `test_max_tool_calls_is_enforced` (model asks 6 times → only 4 run)
   - `test_closing_tag_in_result_is_neutralised`
   - `test_usage_is_summed`
7. `backend/tests/unit/test_llm_providers_tools.py` (`httpx.MockTransport`):
   - `test_ollama_tools_request_and_calls` (body has `tools` in Ollama shape and no `format`;
     a response with `message.tool_calls` → calls with ids `call_1`, ...)
   - `test_ollama_tool_result_message_shape` (second request contains the assistant message
     with `tool_calls` and a `role: tool` message with `tool_name`)
   - `test_gemini_tools_request_shape` (`tools` with `type: function`, `store` false,
     `tool_choice` auto, no `response_format`)
   - `test_gemini_requires_action_to_calls` and `test_gemini_function_result_step_shape`
     (second request `input` has `user_input`, the unchanged `function_call` step, then a
     `function_result` with the matching `call_id`)
   - `test_gemini_failed_status_is_unavailable`

**Rules:** only these files. No new dependencies, no schema change, no `.env`, no real keys
(use `"test-key-not-real"`). Never log prompts, arguments or results. Ruff must pass. When done,
list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

Manual live run (scratchpad, not in repo): `generate_with_tools` with `OllamaClient` `qwen3:4b`,
the fake `get_price` tool and a tiny schema `{"item": str, "price": int}`, user text "What is
the price of the logo? Use the tool." Report whether the tool was called, attempts, tokens, latency.
