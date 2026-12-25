# M3-09 — Clear message when the wallet has too little money

**Problem.** Funding a milestone without enough money shows "client_wallet would go below zero".
That is ledger language, not user language.

**Rule.** The ledger (`app/domain/ledger.py`) keeps its own technical message. The service that
funds a milestone gives the user a clear one. Status code (409) and error type stay the same.

## Files allowed

- `backend/app/services/milestones.py`
- `backend/tests/integration/test_gate1.py` (only the one assertion on the old text)
- `backend/tests/integration/test_wallet_currency.py` (only `test_inr_balance_cannot_fund_jpy_milestone`)

## Changes

1. In `perform_action`, `case Action.FUND`: wrap only the `post_transaction` call in
   `try / except InsufficientFundsError` and raise
   `InsufficientFundsError(f"Not enough {deal_row.currency.value} in your wallet. Add money first, then fund this milestone.")`
   `from None`. Do not touch release, refund or any other action: an empty escrow is a program
   error, not something the user can fix.
2. `test_gate1.py`: the assertion on "would go below zero" now expects the full new text with the
   currency of that deal, and `client_wallet` must not be in the text.
3. `test_wallet_currency.py`: add `match="Not enough JPY in your wallet"` to the `pytest.raises`.

No other test changes. No new dependency. No frontend change: the app already shows the API text.
