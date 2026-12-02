# Brief M7-11 — Breach Notice prompt v2 and a code check against false claims

- **Milestone:** M7/M8 follow-up (AI quality and safety). Golden rule 1: "AI advises, humans
  decide." CLAUDE.md: prompts are versioned files; every change gets a before/after eval.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Status:** ready to run

## Why (seen in a live draft on 2026-12-02)

A real draft from `qwen3:4b` said: "The client has already agreed to the remedies … These remedies
are automatically applied by FreelanceGuard." That is false: the client chooses a remedy, and
nothing moves money by itself. The same draft contained the literal placeholder `[facts]`, and
cited `C5` for the due date. All of it passed the current checks, which only verify that refs exist
and that `[C6]` is cited.

## Design (Opus)

### 1. Prompt v2 (`backend/app/ai/prompts/breach_notice.v2.md`, new; keep v1 unchanged)

Copy v1, then make these changes:
- Paragraph 3 becomes: "say that the client may choose one of the remedies both sides agreed to,
  which are listed below the notice. Nothing happens automatically: the client decides."
- Add these rules:
  - "Never say that a remedy, refund, payment or penalty happens automatically or has already
    happened."
  - "Never write placeholders such as [facts], [date] or [name]: write the real values from
    <facts>."
  - "Cite the due date and grace period with the refs given for them in <facts>, not other
    clauses."
- Bump `PROMPT_VERSION` in `backend/app/ai/features/breach_notice.py` to `"v2"`.

### 2. Code check (in the existing `model_validator` of `breach_notice.py`)

Reject (`ValueError`, so the existing one-retry path runs) when any paragraph:
- contains a bracketed placeholder made of words: regex `\[[A-Za-z][A-Za-z _-]{1,30}\]`. A ref
  such as `[C6]` or `[E12]` is allowed, because it matches `\[[A-Z]\d+\]`; exclude refs from the
  placeholder check;
- says remedies happen on their own: case-insensitive regex
  `\b(automatic(ally)?|already)\b.{0,40}\b(appl(y|ied|ies)|refund(ed)?|paid|transferr?ed|enforced)\b`.

Each error message names the rule and the paragraph number, and **never** quotes the text (the
same style as the other validators).

### 3. Tests (`backend/tests/unit/test_breach_notice_schema.py`, add, or a new file if none exists)

- Each forbidden pattern is rejected: "These remedies are automatically applied", "[facts]",
  "the refund has already been paid".
- These are allowed: "[C6]", "[E12]", and "The client may choose to extend the deadline."
- v2 is the loaded prompt, and v1 still exists.

### 4. Eval

Rerun `tests/evals/breach_notice/` (the Ollama judge, provisional, D14) with v2, and save the new
result: before 0.618 faithful_rate on v1. **Add 1 golden scenario** to the eval data in which the
facts make an "automatic" claim tempting. If the eval file layout makes adding a case risky, skip
it and say so.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are editing FreelanceGuard, a Python 3.12 FastAPI backend in `backend/`. You can read and edit
files only. **Use only your file tools. Never try to run a shell command: it will be denied and your
run will stop.** Read only files inside the workspace. No new dependencies. All data is fake.

**Read first:** `backend/app/ai/features/breach_notice.py`, `backend/app/ai/prompts/breach_notice.v1.md`,
the tests that cover the breach notice (search `backend/tests` for `breach`), and
`backend/tests/evals/breach_notice/`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only:** `backend/app/ai/prompts/breach_notice.v2.md`,
`backend/app/ai/features/breach_notice.py` (`PROMPT_VERSION` and the validator only), the breach
unit test file, and the eval scenario data for one new case. When done, list every file and one line
each.

---

## Acceptance checks (supervisor)

1. `ruff check`, `ruff format --check`, the full pytest suite, and the test-name comparison.
2. **Before the eval:** this is an Ollama run on fake data, so run it only when no other heavy job is
   running. Run the breach notice eval with `-m "eval and live"`, then
   `uv run python -m tests.evals.build_report`. Report the before (0.618) and after numbers
   honestly, and also `uv run python -m tests.evals.check_regression` if it exists by then.
3. Do not commit.
