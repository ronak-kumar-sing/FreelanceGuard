# Brief M7-09b2 — Rescue confirm part 2: new deal, money moves at the lock, handover share

- **Milestone:** M7 Part D (last slice of M7). Design: `docs/briefs/M7-09b-rescue-confirm-design.md`
  (approved 2026-11-26). Golden rules 1, 2 and 7. CLAUDE.md: "Every ledger transaction must
  balance to zero."
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M7-09b1 (`TRANSFER`, `transferred`, `ghosted_at`, movable rule).
- **Status:** done 2026-11-26 (1 follow-up: lock order, fresh rows, checks before posting)

## Why

This is the step where the held money for the abandoned work moves to the replacement
freelancer's new deal. **Money moves only after both humans accept and lock the new deal.**
The move is one balanced ledger transaction per milestone, inside the same database
transaction as the lock, so it either fully happens or not at all.

## Design (Opus)

### 1. Confirm (`confirm_rescue`, in `app/services/rescue_confirm.py`)

`confirm_rescue(session, deal_id, rescue_id, *, user_id, invite_id, now) -> RescueRequestRow`

1. Lock the old deal row (`with_for_update()`), then the rescue row.
2. **Checks:**
   - only the old deal's **client**;
   - the rescue is `matched`;
   - the invite belongs to this rescue and is `accepted`;
   - the invited freelancer's profile is still `open_to_rescue`;
   - no milestone of the old deal is `disputed`;
   - `role["movable_count"] >= 1` after re-running `build_role`.

   Otherwise `ContractError` with a clear message, for example
   `"Nothing can move yet: unpaid submitted work needs a dispute decision first"`.
3. Re-run `build_role` and take the **movable** milestones. Any of them that is `funded` (clause
   6 triggered) is first moved to `ghosted` with `perform_action(..., Action.MARK_GHOSTED,
   actor system)`. This also sets `ghosted_at`.
4. **Create the new deal** with `create_deal(session, client_id, new_freelancer_id, deal, now, clarity_required=False)`:
   - one milestone per movable milestone, in position order, with the same `title`,
     `done_when` and `price`;
   - due dates: spread evenly between today + 7 days and `role["deadline"]`, the last one on
     the deadline;
   - the same country, currency and **locked terms**;
   - the title `"Rescue: " + old deal title`.

   Clarity is not required, because these goals already passed it on the old deal.
5. Set `new_deal.rescued_from_deal_id = old deal id`, `rescue.status = confirmed` and
   `rescue.new_deal_id`. Store `role["transfer_plan"] = [{"old_milestone_id", "new_position", "amount"}]`.
6. Withdraw every other `invited` invite of this rescue.
7. Write events:
   - on the **old** chain: `rescue_confirmed` with `{"rescue_id", "new_deal_id"}`;
   - on the **new** chain: `rescue_deal_created` with `{"rescue_id", "from_deal_id"}`.

   No names in the events.

**No money moves at confirm.** The new deal is a normal draft: the new freelancer must accept
it through the normal M3 flow.

### 2. The transfer at the lock (`transfer_on_lock`, called from `accept_version`)

In `app/services/contracts.py`, right after the new milestone rows are created on lock, and
**only** if `deal_row.rescued_from_deal_id` is set, call
`transfer_on_lock(session, new_deal_row, now)` from `app/services/rescue_confirm.py`:

1. Find the rescue with `new_deal_id == new_deal.id` and status `confirmed`. If there is none,
   raise `ContractError`. The whole lock then rolls back: **it is never half done.**
2. **Lock order:** both deal rows by id in ascending order, then every old and new milestone row
   by id in ascending order. All locks use `with_for_update()`.
3. For each item of `transfer_plan`, check that:
   - the old milestone is still `ghosted` and `has_submission` is false;
   - the old escrow balance (`account_balance` of `ESCROW(old)`) equals the amount;
   - the new milestone at `new_position` is `draft` and its price equals the amount.

   If any check fails, raise `ContractError("The held money changed; the rescue cannot complete")`.
4. For each item:
   - `post_transaction(session, new_deal_id, ledger.transfer(old_id, new_id, money))`;
   - set the old milestone to `transferred` (through the `TRANSFER_OUT` transition rules) and
     the new one to `funded` (`FUND_BY_TRANSFER`);
   - write events: `milestone_transfer_out` on the old chain and `milestone_fund_by_transfer`
     on the new chain, each with the ledger transaction id.
5. If every old milestone is now final (`paid`, `refunded` or `transferred`), set the old deal
   to `cancelled` if none is `paid`, else `completed`. Write the event `deal_closed_by_rescue`.
6. Set the rescue status to `closed`.

**A second lock attempt cannot move money twice:** the rows are locked, and the status check
fails the second time.

### 3. A cancelled new deal (`on_rescue_deal_cancelled`)

If the new deal is cancelled **before** it locks:
- the rescue goes back to `matched`, and `new_deal_id` is cleared;
- the confirmed invite becomes `withdrawn`, so the client can invite or confirm someone else;
- nothing moved, so nothing needs undoing.

There is no deal-cancel endpoint yet. Expose this as a service function, with a test that sets
the deal status to `cancelled` and calls it.

### 4. Sharing the Handover Pack

- At confirm, find the newest pending `handover_pack` draft of the old deal (from M7-05) and
  set its content's `to_user_id` to the new freelancer. If there is no draft, create the
  Handover Pack first with `create_handover_pack`. If the AI fails, that still works, because
  it falls back without the summary.
- In `approve_draft` (`app/services/agent_drafts.py`), for `handover_pack`: `to_user_id` must be
  set, and must be the freelancer of a deal whose `rescued_from_deal_id` is this deal.
  Otherwise `ContractError("This Handover Pack has no valid recipient")`. This closes the
  M7-03 concern.
- `GET /deals/{new_deal_id}/handover` (new freelancer and client only) returns the shared
  pack's `agreed`, `files_shared`, `links_shared` and `summary`, **only if** a
  `handover_pack_shared` event exists for it with `to_user_id` = the new freelancer.
  Otherwise 404. `files_withheld` is never shown.

### 5. API (`app/api/rescue.py`)

- `POST /deals/{deal_id}/rescue/{rescue_id}/confirm`, body `{"invite_id"}` → 200 `RescueRequestOut`
  (with `new_deal_id`).
- `GET /deals/{new_deal_id}/handover` → 200 or 404.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. No schema change, no migration (M7-09b1 added everything).

**Read first:**
- Rescue code: `docs/briefs/M7-09b-rescue-confirm-design.md`, `app/services/rescue.py`,
  `app/services/rescue_invites.py`, `app/services/rescue_match.py`.
- Contracts and money: `app/services/contracts.py` (`create_deal`, `accept_version`),
  `app/services/milestones.py` (`perform_action`), `app/services/ledger_service.py`
  (`post_transaction`, `account_balance`), `app/domain/ledger.py`, `app/domain/state_machine.py`.
- Drafts and handover: `app/services/agent_drafts.py`, `app/ai/features/handover_pack.py`.
- Models and API: `app/db/models.py`, `app/api/rescue.py`.
- Tests: `tests/integration/conftest.py`, `tests/integration/test_rescue_invites.py`,
  `tests/integration/test_payments*.py` or the M3 ledger tests.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/services/rescue_confirm.py` (new): `confirm_rescue`, `transfer_on_lock`,
   `on_rescue_deal_cancelled`, `get_shared_handover`.
2. `backend/app/services/contracts.py`: the one call to `transfer_on_lock` in `accept_version`, nothing else.
3. `backend/app/services/agent_drafts.py`: the `handover_pack` recipient check only.
4. `backend/app/api/rescue.py`: the two endpoints. `backend/app/schemas/api.py`: `RescueConfirmIn`,
   `SharedHandoverOut`, and `new_deal_id` in `RescueRequestOut`.
5. Tests (fake data only; add, do not delete or weaken any test):
   - `backend/tests/integration/test_rescue_confirm.py`. Set up an old locked deal with 3
     milestones: M1 `paid`, M2 `ghosted` with no submission, M3 `funded` and past its grace
     period with no submission. Add a matched rescue, an accepted invite and seeded profiles.
     Tests:
     - `test_confirm_creates_new_deal_and_moves_no_money` (the new deal has 2 milestones, the ledger is unchanged, M3 is now `ghosted` with `ghosted_at` set);
     - `test_money_moves_only_at_lock` (the new freelancer accepts → 2 `transfer` transactions; the old escrows are 0, the new escrows equal the prices, the old milestones are `transferred`, the new ones are `funded`);
     - `test_total_money_conserved` (the sum of all account balances, wallets and escrows, is the same before and after, and every transaction sums to 0);
     - `test_client_not_charged_twice` (the client's wallet balance is unchanged by the lock);
     - `test_old_deal_closed_and_rescue_closed`;
     - `test_cannot_transfer_twice` (calling `transfer_on_lock` again → `ContractError`, and no new transactions);
     - `test_changed_escrow_blocks_transfer` (refund the old milestone first → the lock fails and **rolls back**; the new deal stays unlocked);
     - `test_submitted_unpaid_work_blocks_confirm`;
     - `test_dispute_blocks_confirm`;
     - `test_only_client_confirms`;
     - `test_invite_must_be_accepted`;
     - `test_other_invites_withdrawn`;
     - `test_cancelled_new_deal_returns_rescue_to_matched`;
     - `test_old_freelancer_still_counted_abandoned` (`trust_facts` → `deals_abandoned` 1);
     - `test_handover_recipient_required` (approving a pack with no `to_user_id` → error);
     - `test_new_freelancer_sees_files_only_after_approval` (`GET` handover → 404 before the client approves, 200 after, and no `files_withheld`).
   - `backend/tests/integration/test_rescue_confirm_api.py`:
     - confirm 200 with `new_deal_id`;
     - a freelancer confirming → 403;
     - handover 404 then 200.
   - Existing `agent_drafts` tests that approve a `handover_pack` with `to_user_id: None`
     change on purpose. Give them a valid recipient setup, or assert the new error. Keep
     their other assertions, and mark each change with `# M7-09b2 recipient rule`.

**Rules:** only these files. No `.env`. Never log names, titles or amounts with names. No `print`
in app code. Ruff must pass (lines at most 100 characters). When done, list every file and one
line each, and **every existing test you changed and why**.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`.

Also:
- save the test names before the worker runs and compare after: none removed;
- show every existing assertion that changed;
- grep the app code: `ledger.transfer(` may only be called in `rescue_confirm.py`.

**Live end-to-end (scratchpad, rolled back on `freelanceguard_test`)**, using the real services and
APIs where they exist:
1. A fake client and a fake freelancer; fund 3 milestones; approve M1; the freelancer goes
   silent; M2 is ghosted and M3 is past its grace period.
2. `start_rescue`, then `run_match` (the 50 seeded profiles, real embeddings), then invite the
   top 1.
3. The candidate accepts; the client confirms; the new freelancer accepts the new deal.
4. The client approves the Handover Pack, and the new freelancer `GET`s it.

Print the balances of every account before and after, the transactions, every milestone's
status, the old freelancer's `trust_facts`, and a privacy scan of the handover output. Report
whether **the total is conserved** and whether **every transaction sums to 0**.
