# M3-08 — One wallet balance per currency (bug fix)

**Problem.** `account_balance` in `app/services/ledger_service.py` adds all postings of an account
and ignores the currency. A user with an INR deal and a JPY deal gets paise + yen in one number.
Two effects: (1) the app shows a wrong wallet total; (2) `post_transaction` checks "enough money?"
with that number, so leftover rupees can pay for a yen milestone.

**Rule.** INR and JPY are never added together. A person has one balance per currency.

**No migration.** Every row in `ledger_transactions` already has `currency`. Postings join to it.

## Files allowed

- `backend/app/services/ledger_service.py`
- `backend/app/schemas/api.py` (only `BalancesOut.from_deal`)
- `backend/app/services/rescue_confirm.py` (only the `account_balance` call)
- `backend/app/domain/ledger.py` (only `replay`)
- `backend/tests/unit/test_ledger.py` (add tests only)
- new `backend/tests/integration/test_wallet_currency.py`
- existing tests that call `account_balance`: only add the new argument, change nothing else:
  `test_rescue_confirm.py`, `test_services_contracts.py`, `test_services_events_ledger.py`
- `apps/mobile/src/app/deals/[id].tsx` (only the one sentence under the wallets)

## Changes

1. `account_balance(session, account, currency: Currency) -> int`. `currency` is **required**, with
   no default, so nobody can forget it. Join `LedgerTransactionRow` on `transaction_id` and filter
   on `LedgerTransactionRow.currency == currency`. Update the docstring.
2. `post_transaction`: pass `transaction.currency`. Keep the locks and their order as they are.
3. `BalancesOut.from_deal`: pass `deal.currency` to all three calls.
4. `rescue_confirm.py`: pass `old_deal_row.currency`.
5. `replay` in the domain ledger also has no currency in its result. If the transactions use more
   than one currency, raise `LedgerError("Replay one currency at a time")`.
6. App sentence: "A wallet covers all of a person's {balances.currency} deals."

## Tests

In `test_wallet_currency.py` (use the real services and the existing fixtures and seeded users):

1. Client tops up on an INR deal and on a JPY deal. `account_balance` gives each amount alone.
2. **The money bug:** the client tops up only the INR deal, with a number bigger than the price of
   the JPY milestone, then tries to fund the JPY milestone. Expect `InsufficientFundsError` (or the
   service error that wraps it), milestone status still `draft`, and escrow 0.
3. After topping up the JPY deal too, funding works, and the INR wallet has not changed.
4. The freelancer is paid in both currencies; each balance is right.
5. `GET /deals/{id}/balances` on each deal shows only that deal's currency for the viewer.

In `test_ledger.py`: `replay` with INR and JPY transactions raises `LedgerError`.

Tests 1, 2, 4 and 5 must fail on the old code. Do not delete or weaken any existing test.
