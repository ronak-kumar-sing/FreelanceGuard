# Brief M1-01 — Money and Currency

- **Milestone:** M1 Python refresh. Design doc: "Coding standards" in `CLAUDE.md` (money as
  integers) and "Tech stack", row "Money". Decision D4.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` in `backend/` | Supervisor |

No new dependencies. No shell step before the worker.

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to.

**Context:** FreelanceGuard holds money for freelance deals in India (INR) and Japan (JPY). The
money is simulated, but it must be exact. So money is always an `int` in the smallest unit:
paise for INR (100 paise = 1 rupee) and yen for JPY (yen has no smaller unit). Never use
`float` for money.

**Create or edit only these files:**

1. `backend/pyproject.toml` — change only the `description` line to:
   `description = "FreelanceGuard backend: chat deals to checkable contracts, with a simulated escrow ledger."`
2. `backend/app/domain/__init__.py` — a one-line docstring:
   `"""Domain types for FreelanceGuard. Plain Python: no web or database code."""`
3. `backend/app/domain/money.py` with:
   - A module docstring (one or two simple sentences).
   - `class Currency(StrEnum)` with `INR = "INR"` and `JPY = "JPY"`, and a property
     `minor_units -> int` that returns `2` for INR and `0` for JPY.
   - `@dataclass(frozen=True, slots=True) class Money` with fields `amount: int` and
     `currency: Currency`.
   - `__post_init__` that:
     - raises `TypeError("Money amount must be an int in the smallest unit (paise or yen)")`
       if `amount` is not an `int` **or** is a `bool` (check `type(amount) is not int`);
     - raises `TypeError("currency must be a Currency")` if `currency` is not a `Currency`;
     - raises `ValueError("Money amount cannot be negative")` if `amount < 0`.
   - `@classmethod zero(cls, currency: Currency) -> "Money"` that returns an amount of 0.
   - `__add__(self, other: "Money") -> "Money"`: return `NotImplemented` if `other` is not a
     `Money`; raise `ValueError("Cannot add INR and JPY")` (use the real currency codes, in the
     order self, other) if the currencies differ; otherwise return the sum.
   - For return types use `Self` from `typing` (Python 3.12 has it). Do not use
     `from __future__ import annotations`. Type hints everywhere. No `print`. No `float`.
4. `backend/tests/unit/test_money.py` with these pytest tests (one function each, `-> None`,
   one-line docstring each):
   - `test_money_stores_amount_and_currency`
   - `test_money_rejects_float` (`Money(10.5, Currency.INR)` raises `TypeError`)
   - `test_money_rejects_bool` (`Money(True, Currency.INR)` raises `TypeError`)
   - `test_money_rejects_negative` (raises `ValueError`)
   - `test_money_rejects_plain_string_currency` (`Money(100, "INR")` raises `TypeError`)
   - `test_zero` (`Money.zero(Currency.JPY)` equals `Money(0, Currency.JPY)`)
   - `test_add_same_currency` (`Money(150, INR) + Money(250, INR) == Money(400, INR)`)
   - `test_add_different_currency_raises` (use `pytest.raises(ValueError, match="INR and JPY")`)
   - `test_money_is_immutable` (assigning to `.amount` raises
     `dataclasses.FrozenInstanceError`)
   - `test_minor_units` (INR is 2, JPY is 0)

**Rules:**
- Do not edit any other file. Do not touch `CLAUDE.md`, `docs/`, `.gitignore`, `uv.lock`.
- Do not add dependencies. Standard library only (`dataclasses`, `enum`, `typing`).
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
- Use the test data in this brief only (fake data).
- When done, list every file you changed and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass, with 11 tests (1 smoke + 10 money).
