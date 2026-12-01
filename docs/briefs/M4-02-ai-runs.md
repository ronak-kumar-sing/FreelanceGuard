# Brief M4-02 — `ai_runs` table, cost estimate and run logger

- **Milestone:** M4. Design doc: `ai_runs` table, "Safety, security, evals and cost" (Cost),
  `CLAUDE.md` coding standards ("every AI call ... is logged to `ai_runs`"). Decision D7.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M4-01 (no shared files; this brief does not import `app/ai/llm_client.py`).
- **Status:** done 2026-11-23

## Design (Opus)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | uuid PK | |
| `feature` | varchar(64) | e.g. `chat_to_deal`, `clarity_gate` |
| `prompt_version` | varchar(32) | e.g. `v1` |
| `provider` | varchar(32) | `ollama`, `gemini`, `fake` |
| `model` | varchar(100) | |
| `status` | `AiRunStatus` enum (text + CHECK) | `ok`, `invalid_output`, `unavailable`, `input_too_long` |
| `attempts` | int, default 0 | check `>= 0` |
| `input_tokens`, `output_tokens`, `thought_tokens` | int, default 0 | check each `>= 0` |
| `cost_micro_usd` | bigint, default 0 | check `>= 0`; 1 USD = 1,000,000 |
| `latency_ms` | int, default 0 | check `>= 0` |
| `error` | varchar(500), nullable | short message, never prompt or response text |
| `deal_id` | uuid, nullable, FK deals | |
| `user_id` | uuid, nullable, FK users | |
| `created_at` | timestamptz, default now() | index |

Prices (USD per 1M tokens, paid tier, from `docs/references/llm-apis.md`), stored as integers
in micro-USD per 1M tokens. Output price applies to output **and** thinking tokens.

| Model | Input | Output | Valid |
| --- | --- | --- | --- |
| gemini-3.8-flash | 750_000 | 3_750_000 | until 2026-12-31 |
| gemini-3.8-flash | 1_500_000 | 7_500_000 | from 2027-01-01 |
| gemini-3.6-flash | 750_000 | 3_750_000 | until 2026-12-31 |
| gemini-3.6-flash | 1_500_000 | 7_500_000 | from 2027-01-01 |
| gemini-3.5-flash-lite | 300_000 | 2_500_000 | always |
| any `ollama` or `fake` model | 0 | 0 | always |

Unknown Gemini model → cost 0 and a `logger.warning` (never crash the feature because of a price).

## Who does what

| Step | Who |
| --- | --- |
| Write the models, pricing, service and tests | Antigravity worker |
| `uv run alembic revision --autogenerate -m "m4 ai_runs"`, review, upgrade both DBs | Supervisor |
| Ruff, pytest, `alembic check` | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use SQLAlchemy 2.x typed ORM; do not
invent functions.

**Context:** every AI call is logged to an `ai_runs` table, so we can show cost per deal and
latency per feature, and debug failures. The cost is an estimate at paid list prices (the
prototype runs free). Money-like values are integers (micro-USD), never floats.

[Supervisor: paste the Design section here.]

**Create or edit only these files:**

1. `backend/app/db/models.py` — add `class AiRunStatus(StrEnum)` (put it in a new file
   `backend/app/domain/ai_run.py` and import it) and the `AiRun` model for table `ai_runs`,
   following the existing model style (`str_enum`, naming convention, `server_default`s, the
   checks, the index on `created_at`). Change nothing else in `models.py`.
2. `backend/app/domain/ai_run.py` — `AiRunStatus` with a docstring.
3. `backend/app/ai/pricing.py` (create the folder `backend/app/ai/` only if it does not exist;
   do not create `backend/app/ai/__init__.py` — another brief creates it):
   - `@dataclass(frozen=True, slots=True) class Price`: `model: str`,
     `input_micro_usd_per_million: int`, `output_micro_usd_per_million: int`,
     `valid_from: date | None`, `valid_until: date | None`.
   - `PRICES: Final[tuple[Price, ...]]` from the table, with a comment naming the source file
     and the check date 2026-11-23.
   - `def estimate_cost_micro_usd(provider: str, model: str, input_tokens: int, output_tokens: int, thought_tokens: int, on: date) -> int`:
     `ollama` / `fake` → 0; otherwise find the price valid on `on`; cost =
     `ceil(input_tokens * in_price / 1_000_000) + ceil((output_tokens + thought_tokens) * out_price / 1_000_000)`,
     with integer math only (`-(-a // b)` for ceiling); unknown model → 0 and `logger.warning`.
4. `backend/app/services/ai_runs.py` — `def record_ai_run(session: Session, *, feature: str, prompt_version: str, provider: str, model: str, status: AiRunStatus, attempts: int, input_tokens: int, output_tokens: int, thought_tokens: int, latency_ms: int, on: date, error: str | None = None, deal_id: UUID | None = None, user_id: UUID | None = None) -> AiRun`:
   computes the cost, cuts `error` to 500 chars, adds the row, `flush()`, returns it. No commit.
5. `backend/tests/unit/test_pricing.py` (`-> None`, docstring each):
   `test_ollama_is_free`, `test_flash_lite_cost` (1_000_000 in, 1_000_000 out, 0 thought →
   2_800_000), `test_thinking_tokens_use_output_price`, `test_price_changes_on_2027_01_01`
   (gemini-3.8-flash: same tokens cost twice as much on 2027-01-01 as on 2026-12-31),
   `test_rounds_up_small_amounts` (1 input token of flash-lite → 1 micro-USD),
   `test_unknown_model_is_zero`.
6. `backend/tests/integration/test_ai_runs.py`: `test_record_ai_run_saves_row` (provider
   `gemini`, model `gemini-3.5-flash-lite`, 1000 in / 500 out: cost 1_550), 
   `test_error_is_truncated` (a 600-char error is stored as 500 chars),
   `test_negative_tokens_rejected_by_db` (raw insert with `input_tokens = -1` → `IntegrityError`,
   inside `db_session.begin_nested()`).

**Rules:** only these files. No new dependencies. Do not write the migration (the supervisor
generates it). No `.env`. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m4 ai_runs"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Review the migration against the Design table (enum CHECK present — `create_constraint=True` is
already in `str_enum`; every check constraint; FKs; the index), and test `downgrade -1` then
`upgrade head` on `freelanceguard_test`.
