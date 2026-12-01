# Brief M6-03b — Grounding fixes from the M6-02/M6-03 live runs

- **Milestone:** M6. Decision D10. Found in the live runs on 2026-11-24.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M6-04 (no shared files).
- **Status:** done 2026-11-24

## What went wrong and the fix (Opus)

| Live-run problem | Cause | Fix (normal code) |
| --- | --- | --- |
| The Breach Notice said the freelancer's last event "occurred 5 days after the due date" (false) | Evidence lines and facts have **no dates**, so the model guessed | Every event line gets its UTC date: `[E4] (2026-12-03) Kenji Freelancer accepted ...`. Facts get `Last freelancer activity: E4 on 2026-12-03` (or `none since the deal started`). |
| The pack said "late" without checking the due date | The model had no "today" | The evidence block starts with `Today is <date>.` (a plain line, not citable). |
| Refs written inside the text, like "(E1)" or "[E1]" | The model ignores rule 1 sometimes | Code strips `[E1]`, `(E1)`, `(E1, E2)` style refs from `text` after validation (the refs stay in `refs`). |
| Two sends at the same moment could both pass the draft check | `send_document` does not lock the document row | Lock the deal row, then the document row (`with_for_update()`), before checking `draft`. |

Correctness of each citation ("does E4 really say this?") is not checked by code. That is an
eval in M8 (LLM-as-judge on citation faithfulness).

## Prompt for the worker (send exactly this, with the section above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. No new dependencies, no schema change.

**Read first:** `app/ai/features/evidence_pack.py`, `app/ai/features/breach_notice.py`,
`app/services/breach.py`, `app/services/evidence.py`, and their tests.

[Supervisor: paste the "What went wrong and the fix" section here.]

**Edit only these files:**

1. `backend/app/ai/features/evidence_pack.py` — `format_evidence(evidence, max_items, today)`
   adds `Today is <today ISO>.` as the first line inside `<evidence>`, and a date for every item
   that has `occurred_at` (UTC date, ISO). Add `strip_inline_refs(text: str) -> str` (removes
   `[E1]`, `[C6]`, `[M2]`, `(E1)`, `(E1, E2)`, `(E1,E2)` patterns and tidies double spaces and a
   space before punctuation) and apply it to every kept line's `text` before storing.
2. `backend/app/ai/features/breach_notice.py` — pass `today` to `format_evidence`; apply
   `strip_inline_refs` to paragraphs.
3. `backend/app/services/breach.py` — `AbandonmentFacts` gets `last_freelancer_activity_on: date | None`;
   `format_facts` prints `Last freelancer activity: E4 on 2026-12-03` or
   `Last freelancer activity: none since the deal started`; `send_document` locks the deal row
   and then the document row with `with_for_update()` before the draft check.
4. Tests (add, do not delete or weaken):
   `backend/tests/unit/test_evidence_pack_schema.py` (today line, dates on event lines, no date
   on clause lines, `strip_inline_refs` cases), `backend/tests/unit/test_breach_rules.py`
   (`format_facts` both ways), `backend/tests/integration/test_breach_notice.py`
   (`last_freelancer_activity_on` is the event's UTC date), `backend/tests/integration/test_evidence_pack.py`
   (stored text has no inline refs).

**Rules:** only these files. No `.env`. Never log evidence or model output. Ruff must pass.
When done, list every file and one line each.

---

## Acceptance checks (supervisor)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.
Repeat the two live runs from M6-02/M6-03 and report whether the dates in the output are now correct.
