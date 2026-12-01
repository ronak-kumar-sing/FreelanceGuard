# Brief M7-05b — Handover Pack: the AI never sees names; a privacy failure falls back

- **Milestone:** M7 Part B. Follows the M7-05 live run (2026-11-26). Threat model LLM02.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** built 2026-11-26; live found a first-name leak (see PROGRESS) → M7-05c

## What went wrong in M7-05 (Opus)

1. **Display names reach the model.** `render_event` writes the actor's display name into the
   evidence ("Ravi Okafor submitted …"). The pack will go to a stranger, and the model does not
   need names. This is data minimisation: do not send what is not needed.
2. **A name in the summary fails the whole request** (422) instead of saving the pack without a
   summary. Code's own sections are lost because of an AI mistake.
3. **A name inside a user-written text** (for example a milestone titled "Logo for Ravi") would
   also fail the whole request, although code could simply replace it.

## Design (Opus)

### 1. Role labels instead of names (`app/services/handover.py`)

```python
def role_labels(session, deal) -> dict[str, str]
    # {client display_name: "the client", freelancer display_name: "the previous freelancer"}
    # plus every admin user who appears as an event actor in this deal: "an admin".
    # Names shorter than 3 characters are skipped (same rule as assert_no_private_details).

def pseudonymise(text: str, labels: dict[str, str]) -> str
    # replaces each name (case-insensitive, whole words, longest name first) with its label
```

- **Evidence:** before `format_evidence`, build a new `EvidenceSet` where every item's
  `text` is `pseudonymise(text, labels)`. Use `dataclasses.replace`. The refs and the chain hash
  stay the same. The model only ever sees the labels.
- **Code sections:** apply `pseudonymise` to the titles, the `done_when` items, the filenames
  and the links, **before** `redact_contacts`. A name written into a title becomes
  "the previous freelancer".
- **`<facts>`:** these are already written by code with no names. Keep them that way.

### 2. Two-step privacy check

1. **Check the summary lines first**, with `assert_no_private_details({"summary": lines})`. If
   it fails:
   - keep code's sections and set `summary: []`, `summary_available: false` and
     `"summary_removed_for_privacy": true`;
   - keep the `ai_runs` row as it is (`ok`), because the model answered and code rejected the
     content;
   - log only the ids.
2. **Then check the whole content**, exactly as now. After `pseudonymise` and redaction this
   should never fail. If it does, it is a bug in code: raise as now, and store nothing.

When the summary passes, set `"summary_removed_for_privacy": false`.

### 3. No other change

No prompt change, no schema change, no migration.

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies, no schema change, no migration, no prompt change.

**Read first:** `app/services/handover.py`, `app/ai/features/handover_pack.py`,
`app/services/evidence.py` (`EvidenceItem`, `EvidenceSet`, `build_evidence`), `app/db/models.py`
(`User.display_name`), `tests/unit/test_handover_privacy.py`, `tests/integration/test_handover_pack.py`.

[Supervisor: paste "What went wrong in M7-05" and "Design" here.]

**Edit only these files:**

1. `backend/app/services/handover.py`: `role_labels`, `pseudonymise`, and their use in the code sections.
2. `backend/app/ai/features/handover_pack.py`: pseudonymised evidence and the two-step check.
3. Tests (add; do not delete or weaken):
   - `backend/tests/unit/test_handover_privacy.py`:
     - `pseudonymise` replaces whole words in any case, longest name first ("Ravi Okafor"
       before "Ravi"), and does not touch "Ravioli";
     - short names are skipped.
   - `backend/tests/integration/test_handover_pack.py`:
     - `test_prompt_contains_no_display_names` (neither display name appears in the user prompt sent to the fake model; "the previous freelancer" does);
     - `test_name_in_title_replaced_by_role`;
     - `test_ai_names_person_saves_pack_without_summary` (the fake model writes a display
       name → the pack is saved, `summary_available` is false,
       `summary_removed_for_privacy` is true, and the code sections are present).
     - The M7-05 test `test_display_name_in_ai_summary_rejected` checked the behaviour this
       brief changes on purpose. Rename it to `test_display_name_in_ai_summary_removed`,
       assert the new fallback, and keep its check that the name appears **nowhere** in the
       stored content.

**Rules:** only these files. No `.env`. Never log names, evidence, titles, the prompt or model
output. No `print` in app code. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

**Live:** repeat the M7-05 live run once (`qwen3:4b`, rolled back). Also add a milestone title
"Logo for Ravi". Report:
- whether any display name appears in the **prompt** (must be none) or the stored content
  (must be none);
- the summary lines;
- `summary_removed_for_privacy`.
