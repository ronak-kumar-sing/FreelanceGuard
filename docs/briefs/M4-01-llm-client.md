# Brief M4-01 — LLMClient: one interface, Ollama and Gemini adapters (raw httpx)

- **Milestone:** M4. Design doc: "Tech stack" (LLM wrapper: "You learn the raw API before any
  framework"), problem 13, "Safety, security, evals and cost". Decision D7.
- **API facts:** `docs/references/llm-apis.md` (paste it into the worker prompt).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M4-02 (no shared files).
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| A. Move `httpx` to the main dependencies: `uv remove --dev httpx && uv add httpx` | Supervisor |
| B. Write the code and tests | Antigravity worker |
| C. Ruff, pytest (no network in tests), `alembic check` | Supervisor |
| D. One manual live call to local Ollama `qwen3:4b` with a tiny fake prompt | Supervisor |

---

## Prompt for the worker (send exactly this, with `docs/references/llm-apis.md` pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use `httpx` (installed) and Pydantic
v2 only. Do not add or use any LLM SDK.

**Context:** every AI feature in FreelanceGuard calls a language model through **one interface**, so
we can switch between a local model (Ollama, private, default) and Google Gemini (cloud, free
tier, fake data only) with one setting. The model must return JSON that matches a schema; our
code validates it with Pydantic. AI only advises: nothing here moves money or changes a deal.

[Supervisor: paste docs/references/llm-apis.md here.]

**Create or edit only these files:**

1. `backend/app/config.py` — add to `Settings` (change nothing else):
   `llm_provider: Literal["ollama", "gemini"] = "ollama"`, `ollama_base_url: str = "http://localhost:11434"`,
   `ollama_model: str = "qwen3:4b"`, `gemini_api_key: SecretStr | None = None`,
   `gemini_model: str = "gemini-3.5-flash-lite"`, `llm_timeout_seconds: int = 120`,
   `llm_max_input_chars: int = 60_000`.
2. `.env.example` — add `LLM_PROVIDER=ollama`, `OLLAMA_MODEL=qwen3:4b`,
   `GEMINI_MODEL=gemini-3.5-flash-lite`, and `GEMINI_API_KEY=` (empty, with a comment line
   above it: "# Free tier: Google may use this content. Fake data only. Never commit a real key.").
3. `backend/app/ai/__init__.py` — one-line docstring.
4. `backend/app/ai/llm_client.py`:
   - `@dataclass(frozen=True, slots=True) class LLMUsage`: `input_tokens: int`,
     `output_tokens: int`, `thought_tokens: int = 0`.
   - `@dataclass(frozen=True, slots=True) class RawCompletion`: `text: str`, `usage: LLMUsage`,
     `model: str`.
   - Errors: `class LLMError(Exception)`, `class LLMUnavailable(LLMError)` (network, timeout,
     HTTP error, missing key), `class LLMOutputInvalid(LLMError)` (still invalid after the
     retry), `class LLMInputTooLong(LLMError)`.
   - `class LLMClient(Protocol)`: attributes `provider: str`, `model: str`; method
     `complete_json(self, system: str, user: str, json_schema: dict[str, Any], max_output_tokens: int) -> RawCompletion`.
   - `@dataclass(frozen=True, slots=True) class LLMResult[T: BaseModel]` (PEP 695 generic):
     `value: T`, `raw_text: str`, `usage: LLMUsage` (summed over attempts), `provider: str`,
     `model: str`, `latency_ms: int`, `attempts: int`.
   - `def generate_structured[T: BaseModel](client: LLMClient, *, system: str, user: str, schema: type[T], max_output_tokens: int, max_input_chars: int = 60_000) -> LLMResult[T]`:
     1. if `len(system) + len(user) > max_input_chars` → `LLMInputTooLong`;
     2. `json_schema = schema.model_json_schema()`;
     3. call `complete_json`, then `schema.model_validate_json(text)`;
     4. on `ValidationError`, call once more with the same system and this user text appended:
        `"\n\nYour previous answer did not match the JSON schema. Errors:\n" + <errors, at most 2000 chars> + "\nReturn only JSON that matches the schema."`;
     5. if it is still invalid → `LLMOutputInvalid` with the validation errors in the message;
     6. latency with `time.perf_counter()`, in whole milliseconds.
   - `logger.info` one line per call: provider, model, attempts, tokens, latency. Never log the
     prompt text, the response text or any key.
5. `backend/app/ai/providers/__init__.py` — one-line docstring.
6. `backend/app/ai/providers/ollama.py` — `class OllamaClient` with
   `__init__(self, base_url: str, model: str, timeout_seconds: int, transport: httpx.BaseTransport | None = None)`;
   `provider = "ollama"`. `complete_json` posts to `/api/chat` with the body from the API facts
   (`stream: false`, `format: json_schema`, `think: false`, `options: {"temperature": 0, "num_predict": max_output_tokens}`),
   reads `message.content`, `prompt_eval_count`, `eval_count`. Any `httpx.HTTPError` or a
   non-2xx status → `LLMUnavailable` (with the status code, never the body).
7. `backend/app/ai/providers/gemini.py` — `class GeminiClient` with
   `__init__(self, api_key: SecretStr, model: str, timeout_seconds: int, transport: httpx.BaseTransport | None = None)`;
   `provider = "gemini"`. `complete_json` posts to `/v1beta/interactions` on
   `https://generativelanguage.googleapis.com` with the headers and body from the API facts:
   `model`, `input: user`, `system_instruction: system`,
   `generation_config: {"max_output_tokens": ..., "thinking_level": "minimal"}`,
   `response_format: {"type": "text", "mime_type": "application/json", "schema": json_schema}`,
   `stream: false`, `store: false`. Read the text from the first `model_output` step's first
   `text` content, and usage from `usage.total_input_tokens`, `total_output_tokens`,
   `total_thought_tokens`. `status` other than `completed` → `LLMUnavailable` with the status.
   The key is sent only in the `x-goog-api-key` header, from `api_key.get_secret_value()`.
8. `backend/app/ai/factory.py` — `def make_llm_client(settings: Settings) -> LLMClient`:
   `ollama` → `OllamaClient(...)`; `gemini` → `GeminiClient(...)`, and if
   `settings.gemini_api_key is None` → `LLMUnavailable("Set GEMINI_API_KEY in .env to use Gemini")`.
9. `backend/app/ai/testing.py` — `class FakeLLMClient` for tests: `__init__(self, responses: list[str], model: str = "fake-model")`,
   `provider = "fake"`, returns the next response each call (usage 10 in / 20 out), and records
   each call's `system`, `user`, `json_schema`, `max_output_tokens` in `self.calls`.
10. `backend/tests/unit/test_llm_client.py` (`-> None`, docstring each). A small schema
    `class Greeting(BaseModel): name: str; count: int`.
    - `test_valid_json_first_try` (attempts 1)
    - `test_invalid_then_valid_retries_once` (first `"{}"`, then valid: attempts 2, the second
      call's user text contains `"did not match the JSON schema"`, usage summed to 20 in / 40 out)
    - `test_invalid_twice_raises`
    - `test_input_too_long_raises_before_calling` (`FakeLLMClient` has no calls)
    - `test_schema_is_sent_to_the_model` (the recorded `json_schema` equals `Greeting.model_json_schema()`)
11. `backend/tests/unit/test_llm_providers.py` — use `httpx.MockTransport` (no network):
    - `test_ollama_request_body` (path `/api/chat`, `stream` false, `think` false, `format` is
      the schema, `options.num_predict` set; reads content and counts)
    - `test_ollama_http_error_is_unavailable` (500 → `LLMUnavailable`)
    - `test_gemini_request_body_and_headers` (path `/v1beta/interactions`, `x-goog-api-key`
      header equals the fake key `"test-key-not-real"`, `Api-Revision` header, `store` false,
      `response_format.schema` is the schema; reads text and the three usage counts)
    - `test_gemini_incomplete_status_is_unavailable`
    - `test_gemini_key_not_in_error_messages` (on a 429, the exception text does not contain the key)
    - `test_factory_gemini_without_key_raises`
    - `test_factory_default_is_ollama` (`Settings(_env_file=None)`)

**Rules:** only these files. No new dependencies. Do not read or create `.env`. No real keys
anywhere (tests use `"test-key-not-real"`). `logging`, never `print`. Ruff must pass. When done,
list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Step D (manual, supervisor): with Ollama running, call `generate_structured` once with
`OllamaClient` and the `Greeting` schema and a tiny fake prompt ("Return name Asha and count 3").
Report attempts, tokens and latency. Do not add this to the repo.
