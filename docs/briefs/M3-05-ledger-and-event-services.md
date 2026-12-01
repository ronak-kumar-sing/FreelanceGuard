# Brief M3-05 — Database services: seed users, event log, ledger, payment provider

- **Milestone:** M3. Design doc: problem 1 (`PaymentProvider`), "Tech stack" (Money), `events`
  and `ledger_entries` tables. Decision D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M3-04.
- **Status:** done 2026-11-23

## Design (Opus, source of truth for this brief)

- Services are plain functions that take a SQLAlchemy `Session`. They **never commit**: the
  caller (the API in M3-07, or a test) owns the transaction. They may `flush()`.
- **Event log:** one chain per deal. To stop two requests from writing event N at the same
  time, `append_event` first locks the deal row (`SELECT ... FOR UPDATE`). It reuses
  `compute_event_hash` and `GENESIS_HASH` from `app/domain/hashing.py`. It never builds hashes
  any other way.
- **Ledger:** to post a transaction, lock what it touches, read current balances with SQL
  `SUM`, check the result with the pure `apply()` from `app/domain/ledger.py` (it refuses
  negative balances), then insert one `ledger_transactions` row and its `ledger_postings`.
  Wallet balances are per user **across all deals**; escrow balances are per milestone.
  Locks: `SELECT ... FOR UPDATE` on the `users` rows of the wallet owners and the `milestones`
  rows of the escrows, always in a fixed order (sorted by id) to avoid deadlocks.
- **Payment provider:** `PaymentProvider` is a `Protocol` with one method,
  `top_up(session, deal_id, client_id, money) -> UUID` (the ledger transaction id).
  `SimulatedPaymentProvider` posts a `top_up` ledger transaction. A real provider can replace
  it later without changing the rest of the app (golden rule 2).
- **Seed users:** three fake users with fixed ids, so tests and the `X-User-Id` header can use
  them: client `00000000-0000-0000-0000-000000000001` (`client@example.test`, "Asha Client"),
  freelancer `...0002` (`freelancer@example.test`, "Kenji Freelancer"), admin `...0003`
  (`admin@example.test`, "Admin", `is_admin=True`). The seed is idempotent (safe to run twice).

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Ruff, pytest, `alembic check` (no schema change expected) | Supervisor |
| Run the seed once on the dev database: `uv run python -m app.db.seed` | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use SQLAlchemy 2.x (`select()`,
`Session.execute`, `with_for_update()`); do not invent functions.

**Read first and reuse (do not copy or edit):** `backend/app/db/models.py`,
`backend/app/db/session.py`, `backend/app/domain/hashing.py`, `backend/app/domain/ledger.py`,
`backend/app/domain/money.py`, `backend/tests/conftest.py` (fixture `db_session`).

[Supervisor: paste the Design section here.]

**Create only these files:**

1. `backend/app/db/seed.py`:
   - Constants `CLIENT_ID`, `FREELANCER_ID`, `ADMIN_ID` (`UUID`s from the design).
   - `def seed_users(session: Session) -> None`: insert the three users only if their id does
     not exist yet. No commit inside.
   - `def main() -> None`: open a session from `make_session_factory(make_engine(get_settings().database_url))`,
     call `seed_users`, commit, log one `logger.info` line. `if __name__ == "__main__": main()`.

2. `backend/app/services/events.py`:
   - `def append_event(session: Session, deal_id: UUID, event_type: str, payload: Mapping[str, object], actor_id: UUID | None) -> EventRow`:
     lock the deal row with `with_for_update()` (raise `LookupError("Deal not found")` if it
     is missing); find the last event of the deal (highest `seq`); new `seq` = last + 1 (or 1);
     `prev_hash` = last hash (or `GENESIS_HASH`); `hash` = `compute_event_hash(...)`; add the
     `EventRow`, `flush()`, return it.
   - `def load_chain(session: Session, deal_id: UUID) -> list[ChainEvent]`: all events of the
     deal ordered by `seq`, as `ChainEvent`s.
   - `def verify_deal_chain(session: Session, deal_id: UUID) -> None`: `verify_chain(load_chain(...))`.

3. `backend/app/services/ledger_service.py`:
   - `def account_balance(session: Session, account: AccountRef) -> int`: `SUM(amount)` of all
     postings for that exact account (match `account_kind`, `owner_id`, `milestone_id`,
     treating `None` as `IS NULL`), `0` if none.
   - `def post_transaction(session: Session, deal_id: UUID, transaction: LedgerTransaction) -> UUID`:
     lock the user and milestone rows the postings touch (sorted by id); read the current
     balance of each touched account; call the domain `apply()` on those balances (this raises
     `InsufficientFundsError` and nothing is written); insert the transaction row
     (`kind`, `currency`) and one posting row per posting; `flush()`; return the transaction id.
   - Docstrings say in simple words why each lock exists.

4. `backend/app/services/payments.py`:
   - `class PaymentProvider(Protocol)` with `top_up(self, session: Session, deal_id: UUID, client_id: UUID, money: Money) -> UUID`.
   - `class SimulatedPaymentProvider` that implements it with `post_transaction(session, deal_id, ledger.top_up(client_id, money))`.
     Class docstring: "Simulated money only. No real payment ever happens (golden rule 2)."

5. `backend/tests/integration/test_services_events_ledger.py` (`-> None`, one-line docstring
   each). A fixture `deal_id(db_session)` that calls `seed_users`, creates one `Deal` row
   (client → freelancer, title `"Brand kit for a cafe"`, IN, INR) and one `MilestoneRow`
   (position 1, `"Logo design"`, done_when `["3 logo options as PNG"]`, price 1_500_000,
   due `date(2026, 12, 15)`), flushes, and returns the deal id. Use fake data only.
   - `test_seed_is_idempotent` (run twice → exactly 3 users)
   - `test_first_event_uses_genesis_hash`
   - `test_three_events_form_a_valid_chain` (`verify_deal_chain` passes)
   - `test_tampered_event_is_detected` (change one stored payload with an `UPDATE`, then
     `db_session.expire_all()`; `verify_deal_chain` raises `ChainError` naming that event)
   - `test_append_event_unknown_deal` (`LookupError`)
   - `test_top_up_fund_release_balances` (top up via `SimulatedPaymentProvider`, then post
     `fund` and `release`: client wallet 0, escrow 0, freelancer wallet 1_500_000)
   - `test_fund_without_money_writes_nothing` (`InsufficientFundsError`; zero transaction
     rows for the deal afterwards)
   - `test_postings_balance_in_database` (after a few transactions, `SUM(amount)` over all
     postings of each transaction is 0, checked with SQL)
   - `test_release_twice_is_refused`

**Rules:** create only these five files. No new dependencies, no schema change, no `.env`.
`logging`, never `print`. Ruff must pass (`E, F, I, UP, B`, line length 100). When done, list
every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest          # 107 + 9 = 116
uv run alembic check   # no schema change
uv run python -m app.db.seed   # dev database, fake users only
```
