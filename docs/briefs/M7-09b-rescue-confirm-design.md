# Design M7-09b — Rescue confirm: a new deal and moving the held money (PROPOSAL)

- **Milestone:** M7 Part D. Design doc: "AI Rescue" steps 6–7 ("Both sides lock a new deal
  version. The money held for the unfinished milestone moves into the new deal", "The new
  freelancer gets the full Handover Pack"), clause 7, "Fair to the freelancer", "Refund only
  what was not earned". Golden rules 1, 2, 7.
- **Written by:** Claude (Opus), 2026-11-26.
- **Status:** **proposal: needs Jyoti's OK before any brief or code.** This touches the
  double-entry ledger and the milestone state machine.

## 1. Which milestones can move (a fairness rule, in code)

A milestone can move to the new freelancer only if it is **`ghosted`** and has **no submission**
(`has_submission` is false).

- **Why:** the design doc says that if the freelancer "sent any work for that milestone, a
  refund needs their agreement or an admin decision". Moving the money away is the same as a
  refund for them. So a milestone with unpaid submitted work **cannot** be rescued until a
  dispute (or the freelancer's agreement) settles it.
- **What changes in M7-08a:** `build_role` counts only movable milestones in `budget_left`. The
  others are listed as `"needs a dispute decision first"`. If no milestone is movable, the
  rescue can still match people, but confirming is blocked with a clear message.
- **Funded milestones past the grace period:** clause 6 is triggered but the milestone is not
  marked yet. At confirm time code marks them `ghosted` first (the existing `MARK_GHOSTED`
  action, actor `system`). Later the daily M13 job will do this.

## 2. The new states and the ledger change

| Change | Detail |
| --- | --- |
| **`MilestoneStatus.TRANSFERRED`** (new, final) | `ghosted` → `transferred`, actor `system`, action `TRANSFER_OUT`. It is final, so the old milestone can never be paid, refunded or moved again. |
| **`Action.FUND_BY_TRANSFER`** (new) | `draft` → `funded` on the **new** deal's milestone, actor `system`. The client is not charged twice. |
| **`TransactionKind.TRANSFER`** (new) | Two postings: `-amount` from the **old** milestone's escrow and `+amount` to the **new** milestone's escrow, in the same currency. It adds up to zero like every transaction, and it never touches a wallet. |
| **`milestones.ghosted_at`** (new column) | Set when `MARK_GHOSTED` runs. Trust facts (M7-07) count abandoned deals with `ghosted_at`, not with the current status. Otherwise a transfer would erase the record. |
| **`deals.rescued_from_deal_id`** (new column, nullable) | Links the new deal to the old one. |

**Migration:** the CHECK constraints for the milestone status, the action and the transaction
kind change. Alembic cannot detect that, so the migration is hand-written (as in M6-07c). It
also adds the two new columns.

## 3. The flow

1. **The client confirms** one `accepted` invite: `POST /deals/{id}/rescue/{rid}/confirm` with
   `{"invite_id"}`. Only the client, only while the rescue is `matched`.
2. In one transaction, code:
   - marks the clause-6 milestones `ghosted` (rule 1);
   - creates the **new deal** with the existing `create_deal`: the same client and currency,
     the new freelancer, one milestone per movable milestone (with the same title, `done_when`
     and price), due dates spread up to the rescue deadline, the old locked terms, and
     `rescued_from_deal_id` set;
   - sets the rescue status to `confirmed` (a new status), with `new_deal_id`;
   - withdraws the other invites;
   - writes events on **both** deals' chains.
3. **Both sides accept and lock** the new deal with the existing M3 flow (`accept_version`).
   Nothing moves before both have accepted. This is golden rule 1: the human clicks are the
   accept buttons.
4. **On the lock** (a hook in `accept_version`, only when `rescued_from_deal_id` is set), in
   the same transaction:
   - lock both deal rows **in id order** (to avoid deadlocks), then the milestone rows, using
     the existing lock helpers;
   - check that each old milestone is still `ghosted` with no submission and its escrow balance
     equals its price; otherwise stop with a clear error and move nothing;
   - post one `TRANSFER` per milestone;
   - set the old milestone to `transferred` and the new one to `funded`;
   - if every old milestone is now final, set the old deal to `completed` or `cancelled`.
5. **Handover:** the M7-05 Handover Pack draft gets `to_user_id` set to the new freelancer. **The
   client approves it** (the M7-03 click); only then the new freelancer can see the paid files.
   At approval, code checks that `to_user_id` is the freelancer of the rescue deal (this closes
   the M7-03 concern).

## 4. Checks (tests and a property test)

- The total money across both deals and all wallets is the same before and after.
- Every transaction adds up to zero, and no escrow goes below zero.
- A milestone cannot be moved twice. Run two locks at the same time: one moves, the other fails.
- A milestone with unpaid submitted work is never moved.
- The old freelancer's abandoned count is still 1 after the transfer.
- If the lock hook fails, nothing is half done: the whole transaction rolls back.
- The new freelancer sees the paid files only after the client's approval click.

## 5. Questions for Jyoti

1. Is rule 1 right: **no rescue for milestones with unpaid submitted work until a dispute
   settles them**? (It is the fair choice and matches the design doc.)
2. When the new deal is cancelled before locking, should the rescue go back to `matched`, so the
   client can confirm someone else? (Opus suggests yes.)
