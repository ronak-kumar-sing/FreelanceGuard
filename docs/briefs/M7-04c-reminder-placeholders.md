# Brief M7-04c — Deal Assistant: the AI writes placeholders, code fills in the facts

- **Milestone:** M7 Part B. Follows the M7-04b live runs (2026-11-26). Decision D13. Threat
  model LLM01, LLM09.
- **Written by:** Claude (Opus, including the prompt). **Code by:** Antigravity worker
  `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (no follow-ups; 3/3 runs with drafts, 0 wrong facts; "days days" open)

## What went wrong in M7-04b (Opus)

The fact check worked: **0 wrong dates or numbers were saved**. But qwen3:4b failed it in 2 of 3
runs (it kept writing `2026-1:` and then `(2: 2026-11-26)`), so those runs made no reminders
at all. **Fix (golden rule 7, approved by Jyoti 2026-11-26):** the AI never writes a fact. It
writes the friendly wording with placeholders like `{due_date}`, and code fills in the real
values. If the AI still fails, code writes a plain template reminder, so the person always gets
a draft.

A bonus for security: the model no longer needs the milestone titles at all, so the user-written
titles are **removed from the prompt**. The `{title}` placeholder is filled in by code. That
removes the injection surface of this feature.

## Design (Opus)

### 1. Placeholders per finding (`app/ai/agent/deal_assistant.py`)

| finding code | allowed placeholders | how code fills them |
| --- | --- | --- |
| `due_soon` | `{milestone}` `{title}` `{days}` `{due_date}` | position; title; `"1 day"` / `"N days"` (from `days_left`); ISO date |
| `overdue` | `{milestone}` `{title}` `{days}` `{due_date}` | …; from `days_late`; … |
| `checkin_missed` | `{milestone}` `{title}` `{days}` `{check_in_days}` | …; from `days_silent`; `"every N days"` |
| `review_waiting` | `{milestone}` `{title}` `{days}` `{auto_release_on}` | …; from `days_waiting`; ISO date |

`{title}`:
- the milestone title, cut to 80 characters;
- if `scan_injection(title)` flags it, use `"this milestone"` instead.

`{milestone}` becomes `"Milestone N"`.

### 2. The prompt (no titles, no values)

**Remove `<untrusted_titles>` from the prompt completely.** Each fact line describes the
situation with placeholders only. For example:
```text
P1 (to the freelancer): {milestone} ({title}) is due in {days}, on {due_date}. Nothing has been submitted yet.
Allowed placeholders: {milestone}, {title}, {days}, {due_date}
```
The other codes:
- `overdue`: "… is {days} late. It was due on {due_date}. Nothing has been submitted yet."
- `checkin_missed`: "There has been no progress check-in on {milestone} ({title}) for {days}. The agreed check-in is {check_in_days}."
- `review_waiting` (to the client): "{milestone} ({title}) was submitted {days} ago and is waiting for your review. It is paid automatically on {auto_release_on}."

The first line of the user prompt, written by code:
`Write one reminder for each line inside <facts>.`

### 3. Schema and validator (`ReminderBatch`)

Keep the id rules and the link / email checks. **Replace** the M7-04b date and number rules
with these:
1. **No digit at all** (`\d`) in `text`. Error:
   `"{pid}: do not write numbers or dates; use the placeholders {allowed}"`.
2. Every `{...}` in the text must be one of that proposal's allowed placeholders. Error:
   `"{pid}: unknown placeholder {x}; use only {allowed}"`.
3. A `{` or `}` that is not part of a placeholder → an error.
4. The text must contain `{milestone}` or `{title}`, so the reminder says which milestone it
   is about.
5. The `text` length stays 20–600, counted **before** filling.

Context: `{"proposal_ids": [...], "allowed": {pid: [...]}}`.

### 4. Filling (`render_reminder(text, values) -> str`, pure)

- Replace each placeholder with its value. One pass over the template, so a value that
  contains `{` is never filled again.
- The result must be at most 1,000 characters (the draft limit). Cut the title further if
  needed.
- The filled text is what `create_draft` stores.

### 5. Template fallback (no AI needed)

`template_reminder(finding_code) -> str`, a fixed English text per code with the same
placeholders. For example:
- `due_soon`: `"Hi! A friendly reminder: {milestone} ({title}) is due in {days}, on {due_date}. Could you share a quick update on how it is going?"`
- `overdue`: `"Hi! {milestone} ({title}) was due on {due_date} and is now {days} late. Could you tell me when you expect to submit it?"`
- `checkin_missed`: `"Hi! There has been no progress check-in on {milestone} ({title}) for {days}. Could you post a short update?"`
- `review_waiting`: `"Hi! I submitted {milestone} ({title}) {days} ago. Could you review it? It will be paid automatically on {auto_release_on} if there is no review."`

If `write_drafts` hits any `LLMError`:
- record the `ai_runs` row as now;
- use the templates for **all** proposals;
- continue to `save_drafts` (not to `finish_failed`).

The run's state gets `text_source: "ai" | "template"`. Store it in `assistant_runs.outcome` as
`{"text_source": ...}` while the run is waiting; `finish` merges in the approved and rejected
counts. The `assistant_run_started` event gets `text_source`. `finish_failed` stays only for
unexpected non-LLM errors.

### 6. Prompt v3 (`backend/app/ai/prompts/deal_assistant_reminder.v3.md`, write exactly this; keep v1 and v2)

`PROMPT_VERSION = "v3"`.

```text
You write short, polite reminders for a FreelanceGuard deal. A person will read each reminder,
may edit it, and decides whether to send it. You never send anything.

Inside <facts> there is one line per reminder, with its id (P1, P2, ...), who it is for, the
situation, and the placeholders you may use.

For each line, write one reminder:
- proposal_id: the id, copied exactly.
- text: 2 to 4 friendly sentences to that person. Use the placeholders in curly brackets, for
  example {milestone} or {due_date}, exactly as written. FreelanceGuard replaces them with the real
  values. Never write a number or a date yourself.
  Say which milestone it is about and the situation, and ask one clear question or next step.
  No threats, no blame, no guesses about why. No links, email addresses or phone numbers.
Write in English. Return only JSON that matches the schema.
```

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. No schema change, no migration.

**Read first:** `app/ai/agent/deal_assistant.py`, `app/ai/agent/findings.py`, `app/ai/agent/runner.py`,
`app/domain/injection.py`, `app/ai/prompts/deal_assistant_reminder.v2.md`,
`tests/unit/test_reminder_schema.py`, `tests/integration/test_deal_assistant.py`,
`tests/integration/test_assistant_api.py`.

[Supervisor: paste "What went wrong in M7-04b" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/ai/agent/deal_assistant.py`: placeholders, the new prompt building (no titles),
   the new validator rules, `render_reminder`, `template_reminder`, the template fallback,
   `text_source`, `PROMPT_VERSION = "v3"`.
2. `backend/app/ai/prompts/deal_assistant_reminder.v3.md` (new, exactly the text above).
3. `backend/app/ai/agent/runner.py`: only if needed for `text_source` in the event.
4. Tests:
   - `backend/tests/unit/test_reminder_schema.py`: the M7-04b date and number tests checked
     a rule that this brief replaces on purpose. **Rewrite them, do not delete them.** Every
     text they rejected (`2026-1:`, a wrong date, `November 26`, a wrong number) must still
     be rejected under the new "no digit" rule (or the month-name text must now be rejected
     because it has a digit). The passing cases now use placeholders. Also add:
     - an unknown placeholder → error;
     - a stray `{` → error;
     - missing `{milestone}` and `{title}` → error;
     - a placeholder allowed for another proposal → error.
   - `backend/tests/unit/test_render_reminder.py` (new):
     - the plural "1 day" / "3 days";
     - a title containing `{due_date}` is not filled a second time;
     - a flagged title becomes "this milestone";
     - a long title is cut;
     - every `template_reminder` text passes the validator for its code.
   - `backend/tests/integration/test_deal_assistant.py`:
     - `test_titles_not_in_prompt` (a fake title text never appears in the prompt);
     - `test_draft_text_has_real_values` (the saved draft has the real due date and
       "Milestone 1", and no `{` left);
     - `test_ai_failure_uses_templates` (the fake LLM always fails → drafts saved from
       templates, the run is `waiting`, `outcome.text_source` is "template", the `ai_runs`
       row is `invalid_output`);
     - change `test_ai_failure_saves_findings_and_no_drafts` to the new behaviour (template
       drafts are saved; the findings assertions stay), and rename it
       `test_ai_failure_saves_findings_and_template_drafts`;
     - change the M7-04b titles-boundary and flagged-title tests to check that titles are not
       in the prompt at all, and that a flagged title is rendered as "this milestone" in the
       draft.

**Rules:** only these files. No `.env`. Never log reminder text, titles, the prompt or model
output. No `print` in app code. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

**Live run:** repeat the M7-04b live run **3 times** (`qwen3:4b`, real `PostgresSaver`, start
and resume in separate processes, full cleanup). Targets and report:
- every run has 2 drafts (from the AI or from the templates): **3 of 3**;
- dates and numbers in saved drafts that are not in the facts: **0**;
- the `text_source` of each run, the attempts, and every final draft text;
- resume in a new process → `done` in every run.
