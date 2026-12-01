# Brief M7-09a — AI Rescue part 4: invites and the private brief

- **Milestone:** M7 Part D. Design doc: "AI Rescue" steps 4–5 ("Nothing is sent without that
  click", "The client's name, contact details and files stay hidden until the freelancer
  accepts"), table `rescue_invites`, evals row "private details leaked in briefs (must be 0)".
  Golden rule 1. Threat model LLM02.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M7-08 (matched rescue requests), M7-05 (Handover Pack privacy code).
- **Runs before:** M7-09b (confirm and move the money), which gets its own design and approval.
- **Status:** done 2026-11-26 (no follow-ups; migration 4b630fe8d5d4)

## Why

The client chose candidates; now the chosen freelancers must get a **private brief** that lets
them decide, without learning who the client is. **No money moves in this slice.** No AI call
either: the brief is built by code, reusing the privacy code from M7-05. If a Handover Pack
summary already exists, its lines are included, because they already passed the privacy check.

## Design (Opus)

### Table `rescue_invites` (`app/db/models.py`; enum `InviteStatus` in `app/domain/rescue.py`)

| Column | Type and rule |
| --- | --- |
| `id` | uuid PK |
| `rescue_id` | FK rescue_requests |
| `deal_id` | FK deals |
| `freelancer_id` | FK users |
| `rank` | int 1–5: the candidate's rank in the match |
| `status` | `InviteStatus`: `invited`, `accepted`, `declined`, `expired`, `withdrawn`; default `invited` |
| `brief` | jsonb |
| `expires_at` | timestamptz |
| `answered_at` | timestamptz, nullable |
| `created_at` | timestamptz |

- Unique (`rescue_id`, `freelancer_id`).
- Check: `answered_at` is not null exactly when the status is `accepted` or `declined`.
- Index (`freelancer_id`, `status`).

### The private brief (`build_private_brief(session, rescue) -> dict`, code only)

```json
{"skills": [...], "milestones": [{"position", "title", "done_when", "status"}],
 "budget_left": 0, "currency": "JPY", "deadline": "2026-12-20",
 "delivered": {"paid_milestones": n, "files_after_confirm": n},
 "summary": ["..."],
 "note": "The client's name, contact details and files are shared only after you accept and the client confirms."}
```

- **`milestones`:** taken from `rescue.role["milestones"]`. These were already pseudonymised
  and redacted in M7-08a.
  - Before adding them, **remove every line that `scan_injection` flags**. This was the
  M7-08a concern: the stored role kept an injection line, and the brief goes to a stranger.
  - `status`: code maps each milestone's real status to `"not started"`, `"started"` or
    `"delivered, not paid"`.
- **`delivered`:** from `build_handover_facts`. `paid_milestones` is the number of paid
  milestones. `files_after_confirm` is the number of `files_shared` (paid work only, clause 7).
  **No file names.**
- **`summary`:** the `summary` text lines of the newest `handover_pack` `ai_documents` row for
  the deal, if one exists and `summary_available` is true. Otherwise `[]`.
- **Not included:** the deal title, any user name, email or id, the old freelancer's track
  record, and the client's identity.
- **Privacy check:** before storing, run `assert_no_private_details(brief, names=...)` with
  the `name_parts` of the **client** and the **previous freelancer**. If it fails, raise and
  store nothing. The error text is fixed, as in M7-05.

### Service (`app/services/rescue_invites.py`)

```python
INVITE_DAYS: Final = 3
MAX_INVITES: Final = 3

def create_invites(session, deal_id, rescue_id, *, user_id, ranks: list[int], now) -> list[RescueInviteRow]
def list_my_invites(session, *, user_id, now) -> list[RescueInviteRow]
def answer_invite(session, invite_id, *, user_id, accept: bool, now) -> RescueInviteRow
def withdraw_invite(session, deal_id, invite_id, *, user_id, now) -> RescueInviteRow
def list_rescue_invites(session, deal_id, rescue_id, *, user_id, now) -> list[RescueInviteRow]
```

**`create_invites`** (the client's click):
- Only the deal's **client**. The rescue must be `matched`.
- `ranks`: 1–3 unique numbers, each the rank of a stored candidate.
- At most **3** invites per rescue in total that are not `declined`, `expired` or `withdrawn`.
- Re-check each candidate **at invite time**:
  - their profile still exists and has `open_to_rescue=true`;
  - they are not the deal's client or freelancer;
  - they have not already been invited to this rescue.
  Otherwise `ContractError` with a clear message, and **no invite is created** (all or nothing).
- Build the brief once and store a copy in each invite. `expires_at = now + 3 days`.
- Event `rescue_invited` with `{"rescue_id", "invites": n}`. No user ids.

**`list_my_invites`** (the freelancer):
- Only invites where `freelancer_id == user_id`, newest first.
- Before returning, set any `invited` invite whose `expires_at <= now` to `expired`.

**`answer_invite`** (the freelancer):
- Only the invited freelancer. Another user gets `LookupError("Invite not found")`.
- The invite must be `invited` and not expired. Otherwise
  `ContractError("This invite can no longer be answered")`.
- Sets the status to `accepted` or `declined`, and `answered_at`.
- Event `rescue_invite_answered` on the deal's chain, with `{"invite_id", "accepted": bool}`
  and the freelancer as the actor.
- **Accepting does not change the deal or move money.** The client confirms in M7-09b.

**`withdraw_invite`:** only the client, only while the status is `invited`. Sets `withdrawn`.

**`list_rescue_invites`** (the client) shows, for each invite: `rank`, `status`, the
candidate's `headline` and `skills` (from the rescue's candidates), and `answered_at`. It shows
the freelancer's `display_name` **only after they accept**.

### Reveal after accepting

In `list_my_invites`, an `accepted` invite also gets
`"revealed": {"deal_title": ..., "client_display_name": ...}`. Files stay hidden until M7-09b.

### API (`app/api/rescue_invites.py`, register in `app/main.py`)

- `POST /deals/{deal_id}/rescue/{rescue_id}/invites`, body `{"ranks": [1, 3]}` → 201, a list.
- `GET /deals/{deal_id}/rescue/{rescue_id}/invites` → the client's view.
- `POST /deals/{deal_id}/rescue/invites/{invite_id}/withdraw` → 200.
- `GET /me/rescue-invites` → the freelancer's view.
- `POST /me/rescue-invites/{invite_id}/accept` and `.../decline` → 200.

## Prompt for the worker (send exactly this, with the Why and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. Pydantic v2, SQLAlchemy 2.x. No new dependencies. No AI calls. Do not write
the migration.

**Read first and reuse (do not copy):**
- Rescue code: `app/domain/rescue.py`, `app/services/rescue.py`, `app/services/rescue_match.py`.
- Privacy and handover: `app/services/handover.py` (`build_handover_facts`, `name_parts`,
  `assert_no_private_details`), `app/domain/injection.py`.
- Other services: `app/services/profiles.py`, `app/services/contracts.py`, `app/services/events.py`.
- Models, schemas and API: `app/db/models.py`, `app/api/rescue.py`, `app/api/profiles.py`
  (the `/me` style), `app/main.py`, `app/schemas/api.py`.
- Tests: `tests/integration/conftest.py`, `tests/integration/test_rescue_match.py`.

[Supervisor: paste "Why" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/domain/rescue.py`: add `InviteStatus`. Nothing else changes.
2. `backend/app/db/models.py`: add `RescueInviteRow`. Nothing else changes.
3. `backend/app/services/rescue_invites.py` (new).
4. `backend/app/api/rescue_invites.py` (new). In `backend/app/main.py`, register the router only.
5. `backend/app/schemas/api.py`: add `InviteRanksIn`, `RescueInviteOut`, `MyRescueInviteOut`.
6. Tests (fake data only). Set up a matched rescue with candidates by calling
   `find_candidates`/`rank` with `FakeEmbeddingClient`, or by writing the `candidates` JSON
   directly; use real `freelancer_profiles` rows.
   - `backend/tests/integration/test_rescue_invites.py`:
     - `test_client_invites_two_candidates` (2 invites, a brief stored, the event has no user ids);
     - `test_brief_has_no_private_details` (no client or old freelancer name part, no email,
       no deal title, no file names, and no injection line in the stored brief);
     - `test_brief_includes_handover_summary_when_available`;
     - `test_invite_rechecks_open_to_rescue` (the profile turned off after the match →
       `ContractError`, and no invites at all);
     - `test_max_three_invites`;
     - `test_cannot_invite_same_person_twice`;
     - `test_only_client_can_invite`;
     - `test_rescue_must_be_matched`;
     - `test_freelancer_sees_only_own_invites`;
     - `test_accept_reveals_deal_and_client`;
     - `test_decline_is_final`;
     - `test_expired_invite_cannot_be_answered`;
     - `test_other_user_cannot_answer` (`LookupError`);
     - `test_withdraw`;
     - `test_client_sees_name_only_after_accept`;
     - `test_accept_moves_no_money` (the ledger balances, the milestone statuses and the
       deal's freelancer are unchanged).
   - `backend/tests/integration/test_rescue_invites_api.py`:
     - invite 201;
     - the freelancer list 200;
     - accept 200;
     - decline 200;
     - a stranger answering → 404;
     - the old freelancer inviting → 403.

**Rules:** only these files. No `.env`. Never log briefs, names, titles or emails. No `print` in
app code. Ruff must pass (lines at most 100 characters). When done, list every file and one
line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 rescue invites"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Review the migration:
- the unique (`rescue_id`, `freelancer_id`) constraint;
- the `answered_at` check;
- the enum CHECK;
- no checkpoint tables.

**Leak eval (scratchpad, rolled back on `freelanceguard_test`):**
1. Seed the 50 profiles.
2. Build the 3 M7-08 fake deals, using fake client and freelancer names. Add a business name
   in the deal title and an email in a milestone title.
3. Run `start_rescue`, then `run_match`, then `create_invites` for the top 2.

For every stored brief, report:
- any name part, email, deal-title word (3+ letters, excluding common words), file name, or
  injection phrase. **There must be 0.**
- one example brief, in full.
