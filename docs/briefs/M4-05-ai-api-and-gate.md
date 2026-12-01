# Brief M4-05 — AI endpoints, Clarity Gate enforcement, live test

- **Milestone:** M4 (last brief). Design doc: "What makes FreelanceGuard unique" point 2 ("A deal
  cannot be sent until every goal passes"), AI features 1 and 2, golden rule 1. Decision D7.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M4-03 and M4-04.
- **Status:** done 2026-11-23

## Design (Opus)

- **New table `clarity_checks`** (one row per checked goal):
  `id` uuid PK; `goal_hash` char(64) (SHA-256 of `canonical_json({"title": ..., "done_when": [...]})`,
  reusing `app/domain/hashing.py`); `score` int (check 0–100); `passed` bool; `ai_run_id` uuid
  nullable FK `ai_runs`; `user_id` uuid FK `users`; `created_at` timestamptz default now();
  index on `goal_hash`.
- **Gate rule (normal code, a service):** before `create_deal` or `propose_version`, every
  milestone goal of the new contract must have a `clarity_checks` row with `passed = true`,
  the same `goal_hash`, made by the same user, in the last 30 days. Otherwise
  `ContractError(f"Goal '{title}' has not passed the Clarity Gate: run a clarity check first")`
  → 409. Editing a goal changes its hash, so it must be checked again.
- **Setting** `clarity_gate_required: bool = True`. The existing M3 API tests (Gate 1 etc.) set
  it to `False` in their fixture, because they test money and state, not clarity. New tests
  run with `True`.
- **LLM client in the app:** `create_app(..., llm_client: LLMClient | None = None)`; when
  `None`, build it lazily with `make_llm_client(settings)` on first use (no network at
  startup). A dependency `get_llm_client(request)` returns it, so tests can inject
  `FakeLLMClient`.
- **Endpoints** (need `X-User-Id`):

  | Method and path | Body | Returns |
  | --- | --- | --- |
  | `POST /ai/chat-to-deal` | `{"chat_text": str}` (max 60,000 chars) | `ChatDraftOut`: `title`, `country`, `currency`, `milestones` [`title`, `done_when`, `price` (smallest unit or null), `due_date` or null, `evidence`], `missing_info`, `model`, `ai_run_id` |
  | `POST /ai/clarity-check` | `{"goals": [{"title": str, "done_when": [str]}]}` (1–10 goals) | list of `ClarityOut`: `title`, `score`, `passed`, `problems`, `suggested_done_when`, `goal_hash` |

  The draft is **not** saved as a deal. The client edits it and sends it with `POST /deals`
  (golden rule 1: AI advises, humans decide).
- **AI errors keep their log row.** `get_db` rolls back on an exception, which would also
  delete the `ai_runs` row of a failed call. So the AI endpoints catch `LLMError` themselves
  and **return** an error response (they do not raise), so the session commits the log row:
  `LLMUnavailable` → 503 `"The AI model is not available right now"`, `LLMOutputInvalid` →
  502 `"The AI answer was not valid. Try again."`, `LLMInputTooLong` → 413
  `"The text is too long"`. The response never contains model text.
- **Live test:** register a pytest marker `live` and skip it by default
  (`addopts = "-ra -m 'not live'"`). One live test runs the clarity check on a fake clear goal
  with local Ollama; run it by hand with `uv run pytest -m live`.

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests | Antigravity worker |
| Autogenerate the migration `m4 clarity_checks`, review, upgrade both DBs | Supervisor |
| Ruff, pytest, `alembic check`, `pytest -m live` (Ollama) | Supervisor |
| Live smoke test with curl on the dev server with Ollama | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. No new dependencies.

**Read first and reuse (do not copy):** `app/main.py`, `app/config.py`, `app/api/deps.py`,
`app/api/deals.py`, `app/schemas/api.py`, `app/schemas/deal.py`, `app/db/models.py`,
`app/domain/hashing.py`, `app/services/contracts.py`, `app/ai/*`, `app/ai/features/*`,
`tests/integration/conftest.py`, `tests/integration/test_gate1.py`, `pyproject.toml`.

[Supervisor: paste the Design section here.]

**Edit or create only these files:**

1. `backend/app/config.py` — add `clarity_gate_required: bool = True`. Nothing else.
2. `backend/app/db/models.py` — add the `ClarityCheck` model (table `clarity_checks`). Nothing else.
3. `backend/app/services/clarity.py` — `def goal_hash(title: str, done_when: Sequence[str]) -> str`;
   `def save_results(session, results: Sequence[ClarityResult], user_id: UUID) -> list[ClarityCheck]`;
   `def require_clarity(session, deal: Deal, user_id: UUID, now: datetime, max_age_days: int = 30) -> None`
   (raises the `ContractError` from the design for the first goal without a valid pass).
4. `backend/app/services/contracts.py` — call `require_clarity(...)` at the start of
   `create_deal` and `propose_version` **only when** a new keyword argument
   `clarity_required: bool = True` is true. Nothing else changes.
5. `backend/app/api/deps.py` — add `get_llm_client` and the alias `LLM = Annotated[LLMClient, Depends(get_llm_client)]`.
6. `backend/app/api/ai.py` (new) — the two endpoints from the design, with the error handling
   from the design.
7. `backend/app/api/deals.py` — pass `clarity_required=request.app.state.settings.clarity_gate_required`
   (or the settings via a dependency) to `create_deal` and `propose_version`. Nothing else.
8. `backend/app/schemas/api.py` — add `ChatToDealIn`, `ChatDraftOut`, `ClarityGoalIn`,
   `ClarityCheckIn`, `ClarityOut`. Nothing else.
9. `backend/app/main.py` — the `llm_client` parameter and lazy creation, include the `ai`
   router. Nothing else.
10. `backend/pyproject.toml` — only the pytest section: `markers = ["live: calls a real local model (Ollama)"]`
    and `addopts = "-ra -m 'not live'"`.
11. `backend/tests/integration/conftest.py` — the `client` fixture keeps working for old tests
    with `clarity_gate_required=False`; add a fixture `gated_client` (same, but `True`, and a
    `FakeLLMClient` you can fill per test) and a fixture `fake_llm`.
12. `backend/tests/integration/test_ai_api.py` (new):
    - `test_chat_to_deal_returns_draft_not_deal` (200; no new `deals` row)
    - `test_chat_to_deal_needs_user_header` (401)
    - `test_clarity_check_saves_results` (one passed, one failed goal; two `clarity_checks` rows)
    - `test_create_deal_blocked_until_goals_pass` (gated: `POST /deals` → 409 with `"Clarity Gate"`;
      after a passing clarity check of the same goals by the same user → 201)
    - `test_edited_goal_needs_new_check` (pass, then change one `done_when` item → 409)
    - `test_other_users_check_does_not_count`
    - `test_ai_unavailable_returns_503_and_keeps_log` (a fake client that raises
      `LLMUnavailable`: 503, and the `ai_runs` row with status `unavailable` exists afterwards)
    - `test_invalid_output_returns_502_without_model_text`
    - `test_too_many_goals_returns_422`
13. `backend/tests/live/test_live_ollama.py` (new, `@pytest.mark.live`): one test that runs
    `check_goal` with `OllamaClient` (`qwen3:4b`) on the fake goal `"Logo design"` with
    `["3 logo options as PNG, 2000x2000 px", "Final logo as SVG sent by email"]` inside the
    `db_session` and asserts only that a `ClarityResult` with a score 0–100 comes back.

14. Three fixes from the M4-03/M4-04 review (change nothing else in these files):
    - `backend/app/ai/features/chat_import.py` — the phone rule is too wide (`"15000 5000"`
      and `"15000000"` became `[phone]`, which hides prices from the AI). New rule: a candidate
      is a phone number only if it **starts with `+` and has 8–15 digits**, or has **10–15
      digits** in total. Dates stay untouched as now. Add tests to
      `backend/tests/unit/test_chat_import.py`: `"₹1,50,000 and 15000 5000"` and
      `"Total 15000000 rupees"` are unchanged; `"+91 98765 43210"`, `"9876543210"` and
      `"090-1234-5678"` are redacted.
    - `backend/app/ai/llm_client.py` — `LLMOutputInvalid` gets attributes `usage: LLMUsage` and
      `attempts: int` (set by `generate_structured`), so a failed call still records its real
      tokens. `backend/app/ai/features/chat_to_deal.py` and `clarity_gate.py` use them in
      `record_ai_run` for `invalid_output`. Update the two `invalid_output` tests to assert the
      tokens (fake client: 20 in / 40 out) and that **exactly one** `ai_runs` row exists.
    - Add one `unavailable` test to `backend/tests/integration/test_chat_to_deal.py` (a fake
      client that raises `LLMUnavailable` → one row with status `unavailable`, error re-raised).

**Rules:** only these files. No new dependencies. Do not write the migration (the supervisor
generates it). No `.env`. Fake data only. Never log chat or goal text. Ruff must pass. When
done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m4 clarity_checks"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run pytest -m live
uv run alembic check
```

Live smoke test on the dev server with Ollama (fake seed users): `POST /ai/clarity-check` with
a clear and a vague goal, `POST /deals` with the vague goal → 409, then with the clear goal → 201,
`POST /ai/chat-to-deal` with the English fake chat. Stop the server; port free.
