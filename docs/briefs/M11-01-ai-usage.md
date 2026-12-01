# Brief M11-01 — Observability from `ai_runs`: cost, latency and errors per feature

- **Milestone:** M11. Design doc: tech stack row "Langfuse traces every call", "Cost: ₹0 to run.
  Langfuse still records what each call would cost at paid prices, so the README can show cost
  per deal and latency per feature." CLAUDE.md M11: "Langfuse traces, `ai_runs` table, cost and
  latency per feature". Decisions D15, D16.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** ready to run

## D16 (recorded in `docs/decisions.md`)

Langfuse needs either a Langfuse Cloud account or a self-hosted server (Docker). Docker is not
installed, and accounts are Jyoti's to create (D15). So M11 is built on **our own `ai_runs`
table**, which already records every AI call (feature, model, tokens, latency, status, cost).
Langfuse can be added later as an extra exporter, without changing any feature code.

## Design (Opus)

### 1. Hypothetical paid-price cost (`app/ai/pricing.py`)

Ollama is free, so `cost_micro_usd` is 0 for every local run. The README needs "what it would
cost on a paid model". Add:

```python
REFERENCE_MODEL: Final = "gemini-3.5-flash-lite"
def reference_cost_micro_usd(input_tokens: int, output_tokens: int, thought_tokens: int, on: date) -> int
```

It uses the **existing** price table entry for `REFERENCE_MODEL` on that date, with the same
rounding as the existing cost function. Thought tokens are billed like output tokens, as the
existing function does; reuse it, don't copy it.

### 2. Usage summary (`app/services/ai_usage.py`, pure SQL plus Python, no new table)

```python
@dataclass(frozen=True)
class FeatureUsage:
    feature: str
    runs: int
    ok: int
    by_status: dict[str, int]
    ok_rate: float
    latency_p50_ms: int
    latency_p95_ms: int
    avg_input_tokens: int
    avg_output_tokens: int
    cost_micro_usd: int            # actual (0 on Ollama)
    reference_cost_micro_usd: int  # at REFERENCE_MODEL prices

@dataclass(frozen=True)
class UsageSummary:
    since: datetime
    until: datetime
    features: list[FeatureUsage]       # sorted by runs, descending
    total_runs: int
    total_cost_micro_usd: int
    total_reference_cost_micro_usd: int
    deals_with_ai: int
    reference_cost_per_deal_micro_usd: int   # median over deals that had any AI run; 0 if none

def usage_summary(session, *, since: datetime, until: datetime) -> UsageSummary
```

- **Latency percentiles** use Postgres `percentile_cont(0.5)` and `percentile_cont(0.95)
  WITHIN GROUP (ORDER BY latency_ms)` through `sa.func`, rounded to an int.
- **The reference cost** is summed per row, in Python or SQL, using each row's `created_at`
  date.
- **Runs without a `deal_id`** count in the feature totals, but not in the per-deal number.

### 3. API (`app/api/ai_usage.py`, register in `app/main.py`)

`GET /admin/ai-usage?days=30` (1–365, default 30): **admins only**. A user who is not an admin
gets 403 `"Admins only"`. It returns `UsageSummaryOut`, with money as integers in micro-USD
plus a display string (for example `"$0.0123"`). It never returns error texts, prompts or user
ids.

### 4. Report command (`app/services/ai_usage_report.py`)

`uv run python -m app.services.ai_usage_report --days 30` writes `docs/COSTS.md` from the dev
database:
- a table per feature: runs, ok rate, p50/p95 latency, average tokens, and the reference cost per run;
- the totals;
- the reference cost per deal;
- the line `Measured from ai_runs on <date>. Actual cost is ₹0 (local Ollama); "reference" is what the same tokens would cost on gemini-3.5-flash-lite.`

It uses `logging`, never `print`.

## Prompt for the worker (send exactly this, with the D16 and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. No schema change, no migration.

**Read first:** `backend/app/ai/pricing.py`, `backend/app/services/ai_runs.py`,
`backend/app/db/models.py` (`AiRunRow`, `User`), `backend/app/api/deps.py`, `backend/app/api/profiles.py`
(the endpoint style), `backend/app/main.py`, `backend/app/schemas/api.py`,
`backend/tests/integration/conftest.py`, `backend/tests/evals/build_report.py` (the doc-writer style).

[Supervisor: paste "D16" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/ai/pricing.py`: `REFERENCE_MODEL`, `reference_cost_micro_usd` (reuse the existing
   cost function).
2. `backend/app/services/ai_usage.py` (new) and `backend/app/services/ai_usage_report.py` (new).
3. `backend/app/api/ai_usage.py` (new). In `backend/app/main.py`, register the router only.
4. `backend/app/schemas/api.py`: add `FeatureUsageOut` and `UsageSummaryOut`.
5. Tests:
   - `backend/tests/unit/test_reference_cost.py`: the numbers, worked out by hand from the
     price table.
   - `backend/tests/integration/test_ai_usage.py`: insert fake `ai_runs` rows with known
     latencies, tokens, statuses and deals. Check:
     - the per-feature counts and `ok_rate`;
     - p50 and p95 on a known list;
     - the reference costs and their sum;
     - the median per deal;
     - runs without a deal;
     - an empty window → zeros.
   - `backend/tests/integration/test_ai_usage_api.py`:
     - an admin gets 200;
     - a non-admin gets 403;
     - `days` outside 1–365 → 422;
     - the response has no `error` or `user_id` keys.
   - `backend/tests/unit/test_ai_usage_report.py`: the markdown has a row per feature and the
     measured line (use a fake summary and a temp output path).

**Rules:** only these files. No `.env`. No `print` in app code. Ruff must pass (lines at most
100 characters). When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.
Compare the test names before and after (none removed). Then run the report command on the
dev database, and report what `docs/COSTS.md` says. The dev database may hold only a few
`ai_runs` rows; say how many.
