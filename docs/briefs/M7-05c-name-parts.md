# Brief M7-05c — Handover Pack: hide first and last names too

- **Milestone:** M7 Part B. Follows the M7-05b live run (2026-11-26). Threat model LLM02.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-26 (1 follow-up: label words skipped, see below)

## What went wrong in M7-05b (Opus)

The live run hid the full names ("Ravi Okafor") from the prompt and the pack. But a milestone
titled **"Logo for Ravi"** kept the first name, and the AI repeated "Ravi" in its summary.
`role_labels` and `assert_no_private_details` only know the **full** display name, so a
first name alone was neither replaced nor caught. The pack was saved with "Ravi" in it.

## Design (Opus)

1. **`name_parts(display_name) -> list[str]`** (`app/services/handover.py`, pure):
   - The full name, plus every part split on whitespace, hyphens and dots.
   - Only parts with **3 or more characters** are kept (as now).
   - Parts are de-duplicated case-insensitively.
   - "Ravi Okafor" → `["Ravi Okafor", "Ravi", "Okafor"]`.
   - "Mira Tanabe-Sato" → `["Mira Tanabe-Sato", "Mira", "Tanabe", "Sato"]`.
2. **`role_labels`** maps **every part** of each person's name to that person's label.
   - If one part belongs to **two** people (for example both are called "Kenji"), map it to the
     neutral label `"a person in this deal"`. Never map it to one person's role.
   - The longest-first rule in `pseudonymise` still makes the full name win over its parts.
3. **`assert_no_private_details`** checks every name part (3+ characters), not only the full
   names, whole word and case-insensitive. The error message stays a fixed text that does not
   show the name.
   - The caller passes the parts (use `name_parts` there).
   - A part that is also a common English word could cause a false alarm. That is acceptable:
     the summary then falls back, and code's own sections are already pseudonymised with the
     same parts, so the whole content check still passes.
4. No prompt change, no schema change, no migration.

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies, no schema change, no migration, no prompt change.

**Read first:** `app/services/handover.py`, `app/ai/features/handover_pack.py`,
`tests/unit/test_handover_privacy.py`, `tests/integration/test_handover_pack.py`.

[Supervisor: paste "What went wrong in M7-05b" and "Design" here.]

**Edit only these files:**

1. `backend/app/services/handover.py`: `name_parts`, the changes to `role_labels` and to
   `assert_no_private_details`.
2. `backend/app/ai/features/handover_pack.py`: pass the name parts to the privacy checks.
3. Tests (add; do not delete or weaken):
   - `backend/tests/unit/test_handover_privacy.py`:
     - `name_parts` cases (spaces, a hyphen, a short part like "Al" skipped, duplicates);
     - `assert_no_private_details` catches a first name alone and a last name alone;
     - the error text never contains the name;
     - "Ravioli" is still not a match for "Ravi".
   - `backend/tests/integration/test_handover_pack.py`:
     - `test_first_name_in_title_replaced` ("Logo for Ravi" → "Logo for the previous freelancer");
     - `test_shared_first_name_gets_neutral_label`;
     - `test_ai_first_name_in_summary_removed` (the fake model writes "Ravi" → the summary
       is removed for privacy, and "Ravi" appears nowhere in the stored content).

**Rules:** only these files. No `.env`. Never log names, evidence, titles, the prompt or model
output. No `print` in app code. Ruff must pass (keep lines at most 100 characters). When done,
list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

**Live:** run `m705b_live.py` once more. It is in the **old** session scratchpad: copy it from
`/private/tmp/claude-501/-Users-ronakkumarsingh-Desktop-FreelanceGuard/5a8f4edd-e04c-4d80-8fe6-bdc24d938d02/scratchpad/m705b_live.py`.
Run it from `backend/` with `PYTHONPATH=. uv run python <script>` (`qwen3:4b`, rolled back).
Report:
- any name word ("mira", "tanabe", "ravi", "okafor") in the prompt (must be none);
- any name word in the stored content (must be none);
- the summary lines;
- `summary_removed_for_privacy`.

## Follow-up added by the supervisor (2026-11-26)

Name parts that equal a word in our own labels (`the`, `client`, `previous`, `freelancer`, `an`,
`admin`, `a`, `person`, `in`, `this`, `deal`) are skipped. Otherwise a test user named
"Asha Client" made the check fire on our own label "the client". Known gap: a real name that
is one of these words is not replaced.
