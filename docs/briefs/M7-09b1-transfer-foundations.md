# Brief M7-09b1 — Rescue confirm part 1: new states, the TRANSFER ledger kind, fair records

- **Milestone:** M7 Part D. Design: `docs/briefs/M7-09b-rescue-confirm-design.md`, **approved
  by Jyoti on 2026-11-26**, including rule 1 (only ghosted milestones with no submission can
  move) and "a cancelled new deal sends the rescue back to `matched`".
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs before:** M7-09b2 (the confirm flow, the lock hook, the Handover Pack share).
- **Status:** done 2026-11-26 (no follow-ups; migration 60eb8a169c9d; supervisor added a ghosted_at backfill)

## Why

Before money can move between two deals, the domain needs three new pieces:
- a final milestone state;
- a ledger transaction kind;
- a record of ghosting that a transfer cannot erase.

This slice adds them, plus the fairness rule in the role budget. **No money moves in this slice.**

## Design (Opus)

### 1. Domain (pure code)

- **`MilestoneStatus.TRANSFERRED = "transferred"`**, in `app/domain/deal.py`.
- **`Action.TRANSFER_OUT`** and **`Action.FUND_BY_TRANSFER`**, in `app/domain/state_machine.py`:
  - `TRANSFER_OUT`: from `ghosted` to `transferred`. Actor `SYSTEM` only. It needs a locked
    contract, and `has_submission` must be false: if it is true, raise
    `TransitionError("Work was submitted for this milestone: it needs a dispute decision before it can move")`.
  - `FUND_BY_TRANSFER`: from `draft` to `funded`. Actor `SYSTEM` only. It needs a locked contract.
  - **`transferred` is final:** no action leaves it.
  - `allowed_actions` must never offer these two actions to a client, a freelancer or an admin.
- **`TransactionKind.TRANSFER = "transfer"`** and
  `transfer(from_milestone_id, to_milestone_id, money) -> LedgerTransaction` in
  `app/domain/ledger.py`:
  - posting 1: `-amount` on `ESCROW(from)`; posting 2: `+amount` on `ESCROW(to)`;
  - the amount must be more than 0, and `from != to` (otherwise `LedgerError`);
  - it never touches a wallet, so the client is not charged twice.
- **`RescueStatus.CONFIRMED = "confirmed"`**, in `app/domain/rescue.py`.

### 2. Database columns (`app/db/models.py`)

- `MilestoneRow.ghosted_at`: timestamptz, nullable.
- `Deal.rescued_from_deal_id`: uuid, FK deals, nullable.
- `RescueRequestRow.new_deal_id`: uuid, FK deals, nullable.

### 3. Recording ghosting (`app/services/milestones.py`)

When `perform_action` runs `MARK_GHOSTED`, set `milestone_row.ghosted_at = now`. Nothing else in
that function changes.

### 4. Fair trust facts (`app/services/profiles.py`, `trust_facts`)

`deals_abandoned` = the number of distinct deals (where the user is the freelancer) with at least
one milestone where `ghosted_at IS NOT NULL` **and** `status != 'paid'`.

- A milestone that was ghosted and later moved to a new freelancer (`transferred`) **still
  counts**. Before, a transfer would have erased the record.
- A ghosted milestone whose dispute was decided for the freelancer ends `paid`, so it does not
  count. The design doc says: "It is not counted if a dispute is decided in the freelancer's favour."

### 5. Rule 1 in the role (`app/services/rescue.py`, `build_role`)

A milestone is **movable** when either of these holds:
- its status is `ghosted` and `has_submission` is false;
- its status is `funded`, `has_submission` is false, and `detect_abandonment` gives facts for it
  (code will mark it `ghosted` at confirm time, in M7-09b2).

Then:
- **Every** unfinished milestone in `role["milestones"]` gets `"movable": bool`. A milestone
  that is not movable gets `"blocked_reason"`:
  - `"Work was submitted but not paid: it needs a dispute decision first"`, if it has a submission;
  - `"Not abandoned"`, otherwise.
- `budget_left` = the sum of the prices of the **movable** milestones only.
- `role["movable_count"]` = the number of movable milestones.
- **The private brief** (`build_private_brief` in `app/services/rescue_invites.py`) lists only
  the movable milestones, because those are the work the new freelancer would take on.
- `start_rescue` still works when `movable_count` is 0, so the client can see why. M7-09b2
  will block confirming in that case.

### 6. Migration (the supervisor writes the CHECK parts by hand)

Autogenerate adds the 3 columns and 2 FKs. Then add, by hand:
- **Upgrade:** drop and recreate these CHECKs with the new value added:
  - `ck_milestones_status` + `transferred`;
  - `ck_ledger_transactions_kind` + `transfer`;
  - `ck_rescue_requests_rescue_status` + `confirmed`.
- **Downgrade:** **refuse** (raise) if any row uses a new value: a `transferred` milestone, a
  `transfer` transaction or a `confirmed` rescue. Money rows must never be deleted by a
  downgrade. Otherwise restore the old CHECKs and drop the columns.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. No new dependencies. Do not write the migration.

**Read first:**
- Domain: `app/domain/deal.py`, `app/domain/state_machine.py`, `app/domain/ledger.py`, `app/domain/rescue.py`.
- Models and services: `app/db/models.py`, `app/services/milestones.py`, `app/services/profiles.py`,
  `app/services/rescue.py`, `app/services/rescue_invites.py`, `app/services/breach.py`.
- Tests: `tests/unit/test_state_machine*.py`, `tests/unit/test_ledger*.py` (if present),
  `tests/integration/test_profiles.py`, `tests/integration/test_rescue_role.py`,
  `tests/integration/test_rescue_invites.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit only these files:**

1. `backend/app/domain/deal.py`, `backend/app/domain/state_machine.py`, `backend/app/domain/ledger.py`,
   `backend/app/domain/rescue.py`: the domain changes above.
2. `backend/app/db/models.py`: the 3 columns only.
3. `backend/app/services/milestones.py`: `ghosted_at` only.
4. `backend/app/services/profiles.py`: the `deals_abandoned` rule only.
5. `backend/app/services/rescue.py` (`build_role`) and `backend/app/services/rescue_invites.py`
   (`build_private_brief`): rule 1 only.
6. Tests (add; do not delete or weaken any test):
   - `backend/tests/unit/test_transfer_rules.py`:
     - `TRANSFER_OUT` from `ghosted` with no submission → `transferred`;
     - with a submission → `TransitionError` with the message above;
     - from any other status → error;
     - by a client, freelancer or admin → error;
     - `FUND_BY_TRANSFER` `draft` → `funded` only for the system;
     - `transferred` has no allowed actions for anyone;
     - `transfer()` adds up to zero, never touches a wallet, and rejects a 0 amount and
       `from == to`;
     - `replay` of fund, then transfer, gives a balance of 0 on the old escrow and the price
       on the new one.
   - `backend/tests/integration/test_ghosted_at.py`: `MARK_GHOSTED` sets `ghosted_at`.
   - `backend/tests/integration/test_profiles.py`: add
     - `test_transferred_milestone_still_counts_as_abandoned`;
     - `test_ghosted_then_paid_after_dispute_not_counted`.
   - `backend/tests/integration/test_rescue_role.py`: add
     - `test_submitted_unpaid_milestone_not_movable` (it is in the role with `movable` false
       and the blocked reason, and it is not in `budget_left`);
     - `test_abandoned_funded_milestone_is_movable`;
     - `test_zero_movable_still_starts`.
     - Existing tests whose expected `budget_left` included a submitted, unpaid milestone
       change on purpose (rule 1). Update **only** that number, and add a comment `# rule 1 (M7-09b1)`.
   - `backend/tests/integration/test_rescue_invites.py`: add `test_brief_lists_only_movable_milestones`.

**Rules:** only these files. No `.env`. No `print` in app code. Ruff must pass (lines at most
100 characters). When done, list every file and one line each, and list **every existing test
you changed and why**.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 transfer foundations"   # then add the CHECK ops by hand
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Also:
- on `freelanceguard_test`, insert a fake `transfer` ledger transaction inside a transaction, try
  `alembic downgrade -1`, and show that it **refuses**; then roll back;
- compare the test function list before and after: no test may be removed;
- show every existing test whose assertion changed, with the reason.
