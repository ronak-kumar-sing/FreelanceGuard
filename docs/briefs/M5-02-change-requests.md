# Brief M5-02 — `change_requests` table and human decisions

- **Milestone:** M5. Design doc: problem 8 (scope creep), clause 3 (Revisions), table
  `change_requests` ("Requested change, AI label (revision or new work), decision"). Decision D8.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M5-01 (no shared files).
- **Status:** done 2026-11-23

## Design (Opus)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | uuid PK | |
| `deal_id` | FK deals | |
| `milestone_id` | FK milestones | |
| `requested_by_id` | FK users | |
| `text` | varchar(2000) | the requested change, as written |
| `status` | `ChangeRequestStatus` | `pending` (default), `accepted_revision`, `accepted_new_work`, `rejected` |
| `ai_label` | `ChangeLabel`, nullable | `revision`, `new_work` |
| `ai_reason` | varchar(500), nullable | |
| `ai_confidence` | int, nullable | check 0–100 |
| `ai_run_id` | FK ai_runs, nullable | |
| `decided_by_id` | FK users, nullable | |
| `decided_at` | timestamptz, nullable | |
| `created_at` | timestamptz, default now() | |

Checks: `ai_confidence` between 0 and 100 when not null; `decided_by_id` and `decided_at` are
both null or both set. Index on (`deal_id`, `created_at`).

Service `app/services/change_requests.py` (normal code; lock the deal row first, like M3-06):

- `create_change_request(session, deal_id, milestone_id, user_id, text, now) -> ChangeRequestRow`:
  only the client or the freelancer (`AccessDenied` otherwise); the deal is `locked`
  (`ContractError("Changes can be requested only on a locked contract")`); the milestone belongs
  to the deal (`LookupError("Milestone not found")`) and is not `paid` or `refunded`
  (`ContractError("This milestone is finished")`); `text.strip()` is 1–2000 chars
  (`ValueError`). Event `change_requested` (change_request_id, milestone_id).
- `record_ai_label(session, change_request_id, label, reason, confidence, ai_run_id) -> ChangeRequestRow`:
  only while `pending`. Event `change_labelled` (change_request_id, label, confidence).
- `decide_change_request(session, change_request_id, user_id, decision, now) -> ChangeRequestRow`:
  `decision` is one of `accepted_revision`, `accepted_new_work`, `rejected`. Only while
  `pending` (`ContractError("This change request is already decided")`). The decider must be
  the **other** side: not the requester, and client or freelancer of the deal
  (`AccessDenied("The other side decides this change request")`). For `accepted_revision`,
  call `perform_action(..., Action.REQUEST_REVISION, user_id=<the client>, now=now)` — the
  revision is counted against the milestone's limit, and the state machine's rules apply
  (for example the milestone must be `submitted`; over the limit → `TransitionError`, and the
  change request stays `pending`). Event `change_decided` (change_request_id, decision).
  `accepted_new_work` and `rejected` change only the change request (a paid amendment after
  lock is a later task, D8).

## Who does what

| Step | Who |
| --- | --- |
| Write models, enums, service, tests | Antigravity worker |
| `uv run alembic revision --autogenerate -m "m5 change_requests"`, review, downgrade/upgrade on test, upgrade both DBs | Supervisor |
| Ruff, pytest, `alembic check` | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. SQLAlchemy 2.x; do not invent functions.

**Read first and reuse (do not copy):** `app/db/models.py`, `app/db/base.py`,
`app/services/contracts.py` (`role_in_deal`, `AccessDenied`, `ContractError`),
`app/services/milestones.py` (`perform_action`), `app/services/events.py`,
`app/domain/state_machine.py`, `tests/conftest.py`, `tests/integration/test_services_contracts.py`
(how deals are created and locked in tests; pass `clarity_required=False`).

[Supervisor: paste the Design section here.]

**Edit or create only these files:**

1. `backend/app/domain/change_request.py` — `ChangeRequestStatus`, `ChangeLabel` (StrEnums with docstrings).
2. `backend/app/db/models.py` — add `ChangeRequestRow` (table `change_requests`) following the
   existing style (`str_enum`, naming convention, checks, index). Change nothing else.
3. `backend/app/services/change_requests.py` — the three functions from the design. No commit.
4. `backend/tests/integration/test_change_requests.py` (fake INR deal from the existing test
   helpers' style, locked, top-up, funded, submitted; seed users):
   - `test_client_requests_change` (pending, event written)
   - `test_stranger_cannot_request`
   - `test_cannot_request_on_unlocked_deal`, `test_cannot_request_on_paid_milestone`
   - `test_empty_text_rejected`
   - `test_record_ai_label`, `test_cannot_label_decided_request`
   - `test_freelancer_accepts_as_revision_counts_revision` (milestone `revision`,
     `revisions_used` 1, request `accepted_revision`)
   - `test_requester_cannot_decide`
   - `test_accept_new_work_does_not_touch_milestone`
   - `test_revision_over_limit_keeps_request_pending` (deal terms `revisions_per_milestone=1`,
     second accepted revision → `TransitionError`, the second request is still `pending`)
   - `test_cannot_decide_twice`
   - `test_confidence_check_in_db` (raw update to 150 → `IntegrityError` in `begin_nested`)

**Rules:** only these files. No new dependencies. Do not write the migration. No `.env`. Fake
data only. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m5 change_requests"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```
