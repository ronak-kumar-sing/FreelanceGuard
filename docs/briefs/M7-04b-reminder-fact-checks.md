# Brief M7-04b — Deal Assistant: code checks every date and number in a reminder

- **Milestone:** M7 Part B. Follows the M7-04 live run (2026-11-26). Threat model LLM01, LLM09.
- **Written by:** Claude (Opus, including the prompt). **Code by:** Antigravity worker
  `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (no follow-ups; safety goal met, reliability 1 of 3)

## What went wrong in M7-04 (Opus)

| Live-run problem | Fix (normal code) |
| --- | --- |
| A reminder said "due in 1 day on **2026-1:**". The prompt had the right date, but nothing checked what the model wrote back (LLM09, misinformation). | **Fact check in the schema validator:** every date and every number in a reminder must be one of the facts code gave for that proposal. If not, the answer fails, and the model gets one retry with a clear error. |
| Approve and reject depend on the LLM client, but resuming never calls the model. A broken AI setting would block a human decision. | `AgentContext.llm` becomes optional; `on_draft_decided` does not take an LLM; `app/api/drafts.py` drops the `LLM` dependency. |
| The titles fence is weaker than the Submission Checker's: there is no random boundary, only one exact closing tag is neutralised, and there is no injection scan. | Reuse `app/domain/injection.py`: a random boundary id, `neutralise_tags` for `untrusted_titles` and `facts`, and `scan_injection` on each title. A flagged title is shown as `(title hidden: looks like instructions)`. |
| The resume-failure test could pass without the savepoint. | A stronger test: the fake resume **writes to the database** and then raises. The approval stays, and the fake write is rolled back. |
| The checkpointer's connection pool is never closed. | Close it at app shutdown (FastAPI `lifespan`). |

## Design (Opus)

### 1. Allowed facts per proposal (`write_drafts_node`)

Code already writes one fact line per proposal. Build `allowed[pid] = {"dates": set[str], "numbers": set[str]}` from the **same values**:
- **Dates:** every ISO date in that proposal's numbers (`due_date`, `auto_release_on`).
- **Numbers:**
  - the milestone `position`;
  - every integer in its numbers (`days_left`, `days_late`, `days_silent`, `check_in_every_days`, `days_waiting`);
  - the year, month and day parts of its dates, as plain numbers without leading zeros
    (for example `2026`, `12`, `15`).

Pass `validation_context={"proposal_ids": [...], "allowed": allowed}`.

### 2. Validator rules (`ReminderBatch`, added after the existing checks)

For each item, with `a = allowed[item.proposal_id]`:
1. **Month names are not allowed.** A word like `January` to `December`, or `Jan` to `Dec`
   followed by a digit, gives `"{pid}: write dates as YYYY-MM-DD, exactly as in the facts"`.
2. **Date-like tokens:** find every match of `\d{4}[-/.]\d{1,2}(?:[-/.]\d{1,2})?\b`, plus any
   `\d{4}-\d` that is cut off, like `2026-1:`. Each match must be **exactly** one of `a["dates"]`.
   Otherwise: `"{pid}: the date '{token}' is not in the facts; use {sorted dates}"`.
3. **Numbers:** remove the date matches from the text. Then every `\b\d+\b` must be in
   `a["numbers"]`. Otherwise: `"{pid}: the number '{n}' is not in the facts"`.

### 3. Prompt v2 (`backend/app/ai/prompts/deal_assistant_reminder.v2.md`; keep v1)

`PROMPT_VERSION = "v2"`. Write **exactly the v1 text**, with this line added just before
"Write in English.":

```text
Write every date exactly as it appears in <facts> (YYYY-MM-DD). Use only numbers that appear
in that reminder's fact line.
```

### 4. Titles fence

`boundary = secrets.token_hex(4)`; `<untrusted_titles id="{boundary}">` …
`</untrusted_titles id="{boundary}">`. For each title, run `scan_injection(title, source=f"T{pos}")`.
A flagged title becomes `(title hidden: looks like instructions)` in the prompt; the draft
content never contains the title text. `neutralise_tags(title, ("untrusted_titles", "facts"))`.
The first line of the user prompt (written by code) says: `The milestone titles are between the two untrusted_titles tags with id="{boundary}".`

### 5. No LLM for decisions

- `AgentContext.llm: LLMClient | None`.
- `on_draft_decided(app, session, draft, *, now)`: no `llm` argument; it passes `llm=None`.
- `write_drafts_node` raises `RuntimeError("write_drafts needs an LLM client")` if `llm` is
  None. This cannot happen on resume, because resume starts after that node.
- `app/api/drafts.py` no longer depends on `LLM`.

### 6. Shutdown

`make_postgres_checkpointer` returns the saver. `get_agent_app` keeps the pool in
`app.state.agent_pool`. `create_app` adds a `lifespan` that closes `app.state.agent_pool` if it
exists. Keep startup lazy, exactly as now.

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. No schema change, no migration. Use FastAPI's
`lifespan` (`from contextlib import asynccontextmanager`) only as described.

**Read first:** `app/ai/agent/deal_assistant.py`, `app/ai/agent/runner.py`,
`app/ai/agent/checkpointer.py`, `app/ai/agent/findings.py`, `app/api/drafts.py`, `app/api/deps.py`,
`app/main.py`, `app/domain/injection.py`, `app/ai/prompts/deal_assistant_reminder.v1.md`,
`tests/unit/test_reminder_schema.py`, `tests/integration/test_deal_assistant.py`,
`tests/integration/test_assistant_api.py`, `tests/integration/conftest.py`.

[Supervisor: paste "What went wrong in M7-04" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/ai/agent/deal_assistant.py`: allowed facts, validator rules, titles fence,
   optional `llm`, `PROMPT_VERSION = "v2"`.
2. `backend/app/ai/prompts/deal_assistant_reminder.v2.md` (new).
3. `backend/app/ai/agent/runner.py`: the `on_draft_decided` signature.
4. `backend/app/api/drafts.py`: drop the `LLM` dependency.
5. `backend/app/api/deps.py` and `backend/app/main.py`: keep the pool and close it in `lifespan`.
   `backend/app/ai/agent/checkpointer.py` only if needed for that.
6. Tests (add; do not delete or weaken):
   - `backend/tests/unit/test_reminder_schema.py`:
     - the garbled `2026-1:` is rejected;
     - a wrong date is rejected;
     - `November 26` is rejected;
     - a wrong number ("due in 3 days" when the fact says 1) is rejected;
     - the milestone number and the right date pass;
     - a reminder with no numbers at all passes.
   - `backend/tests/integration/test_deal_assistant.py`:
     - `test_wrong_date_triggers_retry` (the fake model gives a bad date first → attempts 2);
     - `test_flagged_title_hidden_from_prompt`;
     - `test_titles_between_random_boundary` (the title is **between** the two tags, and two
       runs have different ids).
   - `backend/tests/integration/test_assistant_api.py`:
     - `test_decisions_work_without_llm` (override `get_llm_client` to raise; approve and
       reject still work, and the run still finishes);
     - `test_approve_kept_when_resume_writes_then_fails` (the fake `on_draft_decided` updates
       the run row, flushes, then raises; after the request the draft is `approved` and the
       run row change is gone).

**Rules:** only these files. No `.env`. Never log reminder text, titles, the prompt or model
output. No `print` in app code. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

**Live run:** repeat the M7-04 live run (`qwen3:4b`, real `PostgresSaver`, start in one process
and resume in a new one, then clean up), **3 times**. Report:
- every reminder text;
- the attempts, and how many first answers failed the fact check (with the error);
- whether any saved text has a date or number that is not in the facts. **It must be 0.**
