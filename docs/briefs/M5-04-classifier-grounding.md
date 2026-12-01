# Brief M5-04 — Classifier grounding: required scope + scope_items check

- **Milestone:** M5 (fix after the live runs). Decision D9.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-23

## Design (Opus)

1. `generate_with_tools(...)` in `backend/app/ai/tools.py` gets a new keyword argument
   `required_tools: Sequence[str] = ()`. After the loop, for each required tool name that the
   model did **not** call, our code runs that tool's handler with empty arguments and records
   it like any other call (it appears in `tool_calls` and in the fenced results). This does not
   count against `max_tool_calls`.
2. `generate_structured(...)` in `backend/app/ai/llm_client.py` gets a new keyword argument
   `validation_context: dict[str, Any] | None = None`, passed to
   `schema.model_validate_json(text, context=validation_context)`. `generate_with_tools`
   passes it through. Nothing else changes.
3. `ChangeVerdict.self_check` in `backend/app/ai/features/change_classifier.py` reads
   `info.context` (use `@model_validator(mode="after")` with a `ValidationInfo` argument):
   when the context has `"done_when"`, every `scope_items` entry of a `revision` must be in
   that list (exact text), else raise
   `ValueError("scope_items must be copied exactly from the agreed done_when list")`. Without a
   context (for example in unit tests of the schema), only the old rule applies.
4. `classify_change` passes `required_tools=("get_locked_scope",)` and
   `validation_context={"done_when": [<locked done_when items>]}`.

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Pydantic v2 (`ValidationInfo`,
`model_validate_json(..., context=...)`). No new dependencies.

**Read first:** `app/ai/tools.py`, `app/ai/llm_client.py`, `app/ai/features/change_classifier.py`,
`app/ai/testing.py`, `tests/unit/test_tool_loop.py`, `tests/unit/test_change_verdict.py`,
`tests/integration/test_change_classifier.py`.

[Supervisor: paste the Design section here.]

**Edit only these files:** `backend/app/ai/tools.py`, `backend/app/ai/llm_client.py`,
`backend/app/ai/features/change_classifier.py`, `backend/tests/unit/test_tool_loop.py`,
`backend/tests/unit/test_change_verdict.py`, `backend/tests/integration/test_change_classifier.py`.

**Tests to add:**
- `test_required_tool_runs_when_model_skips_it` (fake model makes no calls; the required tool's
  handler runs once; its result is in the final user text)
- `test_required_tool_not_run_twice` (model already called it → handler ran once)
- `test_required_tool_does_not_count_against_max_calls`
- `test_validation_context_is_passed` (a schema whose validator reads `info.context`)
- `test_revision_scope_items_must_be_in_done_when` (context `["3 logo options as PNG"]`,
  scope_items `["logo colour"]` → `ValidationError`; `["3 logo options as PNG"]` → valid)
- `test_classifier_always_reads_locked_scope` (fake model makes no tool calls; the final user
  text still contains the locked done_when items)
- `test_invented_scope_item_triggers_retry` (first final answer uses `"logo colour"`, second
  uses an exact item → attempts 2, label revision)

**Rules:** only these files. Existing tests must keep passing (do not delete or weaken any).
No `.env`. Never log change text, tool arguments or results. Ruff must pass. When done, list
every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run pytest -m live`,
`uv run alembic check`. Then repeat the three M5-03 live runs (red→blue, 10 Instagram posts,
the injection) and report label, confidence, reason, scope_items, tool calls (model vs
required), attempts, tokens, latency.
