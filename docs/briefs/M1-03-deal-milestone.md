# Brief M1-03 — Deal and Milestone

- **Milestone:** M1 Python refresh. Design doc: "Architecture and data" (`deals`,
  `milestones`) and "The contract". Decision D4.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M1-01 and M1-02 (uses `Money`, `Currency`, `Country`, `ContractTerms`,
  `default_clauses`).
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

**Context:** a FreelanceGuard deal is a contract between a client and a freelancer. It has one
currency, follows one country's rules, and is split into milestones. Each milestone has a
goal, a "done when" checklist that a stranger could check with yes or no, a price and a due
date. Read these existing files first and reuse them, do not copy their code:
`backend/app/domain/money.py`, `backend/app/domain/country.py`,
`backend/app/domain/clauses.py`.

**Edit or create only these files:**

1. `backend/app/domain/money.py` — one small fix only: change the return type of `__add__`
   from `Self` to `"Money"` (it builds a `Money`, not `type(self)`). If `Self` is then used
   only by `zero`, keep the import. Change nothing else.

2. `backend/app/domain/deal.py`:
   - Module docstring (one or two simple sentences).
   - `class MilestoneStatus(StrEnum)`, exactly these members in this order:
     `DRAFT = "draft"`, `FUNDED = "funded"`, `SUBMITTED = "submitted"`,
     `REVISION = "revision"`, `PAID = "paid"`, `DISPUTED = "disputed"`,
     `GHOSTED = "ghosted"`, `REFUNDED = "refunded"`.
     Add a class docstring: "Where a milestone is. Allowed moves between states are
     decided in M3 (state machine)."
   - `@dataclass(frozen=True, slots=True) class Milestone` with fields:
     `title: str`, `done_when: tuple[str, ...]`, `price: Money`, `due_date: date`,
     `status: MilestoneStatus = MilestoneStatus.DRAFT`.
     `__post_init__` raises `ValueError` with these messages:
     - `"Milestone title cannot be empty"` if `title.strip()` is empty;
     - `"Milestone needs at least one 'done when' item"` if `done_when` is empty;
     - `"'done when' items cannot be empty"` if any item's `.strip()` is empty;
     - `"Milestone price must be more than zero"` if `price.amount == 0`;
     - `"due_date must be a date, not a datetime"` if `type(due_date) is not date`
       (a `datetime` is a subclass of `date`, so use `type(...) is`).
   - `@dataclass(frozen=True, slots=True) class Deal` with fields:
     `title: str`, `country: Country`, `currency: Currency`,
     `milestones: tuple[Milestone, ...]`,
     `terms: ContractTerms = field(default_factory=ContractTerms)`.
     `__post_init__` raises `ValueError`:
     - `"Deal title cannot be empty"` if `title.strip()` is empty;
     - `"Deal needs at least one milestone"` if `milestones` is empty;
     - `f"Milestone '{m.title}' is in {m.price.currency}, but the deal is in {self.currency}"`
       for the first milestone whose price currency differs from the deal currency.
   - `def total_price(self) -> Money` on `Deal`: the sum of all milestone prices, starting
     from `Money.zero(self.currency)`. Use a loop or `sum(..., start=...)`.
   - `def clauses(self) -> tuple[Clause, ...]` on `Deal`: returns
     `default_clauses(self.country, self.terms)`.
   - Short docstrings on both classes and both methods. Type hints everywhere. No `print`.

3. `backend/tests/unit/test_deal.py`. Use this fake data in a helper
   `def make_milestone(**changes: object) -> Milestone` that builds a valid milestone and
   applies `changes` with `dataclasses.replace` **only for the fields given** (or build it
   with keyword defaults; your choice, keep it simple):
   - title `"Logo design"`, done_when `("3 logo options as PNG", "Final logo as SVG")`,
     price `Money(1_500_000, Currency.INR)` (₹15,000), due_date `date(2026, 12, 15)`.

   Tests (`-> None`, one-line docstring each):
   - `test_milestone_defaults_to_draft`
   - `test_milestone_status_has_eight_states`
   - `test_milestone_rejects_empty_title` (title `"   "`)
   - `test_milestone_needs_done_when_item` (done_when `()`)
   - `test_milestone_rejects_blank_done_when_item` (done_when `("PNG files", " ")`)
   - `test_milestone_rejects_zero_price`
   - `test_milestone_rejects_datetime_due_date` (`datetime(2026, 12, 15, 10, 0)`)
   - `test_deal_total_price` (two INR milestones: 1_500_000 + 500_000 = `Money(2_000_000, INR)`)
   - `test_deal_needs_a_milestone`
   - `test_deal_rejects_mixed_currency` (an INR deal with one JPY milestone `Money(30_000, JPY)`;
     use `pytest.raises(ValueError, match="JPY")`)
   - `test_japan_deal_has_nine_clauses` (a JPY deal, country JP: `len(deal.clauses()) == 9`)
   - `test_deal_uses_custom_terms_in_clauses` (an IN deal with
     `ContractTerms(revisions_per_milestone=5)`: the revisions clause text contains `"5"`)

   Note: `dataclasses.replace` runs `__post_init__` again, so invalid values raise there.
   Wrap the call that should fail inside `pytest.raises`.

**Rules:**
- Edit or create only the three files above. Do not edit any other file.
- Standard library only. No new dependencies.
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
- When done, list every file you changed and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass, with 30 tests in total (18 before + 12 deal tests).
