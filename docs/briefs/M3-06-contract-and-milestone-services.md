# Brief M3-06 — Contract versions, lock, and milestone actions (database services)

- **Milestone:** M3. Design doc: problem 7 (versions, lock, 7-day expiry), "The contract",
  "How it works". Decision D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M3-05 (uses `append_event`, `post_transaction`, `PaymentProvider`, seed ids).
- **Status:** done 2026-11-23

## Design (Opus, source of truth for this brief)

- Services take a `Session` and a `now: datetime` (timezone-aware UTC) so tests control time.
  They never commit. Every change writes an event with `append_event`.
- **Before lock**, the proposed contract lives in `deal_versions.content` (the output of
  `contract_content(deal)`). **At lock**, the service creates the `milestones` rows from the
  locked content. After lock, the milestones table is the live state.
- **Who is who:** the deal's `client_id` → `Actor.CLIENT`, `freelancer_id` →
  `Actor.FREELANCER`, any user with `is_admin` → `Actor.ADMIN`, anyone else →
  `AccessDenied("You are not part of this deal")`. No user (`None`) → `Actor.SYSTEM` (for the
  timers in M13).
- **Proposing:** client or freelancer, only while the deal is `draft`. The proposer accepts
  their own version automatically. Country and currency cannot change.
- **Accepting:** only the latest version; the caller must send the `content_hash` they read
  (so nobody accepts a version that changed under them); a version older than
  `PROPOSAL_EXPIRY_DAYS` (7) cannot be accepted. When both accept the same version, the deal
  locks.
- **Milestone actions:** the pure `next_status()` decides. The service only collects the facts
  (`MilestoneContext`), applies the money side effect, updates the row and writes the event.

  | Action | Money (ledger) | Row change |
  | --- | --- | --- |
  | fund | `fund(client → escrow)` | status |
  | submit | none | status, `has_submission = True` |
  | request_revision | none | status, `revisions_used += 1` |
  | approve, auto_release, resolve_pay | `release(escrow → freelancer)` | status |
  | resolve_refund, cancel_refund | `refund(escrow → client)` | status |
  | open_dispute, mark_ghosted, extend | none | status |

  When every milestone of the deal is `paid` or `refunded`, the deal becomes `completed`.
- **Lock order (prevents deadlocks):** every service function locks the **deal row first**
  (`with_for_update()`), then the milestone row, and only then calls `post_transaction`
  (which locks user rows, then milestone rows) and `append_event` (which locks the deal row
  again; a second lock in the same transaction is fine). Never call `post_transaction` before
  the deal row is locked. This includes `top_up`.
- **Errors** (the API maps them in M3-07): `LookupError` → 404, `AccessDenied` → 403,
  `ContractError`, `TransitionError`, `InsufficientFundsError` → 409 (conflict with the
  current state), domain `ValueError` → 422.

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Ruff, pytest, `alembic check` (no schema change) | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use SQLAlchemy 2.x; do not invent
functions.

**Read first and reuse (do not copy):** `app/db/models.py`, `app/db/seed.py`,
`app/services/events.py`, `app/services/ledger_service.py`, `app/services/payments.py`,
`app/domain/contract.py`, `app/domain/deal.py`, `app/domain/state_machine.py`,
`app/domain/ledger.py`, `app/domain/money.py`, `tests/conftest.py`.

[Supervisor: paste the Design section here.]

**Edit or create only these files:**

1. `backend/app/domain/contract.py` — add `def deal_from_content(content: Mapping[str, object]) -> Deal`:
   the exact inverse of `contract_content` (milestones in order, status `DRAFT`, dates from ISO
   strings, `ContractTerms(**terms)`). Change nothing else.
2. `backend/app/services/contracts.py`:
   - `class AccessDenied(PermissionError)`, `class ContractError(ValueError)`.
   - `def role_in_deal(session: Session, deal: DealRow, user_id: UUID | None) -> Actor`.
     (`DealRow` means the `Deal` model from `app/db/models.py`; import it with an alias so it
     does not clash with the domain `Deal`.)
   - `def create_deal(session, client_id: UUID, freelancer_id: UUID, deal: Deal, now: datetime) -> DealRow`:
     both users must exist (`LookupError("User not found")`); create the deal row and version 1
     (proposed by the client, client accepted at `now`). Events `deal_created` (title,
     client_id, freelancer_id as strings) and `version_proposed` (number, content_hash,
     proposed_by).
   - `def propose_version(session, deal_id: UUID, user_id: UUID, deal: Deal, now: datetime) -> DealVersion`
   - `def accept_version(session, deal_id: UUID, user_id: UUID, number: int, content_hash: str, now: datetime) -> DealVersion`
   - Lock the deal row (`with_for_update()`) at the start of `propose_version` and
     `accept_version`. Exact `ContractError` messages:
     - `"Deal is locked: the contract cannot change"`
     - `"Country and currency cannot change in a new version"`
     - `"Only the latest version can be accepted"`
     - `"This version changed: read it again before accepting"`
     - `"This proposal expired: propose a new version"`
     - `"Only the client or the freelancer can do this"` (an admin cannot propose or accept)
   - On lock: deal `status = locked`, `locked_version_id`, milestone rows from the content
     (`position` 1..n), events `version_accepted` and `contract_locked` (number, content_hash).
3. `backend/app/services/milestones.py`:
   - `def top_up(session, deal_id: UUID, user_id: UUID, amount: int, provider: PaymentProvider) -> UUID`:
     only the deal's client (`AccessDenied` otherwise); money in the deal's currency; event
     `wallet_topped_up` (amount, currency, ledger_transaction_id).
   - `def perform_action(session, deal_id: UUID, milestone_id: UUID, action: Action, user_id: UUID | None, now: datetime) -> MilestoneRow`:
     lock the deal and the milestone row; the milestone must belong to the deal
     (`LookupError("Milestone not found")`); build `MilestoneContext` (`contract_locked` =
     deal status is locked; `revisions_allowed` from the locked version's terms via
     `deal_from_content`); call `next_status`; apply the money side effect from the table with
     `post_transaction`; update the row; event `milestone_<action>` (milestone_id, position,
     from_status, to_status, and ledger_transaction_id when money moved); complete the deal
     when all milestones are final (event `deal_completed`).
4. `backend/tests/integration/test_services_contracts.py` (`-> None`, one-line docstring each).
   Use the seed ids, `now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)`, and a fake INR deal
   `"Brand kit for a cafe"` with two milestones: `"Logo design"` 1_500_000 and `"Menu card"`
   500_000 (due 2026-12-15 and 2026-12-22).
   - `test_create_deal_makes_version_one_accepted_by_client`
   - `test_freelancer_accept_locks_and_creates_milestones` (2 milestone rows, deal locked)
   - `test_accept_with_wrong_hash_is_refused`
   - `test_accept_old_version_is_refused` (freelancer proposes v2; client accepting v1 fails)
   - `test_expired_proposal_is_refused` (accept at `now + timedelta(days=8)`)
   - `test_stranger_gets_access_denied` (a new fake user `stranger@example.test`)
   - `test_admin_cannot_accept`
   - `test_cannot_propose_after_lock`
   - `test_cannot_change_currency_in_new_version`
   - `test_fund_needs_money` (`InsufficientFundsError`, milestone still draft)
   - `test_full_happy_path` (lock, top up 2_000_000, fund both, submit both, approve both:
     freelancer wallet 2_000_000, escrows 0, client wallet 0, deal `completed`, event chain verifies)
   - `test_revision_limit_from_terms` (3 revisions allowed, 4th `request_revision` raises
     `TransitionError` with `"new work"`)
   - `test_cancel_refund_after_ghosted` (fund, `mark_ghosted` as system (`user_id=None`),
     `cancel_refund` as client: client wallet gets the price back)
   - `test_deal_from_content_round_trip` (`deal_from_content(contract_content(d)) == d`)

**Rules:** edit or create only these four files. No new dependencies, no schema change, no
`.env`. `logging`, never `print`. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest` (116 + 14 = 130),
`uv run alembic check`.
