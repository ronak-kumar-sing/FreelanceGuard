# LLM API facts (checked 2026-11-23)

Facts used by `app/ai/providers/`. Check again before changing the adapters: these APIs change.

## Gemini — Interactions API (Google's default API; `generateContent` is "legacy")

Sources: https://aistudio.google.com/llms.txt ,
https://aistudio.google.com/api-reference/interactions-api/create-interaction.md ,
https://aistudio.google.com/docs/structured-output , https://aistudio.google.com/docs/models ,
https://aistudio.google.com/docs/pricing

- **Request:** `POST https://generativelanguage.googleapis.com/v1beta/interactions`
  - Headers: `x-goog-api-key: <key>`, `Content-Type: application/json`,
    `Api-Revision: 2026-05-20`.
  - Body: `model` (string), `input` (a plain string works), `system_instruction` (string),
    `generation_config.max_output_tokens` (int), `generation_config.thinking_level`
    (`minimal | low | medium | high | xhigh`), `response_format`
    `{"type": "text", "mime_type": "application/json", "schema": {...}}`, `stream` (bool),
    `store` (bool: "whether to store the request and response for later retrieval"; the
    default is not documented, so **we always send `false`**).
  - No `temperature` field.
  - Schema subset: `minItems`/`maxItems` enforced; `minLength`, `maxLength`, `minProperties`,
    `maxProperties`, `uniqueItems`, `contains` are ignored; too complex → `400 INVALID_ARGUMENT`.
- **Response:** `status` (`completed`, `incomplete` = hit the token limit, `failed`, ...),
  text at `steps[]` where `type == "model_output"` → `content[]` where `type == "text"` →
  `text`. Usage: `usage.total_input_tokens`, `usage.total_output_tokens`,
  `usage.total_thought_tokens` (thinking, separate from output), `usage.total_tokens`.
- **Error bodies** for 400/429 are not documented; read `error.message` if present, otherwise
  the status code.
- **Models (free tier available):** `gemini-3.8-flash`, `gemini-3.6-flash`,
  `gemini-3.5-flash-lite`. `gemini-2.5-flash` is deprecated.
- **Paid prices (USD per 1M tokens, Standard):**

  | Model | Input | Output (incl. thinking) | Note |
  | --- | --- | --- | --- |
  | gemini-3.8-flash | 0.75 | 3.75 | until 2026-12-31; then 1.50 / 7.50 |
  | gemini-3.6-flash | 0.75 | 3.75 | until 2026-12-31; then 1.50 / 7.50 |
  | gemini-3.5-flash-lite | 0.30 | 2.50 | |

- **Free tier: "Content used to improve our products"** (paid: not used). So: fake data only
  (golden rule 5, problem 13).

## Ollama — `POST http://localhost:11434/api/chat`

Sources: https://docs.ollama.com/api/chat.md , https://docs.ollama.com/api

- Body: `model`, `messages` (`[{"role": "system", ...}, {"role": "user", ...}]`),
  `stream` (default **true**, so send `false`), `format` (`"json"` or a JSON schema),
  `think` (`false` = no thinking output), `options.num_predict` (max tokens to generate),
  `options.temperature`.
- Response: `message.content`, `done`, `done_reason`, `prompt_eval_count`, `eval_count`,
  durations in **nanoseconds** (`total_duration`, ...).
- Local models on Jyoti's Mac: `qwen3:4b`, `qwen3:1.7b`.

## Function calling (checked 2026-11-23)

Sources: https://aistudio.google.com/docs/function-calling.md ,
https://aistudio.google.com/api-reference/interactions-api/create-interaction.md ,
https://docs.ollama.com/capabilities/tool-calling.md , https://docs.ollama.com/api/chat.md

### Gemini Interactions API
- Declare: top-level `tools: [{"type": "function", "name", "description", "parameters": <JSON schema>}]`.
  Resend `tools` on every request.
- Choice: `generation_config.tool_choice`: `"auto" | "any" | "none" | "validated"`, or
  `{"allowed_tools": {"mode": ..., "tools": [names]}}`.
- Model asks for a tool: response `status: "requires_action"`, with steps
  `{"type": "function_call", "id": "...", "name": "...", "arguments": {...}}`.
- Send the result back **statelessly** (we use `store: false`): `input` is a Step array with the
  whole history: `{"type": "user_input", "content": [{"type": "text", "text": ...}]}`, the
  model's `function_call` steps unchanged, then
  `{"type": "function_result", "call_id": "<the call id>", "name": "...", "result": "<string>"}`.
- **Not confirmed:** combining `response_format` with `tools` in one request. We do not rely on it.

### Ollama `/api/chat`
- Declare: `tools: [{"type": "function", "function": {"name", "description", "parameters"}}]`.
- Model asks: `message.tool_calls: [{"function": {"name": "...", "arguments": {...}}}]`
  (arguments is an object; **no call id**).
- Send back: the assistant message with its `tool_calls`, then
  `{"role": "tool", "tool_name": "...", "content": "<string>"}`.
- **Not confirmed:** `format` together with `tools`. We do not rely on it.
