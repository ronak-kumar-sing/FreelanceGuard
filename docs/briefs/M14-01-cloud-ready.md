# Brief M14-01 — Make the app cloud-ready: demo env, Neon URL, Gemini embeddings, cloud seed, banner

- **Milestone:** M14 Deploy (Render + Neon, fake data only). Decision D22. Golden rules 4
  (₹0), 5 (Gemini = fake data only), 6 (secrets in env vars).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** ready to run

## Why

Online there is no Ollama. Text AI already has a Gemini adapter; **embeddings do not** (rescue
matching and the Rulebook need them). The cloud database comes from Neon, whose URL uses
`postgresql://…?sslmode=require`, while SQLAlchemy needs `postgresql+psycopg://`. The public
demo needs its own `APP_ENV=demo`, a one-command seed, and a fake-data banner on every page.

## Design (Opus)

### 1. Settings (`backend/app/config.py`, `.env.example`)

- `app_env: Literal["dev", "test", "demo", "prod"]` (add `"demo"`).
- `embedding_provider: Literal["ollama", "gemini"] = "ollama"`.
- `gemini_embedding_model: str = "gemini-embedding-001"`.
- A `field_validator("database_url")`: if the URL starts with `postgres://` or `postgresql://`,
  replace that scheme with `postgresql+psycopg://`. Keep the query string (`sslmode=require`,
  `channel_binding=require`) unchanged. Other URLs stay as they are.
  `backend/app/ai/agent/checkpointer.py` already turns `postgresql+psycopg://` back into
  `postgresql://` for LangGraph; check that this still works with a query string.
- `.env.example`: `EMBEDDING_PROVIDER=ollama` and `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`,
  each with a one-line comment, and add `demo` to the `APP_ENV` comment.

### 2. Gemini embeddings (`backend/app/ai/embeddings.py`, `backend/app/ai/factory.py`)

`GeminiEmbeddingClient(api_key: SecretStr, model: str, timeout_seconds: float, *, transport=None)`,
implementing the existing `EmbeddingClient` protocol (`embed(texts) -> list[list[float]]`, a
`model` attribute, `close()`). Use `httpx` like the existing clients.

- **Endpoint:** `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents`.
  Header `x-goog-api-key: <key>` (never in the URL, never logged).
- **Body:** send at most **100 texts per request**, in order. Each request is:
  `{"model": "models/{model}", "content": {"parts": [{"text": t}]}, "taskType": "SEMANTIC_SIMILARITY", "outputDimensionality": 1024}`.
  The official docs disagree on whether `taskType` and `outputDimensionality` sit at the top
  level or inside `embedContentConfig`. Use the **top-level form** first; the live test decides.
- **Response:** `embeddings[i].values`. Raise `EmbeddingDimensionError` (the existing class) if
  the count differs from the request, or any vector length is not `EMBEDDING_DIM` (1024).
- **Normalise** every vector to unit length in code (L2). For non-default sizes,
  `gemini-embedding-001` does not normalise by itself.
- **Retries:** on 429 or 5xx, retry up to 3 times with waits of 2, 4 and 8 seconds (use
  `Retry-After` if present). Make the sleep function injectable, so tests do not wait. Other
  errors raise the same error type that `OllamaEmbeddingClient` raises when the server fails.
- **Logging:** counts and status codes only. Never texts, never the key.
- **`make_embedding_client`:** a `gemini` branch. With no `gemini_api_key`, raise `LLMUnavailable("Set GEMINI_API_KEY in .env to use Gemini embeddings")`.

### 3. Cloud seed (`backend/app/services/cloud_seed.py`, new CLI)

`python -m app.services.cloud_seed` runs these steps, and is **idempotent** (safe to run twice):
1. If `settings.app_env == "prod"`, raise `RuntimeError("The cloud seed never runs in production")`.
2. `seed_users`.
3. `seed_rescue_profiles` with `make_embedding_client(settings)`.
4. Rulebook: for every key in `SOURCES` (`backend/app/ai/rag/ingest.py`), skip it if a document
   with that slug already exists; otherwise ingest it with the same functions `ingest.main` uses.
5. The demo deal: if no deal titled "Sakura Ramen order app" exists, run
   `seed_abandoned_demo_deal(..., now=datetime.now(UTC))`.
6. Commit, then log one line of counts: users, profiles, rulebook documents, demo deal created
   yes/no. Use `logging.basicConfig(level=logging.INFO)` in `__main__` only.

Structure it as `run_cloud_seed(session, settings, embedder, *, now) -> SeedReport` (a small
frozen dataclass), plus a thin `main()`, so tests can pass a fake embedder.

### 4. App: demo banner and single-page web export (`apps/mobile/`)

- `app.json`: set `expo.web.output` to `"single"`. A static host can then serve every route from
  `index.html`.
- `src/components/demo-banner.tsx` (new): a slim amber bar with the text **"Demo with fake data.
  Do not enter real names, contacts or files."** Render it once in `src/app/_layout.tsx`, so it
  shows on every screen, above the content and below the header. It is always visible: this app
  is a demo everywhere until M10.

### 5. Tests

- `backend/tests/unit/test_gemini_embeddings.py` (use `httpx.MockTransport` and a fake sleep):
  - 250 texts → 3 requests (100, 100, 50), in order;
  - each request has the header and the top-level `taskType` and `outputDimensionality`;
  - the key is not in the URL;
  - vectors come back L2-normalised;
  - a wrong count or a wrong length → `EmbeddingDimensionError`;
  - 429 then 200 → success after one retry;
  - 3 × 500 → the client error;
  - an empty input → no request.
- `backend/tests/unit/test_settings_cloud.py`:
  - `postgres://` and `postgresql://` URLs become `postgresql+psycopg://`, and the query string is kept;
  - a `postgresql+psycopg://` URL is unchanged;
  - `APP_ENV=demo` is accepted;
  - `make_embedding_client` with gemini and no key raises.
- `backend/tests/integration/test_cloud_seed.py` (`FakeEmbeddingClient`):
  - the first run creates users, profiles, rulebook documents and one demo deal;
  - the second run creates nothing new;
  - prod raises `RuntimeError`.
- `backend/tests/integration/test_gemini_embeddings_live.py`: `@pytest.mark.live`, and skipped
  when `get_settings().gemini_api_key` is None. It embeds 3 short fake sentences and checks:
  - 3 vectors of length 1024;
  - each has a norm of about 1;
  - two similar sentences are closer than a different one.

  It never prints the key.
- Every existing test must still pass, unchanged.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard: a Python 3.12 FastAPI backend in `backend/` and an Expo app in
`apps/mobile/`. You can read and edit files only. **Use only your file tools. Never try to run a
shell command: it will be denied and your run will stop.** The working directory is the repo root.
**No new dependencies.** All data is fake. Never log or print an API key, a database URL with a
password, or user text.

**Read first:** `backend/app/config.py`, `backend/app/ai/embeddings.py`, `backend/app/ai/factory.py`,
`backend/app/ai/providers/gemini.py` (the httpx and error style), `backend/app/ai/llm_client.py`
(`LLMUnavailable`), `backend/app/ai/agent/checkpointer.py`, `backend/app/services/rescue_seed.py`,
`backend/app/services/demo_seed.py`, `backend/app/ai/rag/ingest.py`, `backend/app/db/seed.py`,
`backend/app/ai/testing.py` (`FakeEmbeddingClient`), `backend/tests/conftest.py`,
`backend/tests/integration/test_demo_seed.py`, `.env.example`, `apps/mobile/app.json`,
`apps/mobile/src/app/_layout.tsx`, `apps/mobile/src/components/ui.tsx`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:** `backend/app/config.py`, `.env.example`,
`backend/app/ai/embeddings.py`, `backend/app/ai/factory.py`, `backend/app/services/cloud_seed.py`,
the 4 test files named above, `apps/mobile/app.json` (`web.output` only),
`apps/mobile/src/components/demo-banner.tsx`, `apps/mobile/src/app/_layout.tsx` (the banner only).

**Rules:** only these files. No `.env`. Ruff must pass (lines at most 100 characters). No `print`
in app code. TypeScript strict, no `any`. When done, list every file and one line each.

---

## Acceptance checks (supervisor)

1. `backend/`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`,
   `uv run alembic check`. Compare the test names before and after (none removed).
2. `apps/mobile/`: `npx tsc --noEmit -p .`; `CI=1 npx expo export --platform web --output-dir <scratchpad>/web-m14`
   → `index.html` exists at the root of the output.
3. **Live Gemini embeddings** (the key is read from `.env` by the app's settings, inside the
   process; never print or echo it):
   `uv run pytest -m live tests/integration/test_gemini_embeddings_live.py -q`. If the top-level
   body form is rejected, have the worker switch to `embedContentConfig` and run it again.
4. **Cloud rehearsal on a fresh local database** (fake data, Gemini free tier):
   - `createdb freelanceguard_cloudtest`;
   - then, with `DATABASE_URL=postgresql:///freelanceguard_cloudtest APP_ENV=demo LLM_PROVIDER=gemini EMBEDDING_PROVIDER=gemini` in front of each command:
     - `uv run alembic upgrade head`;
     - `uv run python -m app.services.cloud_seed` (twice: the second run must create nothing);
   - start a second API on port 8010 with the same variables (`uv run uvicorn app.main:app --port 8010`), and with curl as Asha:
     - `POST /ai/chat-to-deal` on a short fake chat;
     - `POST /deals/{demo_deal}/rescue`;
     - `POST .../match`.
   - Report the status codes, the time each took, the suggested skills and the top 3 candidates.
   - Stop the port 8010 API afterwards. Leave the `freelanceguard_cloudtest` database (Claude decides).
5. Do not touch ports 8000 and 8081. Do not commit.
