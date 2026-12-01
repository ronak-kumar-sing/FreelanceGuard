# Brief M10-03 — Rate limits on login and AI, and a daily AI budget per user

- **Milestone:** M10 Auth and security: "rate limits, daily AI budget per user". Golden rule 4 (the
  free Gemini quota online must not be burned by one user). Decisions D22, D25, D27 (below).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M10-02. **Status:** ready to run

## D27 (Claude records it)

- **Login-type endpoints** (login, signup, demo login, verify email, resend) are rate limited per
  client IP: 10 per minute.
- **AI endpoints** are rate limited per user (6 per minute), and each user has a **daily AI budget**
  (50 AI requests per UTC day). Both answer 429 with a clear message and a `Retry-After` header.
- **The rate limiter is in memory.** That is fine for one server process (Render free runs one
  instance); it resets on restart. The **daily budget is stored in Postgres**, so it survives
  restarts.

## Design (Opus)

### 1. Settings (`backend/app/config.py`, `.env.example`)

- `rate_limit_auth_per_minute: int = 10`.
- `rate_limit_ai_per_minute: int = 6`.
- `ai_daily_limit_per_user: int = 50`.
- `trust_proxy_headers: bool = False`. When true, the client IP is the first address in
  `X-Forwarded-For`; otherwise `request.client.host`. Set it to true on Render: add
  `TRUST_PROXY_HEADERS: "true"` to the API's `envVars` in `render.yaml`.
- One `.env.example` line for each, with a comment.

### 2. In-memory limiter (`backend/app/services/rate_limit.py`, new, pure)

- `class SlidingWindowLimiter(limit: int, window_seconds: float)`:
  - `hit(key: str, now: float) -> float | None` returns `None` when allowed, or the seconds until
    the next allowed request;
  - it keeps a `deque` of timestamps per key, uses a `threading.Lock`, and drops old timestamps.
    Remove a key when its deque is empty, so memory does not grow forever.
- Two app-level instances are created in `create_app` and stored on `app.state`, so tests get
  fresh ones.
- The clock is injectable: `app.state.monotonic`, defaulting to `time.monotonic`.

### 3. Daily budget table (`backend/app/db/models.py`) and service (`backend/app/services/ai_budget.py`)

- `AiBudgetUsageRow` (`ai_budget_usage`) has these columns:
  - `user_id` (FK), `day` (date) and `count` (int), with the primary key (`user_id`, `day`).
  - The supervisor generates the migration.
- `use_ai_budget(session, user_id, today, limit) -> int`:
  - one SQL `INSERT ... ON CONFLICT (user_id, day) DO UPDATE SET count = ai_budget_usage.count + 1 WHERE ai_budget_usage.count < :limit RETURNING count`;
  - no row returned means the limit is reached, so raise `AiBudgetExceeded`;
  - it is atomic, so two requests at once cannot both pass the limit.

### 4. Dependencies (`backend/app/api/deps.py`)

- `AuthRateLimited`: 429 `"Too many attempts. Wait a minute and try again."` with `Retry-After`.
  Use it on `/auth/login`, `/auth/signup`, `/auth/demo-login`, `/auth/verify-email` and
  `/auth/resend-verification`.
- `AiAllowed`: needs the current user, then:
  1. the per-user minute limit → 429 `"Too many AI requests. Wait a minute."`;
  2. the daily budget → 429 `"Daily AI limit reached ({limit} requests). Try again tomorrow."`.

  `Retry-After` is the number of seconds until the next UTC midnight.
- **Add `AiAllowed` to every endpoint that calls an AI model.** Find them all: search
  `backend/app/api/` for the `LLM`, `PrivateLLM`, `Embedder` and agent-app dependencies. They
  include at least chat-to-deal, clarity-check, submission-check, evidence-pack, breach-notice,
  rulebook-check, handover-pack, change requests (the classifier), assistant runs, rescue start,
  rescue match and rescue invites (the redactor). List every endpoint you changed.

### 5. Tests

- `backend/tests/unit/test_rate_limit.py`:
  - allows `limit` hits, then blocks;
  - allows again after the window;
  - keys are independent;
  - empty keys are removed.
- `backend/tests/integration/test_rate_limits_api.py` (fake clock via `app.state.monotonic`; a small
  limit set through settings):
  - the 11th login in a minute → 429 with `Retry-After`;
  - in fake mode, the 7th AI call in a minute → 429 (use a fake LLM);
  - a daily budget of 2 → the 3rd AI call → 429 with the daily message;
  - the budget row counts per user;
  - `X-Forwarded-For` is used only when `trust_proxy_headers` is on.
- Every existing test still passes, unchanged. The default limits are high enough for them; if a
  test file makes many AI calls, raise the limits in `tests/integration/conftest.py`'s settings,
  and change nothing else.

## Prompt for the worker (send exactly this, with D27 and Design pasted in)

You are writing code for FreelanceGuard, a Python 3.12 FastAPI backend in `backend/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** No new dependencies. Do not write the migration. All data is fake.

**Read first:** `backend/app/api/deps.py`, `backend/app/main.py`, `backend/app/config.py`,
`backend/app/api/auth.py`, every file in `backend/app/api/`, `backend/app/db/models.py`,
`backend/tests/integration/conftest.py`, `render.yaml`, `.env.example`.

[Supervisor: paste "D27" and "Design" here.]

**Edit or create only:** `backend/app/config.py`, `.env.example`, `render.yaml` (one env var),
`backend/app/services/rate_limit.py`, `backend/app/services/ai_budget.py`, `backend/app/db/models.py`
(the new table only), `backend/app/api/deps.py`, `backend/app/main.py` (the limiters on
`app.state` only), the API files that need the new dependencies (dependency lines only),
`backend/tests/integration/conftest.py` (settings only, if needed), and the 2 new test files.

When done, list every file and one line each, and **list every endpoint that got `AiAllowed`**.

---

## Acceptance checks (supervisor)

Run in this order:
1. Generate the migration (it may only add `ai_budget_usage`). Upgrade dev and test, then on test
   run downgrade -1 and upgrade again.
2. `ruff check`, `ruff format --check`, the full pytest suite, `alembic check`.
3. The test-name comparison.
4. Compare the list of AI endpoints against `grep -rn "LLM\|PrivateLLM\|Embedder\|AgentApp" app/api/`.

Do not restart the running API. Do not commit.

## Follow-up 1 (Claude, after the first run)

1. `tests/integration/test_auth.py::test_signup_validation_and_duplicate` makes 14 signups from one
   client and now hits the new 10/min limit. That test builds its own settings in
   `_build_jwt_client()`, not through the conftest. Decision: add `rate_limit_auth_per_minute=100`
   to that builder's `Settings(...)` only, the same kind of exception as the conftest settings. No
   assertion changes.
2. Remove the autouse `Base.metadata.create_all(...)` fixture from `test_rate_limits_api.py`. The
   test database is migrated, so a missing migration must make the tests fail.
3. Security: with `trust_proxy_headers` on, use the **right-most** `X-Forwarded-For` address (the
   one the trusted proxy appended), not the first one, which the client can fake. Add a test: the
   header `"1.1.1.1, 2.2.2.2"` gives `2.2.2.2`.
