# Brief M3-01 — Milestone state machine (pure logic)

- **Milestone:** M3. Design doc: "How it works", "The contract" (clauses 2, 3, 6, 8), "If the
  freelancer ghosts". Decision D6 (the transition table is the source of truth).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M3-02, M3-03 (no shared files).
- **Status:** done 2026-11-23

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to.

**Context:** a milestone moves through states. Only some moves are allowed, by some people.
This is exact business logic, so it is plain Python with no database and no AI. Read and
reuse `MilestoneStatus` from `backend/app/domain/deal.py`. Do not edit that file.

**Create only these two files:**

1. `backend/app/domain/state_machine.py`:
   - Module docstring (two simple sentences).
   - `class Actor(StrEnum)`: `CLIENT = "client"`, `FREELANCER = "freelancer"`,
     `ADMIN = "admin"`, `SYSTEM = "system"`.
   - `class Action(StrEnum)`: `FUND = "fund"`, `SUBMIT = "submit"`,
     `REQUEST_REVISION = "request_revision"`, `APPROVE = "approve"`,
     `AUTO_RELEASE = "auto_release"`, `OPEN_DISPUTE = "open_dispute"`,
     `RESOLVE_PAY = "resolve_pay"`, `RESOLVE_REFUND = "resolve_refund"`,
     `MARK_GHOSTED = "mark_ghosted"`, `EXTEND = "extend"`, `CANCEL_REFUND = "cancel_refund"`.
   - `@dataclass(frozen=True, slots=True) class Transition`: `from_states: frozenset[MilestoneStatus]`,
     `to_state: MilestoneStatus`, `actors: frozenset[Actor]`.
   - `TRANSITIONS: Final[Mapping[Action, Transition]]` — a `MappingProxyType` over a dict, with
     exactly these rows (S = `MilestoneStatus`, A = `Actor`):

     | Action | from_states | to_state | actors |
     | --- | --- | --- | --- |
     | FUND | DRAFT | FUNDED | CLIENT |
     | SUBMIT | FUNDED, REVISION | SUBMITTED | FREELANCER |
     | REQUEST_REVISION | SUBMITTED | REVISION | CLIENT |
     | APPROVE | SUBMITTED | PAID | CLIENT |
     | AUTO_RELEASE | SUBMITTED | PAID | SYSTEM |
     | OPEN_DISPUTE | FUNDED, SUBMITTED, REVISION, GHOSTED | DISPUTED | CLIENT, FREELANCER |
     | RESOLVE_PAY | DISPUTED | PAID | ADMIN |
     | RESOLVE_REFUND | DISPUTED | REFUNDED | ADMIN |
     | MARK_GHOSTED | FUNDED, REVISION | GHOSTED | SYSTEM |
     | EXTEND | GHOSTED | FUNDED | CLIENT |
     | CANCEL_REFUND | GHOSTED | REFUNDED | CLIENT |

   - `FINAL_STATES: Final = frozenset({MilestoneStatus.PAID, MilestoneStatus.REFUNDED})`.
   - `class TransitionError(ValueError)` with a docstring.
   - `@dataclass(frozen=True, slots=True) class MilestoneContext`: `status: MilestoneStatus`,
     `contract_locked: bool`, `revisions_used: int`, `revisions_allowed: int`,
     `has_submission: bool`. (The facts the rules need. The service fills them in later.)
   - `def next_status(context: MilestoneContext, action: Action, actor: Actor) -> MilestoneStatus`.
     Check in this order and raise `TransitionError` with exactly these messages:
     1. status in `FINAL_STATES` → `f"Milestone is {status}: no more changes allowed"`
     2. status not in the action's `from_states` → `f"Cannot {action} a milestone that is {status}"`
     3. actor not in the action's `actors` → `f"A {actor} cannot {action}"`
     4. FUND and not `contract_locked` → `"Cannot fund before both sides lock the contract"`
     5. REQUEST_REVISION and `revisions_used >= revisions_allowed` →
        `f"Revision limit reached ({revisions_allowed}): this is new work with a new price"`
     6. CANCEL_REFUND and `has_submission` →
        `"Work was submitted for this milestone: open a dispute instead"`
     Otherwise return the action's `to_state`. Use `str` values in messages (StrEnum does this).
   - `def allowed_actions(context: MilestoneContext, actor: Actor) -> list[Action]`: every action
     for which `next_status` would not raise, in `Action` order.
   - Docstrings on every class and function. Type hints everywhere. No `print`.

2. `backend/tests/unit/test_state_machine.py` (`-> None`, one-line docstring each). Use a helper
   `def ctx(status: MilestoneStatus, **changes: object) -> MilestoneContext` with defaults
   `contract_locked=True, revisions_used=0, revisions_allowed=3, has_submission=False`.
   - `test_happy_path_fund_submit_approve` (draft → funded → submitted → paid)
   - `test_revision_loop` (submitted → revision → submitted)
   - `test_fund_needs_locked_contract`
   - `test_freelancer_cannot_approve` (message `"A freelancer cannot approve"`)
   - `test_client_cannot_submit`
   - `test_revision_limit` (revisions_used=3 → message contains `"new work"`)
   - `test_paid_is_final` and `test_refunded_is_final`
   - `test_auto_release_only_by_system`
   - `test_dispute_from_funded_by_freelancer` and `test_admin_resolves_dispute_pay` and
     `test_admin_resolves_dispute_refund`
   - `test_ghosted_extend_returns_to_funded`
   - `test_cancel_refund_without_submission` (ghosted → refunded)
   - `test_cancel_refund_blocked_after_submission` (message contains `"open a dispute"`)
   - `test_ghosted_can_open_dispute`
   - `test_cannot_submit_from_draft`
   - `test_allowed_actions_for_client_on_submitted` (exactly
     `[Action.REQUEST_REVISION, Action.APPROVE, Action.OPEN_DISPUTE]`)
   - `test_every_status_appears_in_table` (every `MilestoneStatus` is a `from_state` or
     `to_state` of some row)

**Rules:** create only these two files. Standard library only. Ruff must pass
(`E, F, I, UP, B`, line length 100, sorted imports, double quotes). When done, list the files
and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. 19 new tests.
