# Brief M7-04d — Deal Assistant: no more "3 days days"

- **Milestone:** M7 Part B. Follows the M7-04c live runs (2026-11-26).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (no follow-ups; live used templates)

## What went wrong in M7-04c (Opus)

`{days}` is filled with "1 day" or "3 days", but qwen3:4b writes `{days} days`, so every live
draft said "due in 1 day days" or "3 days days late". The facts were right; the grammar was not.

## Design (Opus)

1. **The validator** (`ReminderBatch`) rejects `{days}` followed by optional spaces and then
   `day`, `days`, `-day` or `-days` (case-insensitive). The error is:
   `"{pid}: {days} already includes the word 'days'; write '{days} late', not '{days} days late'"`.
   The model gets this as its retry message.
2. **A safety net in `render_reminder`:** after filling, collapse a repeated unit, so
   `"1 day days"`, `"3 days days"` and `"3 days day"` become `"1 day"` and `"3 days"`. Use the
   regex `\b(\d+ days?)\s+-?days?\b` → `\1` (case-insensitive). This only ever touches text
   right after a number that code itself wrote.
3. **No change** to the prompt, the version, the placeholders or the templates.
4. **Small cleanups from the M7-04c review:**
   - remove the leftover alias `placeholder_values = build_placeholder_values`;
   - store each placeholder value under **one** key form only, either `{days}` or `days`, and
     use the same form everywhere;
   - for `due_soon` with `days_left == 0`, `{days}` becomes `"0 days"`. Change the fact line
     and the template so they say "due today" instead. A `due_soon` finding with 0 days left
     uses the phrase `"is due today, {due_date}"`. Write it the simplest way: give `{days}` the
     value `"today"` and make the `due_soon` fact line read `is due {days}`, where `{days}` is
     `"in 1 day"`, `"in 2 days"` or `"today"`. Update the `due_soon` template the same way.

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies, no schema change, no prompt file change.

**Read first:** `app/ai/agent/deal_assistant.py`, `tests/unit/test_reminder_schema.py`,
`tests/unit/test_render_reminder.py`, `tests/integration/test_deal_assistant.py`.

[Supervisor: paste "What went wrong in M7-04c" and "Design" here.]

**Edit only these files:**

1. `backend/app/ai/agent/deal_assistant.py`.
2. Tests (add; do not delete or weaken):
   - `backend/tests/unit/test_reminder_schema.py`:
     - `{days} days late`, `{days} day` and `{days}-days` are rejected with the new message;
     - `{days} late` passes.
   - `backend/tests/unit/test_render_reminder.py`:
     - the collapse: `"1 day days"` and `"3 days day"`;
     - normal text like `"two days"` (no digit) is not changed;
     - `due_soon` with 0 days left gives "due today";
     - every template still passes the validator.
   - `backend/tests/integration/test_deal_assistant.py`: update only the assertions that
     depend on the `due_soon` wording; keep their meaning.

**Rules:** only these files. No `.env`. Never log reminder text, titles, the prompt or model
output. No `print` in app code. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

**Live:** one run of the M7-04c live script (start and resume in separate processes, then
clean up). Report:
- both final draft texts: no "day days" or "days days";
- `text_source` and attempts;
- 0 bad facts;
- resume → `done`.
