# Brief M1-02 — Country, contract terms and default clauses

- **Milestone:** M1 Python refresh. Design doc: "The contract: rules both sides agree to
  first" (clauses 1–9) and "If the freelancer ghosts". Decision D4.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M1-01 (it uses `backend/app/domain/__init__.py`, which M1-01 creates).
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Run Ruff and pytest in `backend/` | Supervisor |

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to.

**Context:** every FreelanceGuard deal is a contract with standard clauses that both sides accept
before work starts. The numbers in the clauses (days, counts) must be exact, so they live in
normal typed code, never in AI output. A deal follows the rules of one country: India (`IN`)
or Japan (`JP`). Clause 9 (Japan's required terms under the Freelance Act) exists only for
Japan deals.

**Create only these files:**

1. `backend/app/domain/country.py`:
   - Module docstring (one sentence).
   - `class Country(StrEnum)`: `IN = "IN"`, `JP = "JP"`.

2. `backend/app/domain/clauses.py`:
   - Module docstring (one or two simple sentences).
   - `class ClauseType(StrEnum)` with exactly these members, in this order:
     `SCOPE = "scope"`, `PAYMENT = "payment"`, `REVISIONS = "revisions"`,
     `COMMUNICATION = "communication"`, `DEADLINES = "deadlines"`,
     `ABANDONMENT = "abandonment"`, `HANDOVER = "handover"`, `DISPUTES = "disputes"`,
     `REQUIRED_TERMS_JP = "required_terms_jp"`.
   - `@dataclass(frozen=True, slots=True) class ContractTerms` with these `int` fields and
     defaults, each with a short `#` comment saying what it means:
     - `revisions_per_milestone: int = 3`
     - `auto_release_days: int = 7` (client silence after a submission → payment released)
     - `reply_within_working_days: int = 2`
     - `check_in_every_days: int = 7` (progress update on long milestones)
     - `abandonment_grace_days: int = 3` (no work and no reply this long after a due date)
     - `payment_due_max_days: int = 60` (Japan: pay within 60 days of receiving the work)
     - `__post_init__` raises `ValueError(f"{name} must be a positive int")` for any field that
       is not an `int`, is a `bool`, or is `< 1`. Loop over `dataclasses.fields(self)`.
   - `@dataclass(frozen=True, slots=True) class Clause` with `number: int`,
     `type: ClauseType`, `title: str`, `text: str`.
   - `def default_clauses(country: Country, terms: ContractTerms | None = None) -> tuple[Clause, ...]`
     - If `terms` is `None`, use `ContractTerms()`.
     - Returns clauses 1–8 for every country, and clause 9 only when `country is Country.JP`.
     - `number` is 1..9, `title` is the name below, `text` is one plain sentence that **uses
       the numbers from `terms`** (f-strings), never hard-coded numbers:
       1. Scope — milestones, each with a "done when" checklist.
       2. Payment — each milestone is funded before work starts; paid when the client
          approves, or automatically after `auto_release_days` days without a review.
       3. Revisions — `revisions_per_milestone` revisions per milestone; more is new work
          with a new price.
       4. Communication — reply within `reply_within_working_days` working days; on long
          milestones, a progress check-in every `check_in_every_days` days.
       5. Deadlines — a due date for each milestone; extensions only through a new accepted
          version.
       6. Abandonment — no work and no reply `abandonment_grace_days` days after a due date
          counts as abandonment; the client may extend, replace the freelancer, or cancel and
          get the held money back.
       7. Handover — work from paid milestones belongs to the client; unpaid work is shared
          only if the freelancer agrees or an admin decides.
       8. Disputes — either side can open a dispute; the money freezes and an admin decides;
          both keep their legal rights outside FreelanceGuard.
       9. Required terms (Japan) — the deal states scope, fee, payment method and a payment
          date within `payment_due_max_days` days of receiving the work.

3. `backend/tests/unit/test_clauses.py` with these tests (`-> None`, one-line docstring each):
   - `test_default_terms_match_design_doc` (all six defaults: 3, 7, 2, 7, 3, 60)
   - `test_terms_reject_zero` (`ContractTerms(auto_release_days=0)` raises `ValueError`)
   - `test_terms_reject_bool` (`ContractTerms(revisions_per_milestone=True)` raises `ValueError`)
   - `test_india_has_eight_clauses` (numbers are 1..8, no `REQUIRED_TERMS_JP`)
   - `test_japan_has_nine_clauses` (last clause type is `REQUIRED_TERMS_JP`, and `"60"` is in
     its text)
   - `test_clause_text_uses_custom_terms` (with `ContractTerms(revisions_per_milestone=5)`,
     the revisions clause text contains `"5"`)
   - `test_clauses_are_immutable` (assigning to `.title` raises
     `dataclasses.FrozenInstanceError`)

**Rules:**
- Create only the three files above. Do not edit any other file.
- Standard library only. No new dependencies. No `print`.
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
- When done, list every file you created and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass, with 18 tests in total after M1-01 (1 smoke + 10 money + 7 clauses).
