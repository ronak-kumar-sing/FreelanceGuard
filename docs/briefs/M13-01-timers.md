# Brief M13-01 — The 7-day auto-release and the ghost protocol timers

- **Milestone:** M13 (the timer half: "Daily scheduled job for the 7-day timer and ghost
  protocol"). Design doc: "Each milestone is funded before work starts. If the client does not
  review within 7 days, the payment is released automatically"; "The 7-day timer runs from a free
  daily GitHub Actions schedule and is also checked whenever someone opens a deal"; ghost
  protocol: "reminders, a 3-day grace period, then the client extends, finds a replacement with AI
  Rescue, cancels with a refund, or opens a dispute". Golden rule 1 ("or the agreed 7-day timer").
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Status:** ready to run

## Design (Opus) — normal code only, no AI

### 1. `backend/app/services/timers.py` (new)

```python
@dataclass(frozen=True)
class TimerReport:
    auto_released: list[UUID]   # milestone ids
    ghosted: list[UUID]

def run_timers(session: Session, *, now: datetime, deal_id: UUID | None = None) -> TimerReport
```

- **Auto-release:**
  - **Which milestones:** every `submitted` milestone of a **locked** deal (only `deal_id` when
    given) whose **latest submission** was created at least `terms.auto_release_days` days ago.
    Use the locked version's terms (`deal_from_content`), the same way `breach.py` does.
  - **The action:** `perform_action(..., Action.AUTO_RELEASE, None, now)`, the system actor. The
    ledger and event log come from the existing action code.
- **Ghosting:** every `funded` or `revision` milestone where
  `detect_abandonment(session, deal_id, milestone_id, now)` returns facts →
  `perform_action(..., Action.MARK_GHOSTED, None, now)`.
- Each milestone is handled in its own savepoint (`session.begin_nested()`). One failure is
  logged with only the milestone id and the error type, and the rest continue.
- Lock the milestone rows `FOR UPDATE` in a fixed order (deal id, then milestone id), as the rescue
  code does, so two runs at once cannot double-release. A milestone that is no longer
  `submitted` (or `funded`/`revision`) after the lock is skipped.
- Logs one line with the counts.

### 2. Checked when a deal is opened (`backend/app/api/deals.py`)

`GET /deals/{deal_id}` calls `run_timers(session, now=now, deal_id=deal_id)` **before** loading
the deal, so a sleeping free server still applies due timers when someone looks. Use the
injected `Now`. Errors must not break the GET: log them and continue.

### 3. CLI for the scheduled job: `python -m app.services.timers`

It runs `run_timers` for every deal with `now = datetime.now(UTC)`, commits, and logs the counts
(`logging.basicConfig` in `__main__` only). It refuses nothing by environment: it is normal
contract logic.

### 4. Tests (`backend/tests/integration/test_timers.py`, new)

Build deals with the existing services and back-dated events (copy the approach of
`app/services/demo_seed.py` and `tests/integration/test_demo_seed.py`).
- **Auto-release:**
  - a submitted milestone 8 days after submission is paid by the system: the freelancer wallet
    goes up, the escrow is 0, the event actor is the system, and the chain verifies;
  - at 6 days, nothing happens;
  - a milestone in `revision`, or with a newer submission round, uses the latest round's time.
- **Ghosting:**
  - the abandoned milestone from the demo seed becomes `ghosted` and `ghosted_at` is set;
  - a milestone with recent freelancer activity stays `funded`.
- **Safety:**
  - running twice changes nothing the second time;
  - `deal_id` limits the run to one deal;
  - `GET /deals/{id}` applies a due auto-release (fake-mode client fixture with a fixed `now`).
- Every existing test still passes, unchanged.

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 FastAPI backend in `backend/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** Read only files inside the workspace. No new dependencies. No
migration. All data is fake. This is exact business logic: no AI calls.

**Read first:** `backend/app/services/milestones.py` (`perform_action`),
`backend/app/domain/state_machine.py`, `backend/app/services/breach.py` (`detect_abandonment`),
`backend/app/services/rescue_confirm.py` (row locking order), `backend/app/services/demo_seed.py`,
`backend/app/api/deals.py`, `backend/app/db/models.py`, `backend/tests/integration/test_demo_seed.py`,
`backend/tests/integration/conftest.py`.

[Supervisor: paste "Design" here.]

**Edit or create only:** `backend/app/services/timers.py`, `backend/app/api/deals.py` (the GET
only), `backend/tests/integration/test_timers.py`. When done, list every file and one line each.

---

## Acceptance checks (supervisor)

Run in `backend/`:
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`;
- the test-name comparison;
- `uv run python -m app.services.timers` on the dev database. Report the counts. The demo seed's
  abandoned deals will be ghosted, which is the intended behaviour.

Do not restart the running API. Do not commit.
