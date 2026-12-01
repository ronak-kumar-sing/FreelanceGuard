# Brief M3-02 — Double-entry ledger rules (pure logic)

- **Milestone:** M3. Design doc: "Tech stack" (Money: double-entry ledger), problem 1, `ledger_entries`
  table. Decision D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M3-01, M3-03 (no shared files).
- **Status:** done 2026-11-23

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to.

**Context:** FreelanceGuard simulates escrow with a double-entry ledger, like real accounting. Every
money move is one transaction with two or more postings. A posting adds a signed amount to one
account. The amounts of a transaction always add up to zero, so money is never created or lost.
Amounts are `int` in the smallest unit (paise or yen). Read and reuse `Currency` and `Money`
from `backend/app/domain/money.py`. Do not edit that file.

Accounts:
- `world`: money outside FreelanceGuard. Only it may go below zero (a simulated top-up takes money
  from the world).
- `client_wallet` and `freelancer_wallet`: one per user (`owner_id`).
- `escrow`: one per milestone (`milestone_id`).

**Create only these two files:**

1. `backend/app/domain/ledger.py`:
   - Module docstring (two or three simple sentences, including "Postings in one transaction
     always add up to zero").
   - `class AccountKind(StrEnum)`: `WORLD = "world"`, `CLIENT_WALLET = "client_wallet"`,
     `ESCROW = "escrow"`, `FREELANCER_WALLET = "freelancer_wallet"`.
   - `class TransactionKind(StrEnum)`: `TOP_UP = "top_up"`, `FUND = "fund"`,
     `RELEASE = "release"`, `REFUND = "refund"`.
   - `class LedgerError(ValueError)` and `class InsufficientFundsError(LedgerError)`, with docstrings.
   - `@dataclass(frozen=True, slots=True) class AccountRef`: `kind: AccountKind`,
     `owner_id: UUID | None = None`, `milestone_id: UUID | None = None`. `__post_init__` raises
     `LedgerError`:
     - WORLD with any id → `"The world account has no owner or milestone"`
     - CLIENT_WALLET / FREELANCER_WALLET without `owner_id`, or with `milestone_id` →
       `f"A {kind} needs an owner_id and no milestone_id"`
     - ESCROW without `milestone_id`, or with `owner_id` →
       `"An escrow account needs a milestone_id and no owner_id"`
   - `WORLD: Final = AccountRef(AccountKind.WORLD)`.
   - `@dataclass(frozen=True, slots=True) class Posting`: `account: AccountRef`, `amount: int`,
     `currency: Currency`. `__post_init__` raises `LedgerError` if `type(amount) is not int` or
     `amount == 0` (`"A posting amount must be a non-zero int"`).
   - `@dataclass(frozen=True, slots=True) class LedgerTransaction`: `kind: TransactionKind`,
     `postings: tuple[Posting, ...]`. `__post_init__` raises `LedgerError`:
     - fewer than 2 postings → `"A transaction needs at least two postings"`
     - more than one currency → `"All postings in a transaction must use one currency"`
     - sum of amounts not 0 → `f"Postings must add up to zero, not {total}"`
     Property `currency -> Currency` (the postings' currency).
   - Four builder functions. Each takes a `Money` (so the amount is already checked to be a
     non-negative int), raises `LedgerError("Amount must be more than zero")` if
     `money.amount == 0`, and returns a transaction with exactly two postings: first the account
     money leaves (negative), then the account it enters (positive).
     - `top_up(client_id: UUID, money: Money)`: WORLD → client wallet. Kind TOP_UP.
     - `fund(client_id: UUID, milestone_id: UUID, money: Money)`: client wallet → escrow. FUND.
     - `release(milestone_id: UUID, freelancer_id: UUID, money: Money)`: escrow → freelancer wallet. RELEASE.
     - `refund(milestone_id: UUID, client_id: UUID, money: Money)`: escrow → client wallet. REFUND.
   - `def apply(balances: Mapping[AccountRef, int], transaction: LedgerTransaction) -> dict[AccountRef, int]`:
     returns a **new** dict (never changes the input). For each posting, add the amount. If any
     account other than WORLD would end below zero, raise
     `InsufficientFundsError(f"{account.kind} would go below zero")` and change nothing.
     Balances are per account only (all accounts of one deal use the deal's currency).
   - `def replay(transactions: Iterable[LedgerTransaction]) -> dict[AccountRef, int]`: starts
     from `{}` and `apply`s each transaction in order.
   - Docstrings on every class and function. Type hints everywhere. No `print`, no `float`.

2. `backend/tests/unit/test_ledger.py` (`-> None`, one-line docstring each). Fake ids: three
   fixed `UUID`s made with `UUID(int=1)`, `UUID(int=2)`, `UUID(int=3)` for client, freelancer and
   milestone. Fake money: `Money(1_500_000, Currency.INR)` (₹15,000).
   - `test_world_account_has_no_ids`, `test_wallet_needs_owner`, `test_escrow_needs_milestone`
   - `test_posting_rejects_zero` and `test_posting_rejects_float`
   - `test_transaction_must_balance` (postings `+100` and `-50` raise, message contains `"50"`)
   - `test_transaction_needs_two_postings`
   - `test_transaction_one_currency`
   - `test_builders_balance` (all four builders: postings add up to 0, first posting negative)
   - `test_builder_rejects_zero_amount`
   - `test_full_deal_flow` (replay top_up, fund, release: client wallet 0, escrow 0, freelancer
     wallet 1_500_000, world -1_500_000, and the sum of all balances is 0)
   - `test_refund_flow` (top_up, fund, refund: client wallet back to 1_500_000, escrow 0)
   - `test_cannot_fund_without_money` (fund with no top_up raises `InsufficientFundsError`)
   - `test_cannot_release_twice` (top_up, fund, release, release → second release raises)
   - `test_apply_does_not_change_input` (the dict passed in is unchanged after `apply`, also
     when it raises)

**Rules:** create only these two files. Standard library only. Ruff must pass
(`E, F, I, UP, B`, line length 100, sorted imports, double quotes). When done, list the files
and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. 15 new tests.
