# Brief M3-07 — API on the database, fake-user header, and the Gate 1 test

- **Milestone:** M3, ends with **Gate 1**: "a contract can be created, locked, funded and paid
  in the fake ledger, all by API, with tests passing. No AI yet." Decisions D5, D6.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M3-06.
- **Status:** done 2026-11-23

## Design (Opus, source of truth for this brief)

- **The in-memory store from M2 is replaced** by Postgres (as planned in D5). Delete
  `app/services/deal_repository.py`. The M2 API tests in `tests/integration/test_deals_api.py`
  are **rewritten** for the new API (not deleted): the same cases still exist (404 for an
  unknown deal, 422 for a bad id, a float price or a blank title, 9 clauses for a Japan deal).
- **Database session per request:** a dependency `get_db` takes a session from
  `app.state.session_factory`, yields it, commits if the endpoint succeeded, and rolls back
  if it raised. Services never commit; this is the only commit in the API.
- **Fake login until M10:** every `/deals` endpoint needs the header `X-User-Id: <uuid>`.
  Missing, not a UUID, or not a known user → **401** `"Send X-User-Id (fake login until M10)"`.
- **Clock:** a dependency `get_now()` returns `datetime.now(UTC)`. Tests override it.
- **Errors → status codes** (exception handlers in `main.py`; FastAPI picks the most specific
  class): `LookupError` → 404, `AccessDenied` → 403, `ContractError`, `TransitionError`,
  `LedgerError` (incl. `InsufficientFundsError`) → 409, any other `ValueError` → 422.
  The response body is `{"detail": "<message>"}`.
- **Endpoints** (all under `/deals`, all check `role_in_deal`; admins may read):

  | Method and path | Who | Body | Returns |
  | --- | --- | --- | --- |
  | `POST /deals` | caller becomes the client | `CreateDealIn` = `DealIn` + `freelancer_id` | 201 `DealDetailOut` |
  | `GET /deals` | caller | | deals where the caller is client or freelancer |
  | `GET /deals/{id}` | member or admin | | `DealDetailOut` |
  | `GET /deals/{id}/clauses` | member or admin | | clauses of the latest version |
  | `POST /deals/{id}/versions` | client or freelancer | `DealIn` | 201 `VersionOut` |
  | `POST /deals/{id}/versions/{number}/accept` | client or freelancer | `{"content_hash": str}` | `DealDetailOut` |
  | `POST /deals/{id}/top-up` | client | `{"amount": PriceInt}` | `BalancesOut` |
  | `POST /deals/{id}/milestones/{milestone_id}/actions` | per state machine | `{"action": Action}` | `DealDetailOut` |
  | `GET /deals/{id}/balances` | member or admin | | `BalancesOut` |
  | `GET /deals/{id}/events` | member or admin | | list of `EventOut` |
  | `GET /deals/{id}/events/verify` | member or admin | | `{"valid": true}` or 409 with the `ChainError` message |

  System-only actions (`auto_release`, `mark_ghosted`) sent through the API fail with 409,
  because a person is never `Actor.SYSTEM`. (The daily timer job calls the service directly in M13.)
- **Response shapes** (in `app/schemas/api.py`):
  - `VersionOut`: `number`, `content_hash`, `content` (dict), `proposed_by_id`, `proposed_at`,
    `client_accepted_at`, `freelancer_accepted_at`.
  - `MilestoneStateOut`: `id`, `position`, `title`, `price`, `due_date`, `status`,
    `revisions_used`, `has_submission`.
  - `DealDetailOut`: `id`, `title`, `country`, `currency`, `status`, `client_id`,
    `freelancer_id`, `latest_version` (`VersionOut`), `locked_version_number` (int or null),
    `milestones` (list of `MilestoneStateOut`, empty before lock), `total_price` (int, from the
    latest version content).
  - `BalancesOut`: `currency`, `client_wallet`, `freelancer_wallet`, `escrow` (dict
    milestone id → amount), all ints.
  - `EventOut`: `seq`, `event_type`, `payload`, `actor_id`, `prev_hash`, `hash`, `created_at`.

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Ruff, pytest, `alembic check` (no schema change), live server smoke test | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use the installed FastAPI, Pydantic v2
and SQLAlchemy 2.x APIs only; do not invent functions.

**Read first and reuse (do not copy):** `app/main.py`, `app/config.py`, `app/api/deals.py`,
`app/schemas/deal.py`, `app/db/*`, `app/services/*`, `app/domain/*`, `tests/conftest.py`,
`tests/integration/test_deals_api.py`, `tests/integration/test_services_contracts.py`.

[Supervisor: paste the Design section here.]

**Edit, create or delete only these files:**

1. `backend/app/api/deps.py` (new): `get_db`, `get_now`, `current_user_id` (reads the header
   with `Header(alias="X-User-Id", default=None)`; returns the `UUID`), and type aliases
   `DbSession = Annotated[Session, Depends(get_db)]`, `Now = ...`, `CurrentUserId = ...`.
2. `backend/app/schemas/api.py` (new): `CreateDealIn`, `AcceptIn`, `TopUpIn`, `ActionIn`,
   and the response models from the design, each with a `from_...` classmethod where it helps.
   Reuse `DealIn` and `PriceInt` from `app/schemas/deal.py`.
3. `backend/app/api/deals.py` (rewrite): the endpoints in the design table. Endpoints are thin:
   check access, call one service function, build the response. No business rules here.
4. `backend/app/main.py` (edit): `create_app(settings: Settings | None = None, session_factory: sessionmaker[Session] | None = None)`;
   when `session_factory` is `None`, build it from `settings.database_url` with
   `make_engine` and `make_session_factory`; store it on `app.state.session_factory`; register
   the exception handlers from the design; keep `/health` and logging. Remove the in-memory
   repository.
5. `backend/app/services/deal_repository.py` — **delete** this file.
6. `backend/tests/integration/conftest.py` (new): a fixture `client(db_session)` that builds
   `create_app(Settings(_env_file=None, app_env="test"), session_factory=...)` and overrides
   `get_db` to yield the test `db_session` (then `db_session.commit()` on success, which only
   releases the savepoint), and overrides `get_now` with a fixed
   `datetime(2026, 12, 1, 9, 0, tzinfo=UTC)`. It calls `seed_users(db_session)` first.
   Helpers: `as_user(user_id) -> dict[str, str]` returning the header.
7. `backend/tests/integration/test_deals_api.py` (rewrite for the new API; `-> None` and a
   docstring on each test): `test_create_deal_returns_201`, `test_unknown_deal_returns_404`,
   `test_invalid_id_returns_422`, `test_float_price_returns_422`,
   `test_blank_title_returns_422_with_message`, `test_japan_deal_has_nine_clauses`,
   `test_missing_user_header_returns_401`, `test_unknown_user_returns_401`,
   `test_stranger_gets_403` (a new fake user), `test_list_deals_only_mine`.
8. `backend/tests/integration/test_gate1.py` (new) — **the Gate 1 test**, one test
   `test_gate1_full_deal_by_api`, with fake data: a Japan deal `"Website for a ramen shop"`,
   JPY, milestones `"Design mockups"` 80_000 and `"Built website"` 120_000, due 2026-12-15 and
   2026-12-29. Every step through HTTP only:
   1. client creates the deal → 201, status `draft`, version 1 accepted by the client only;
   2. freelancer reads the deal and accepts version 1 with its `content_hash` → status `locked`,
      2 milestones in `draft`;
   3. client tops up 200_000 → client wallet 200_000;
   4. client funds both milestones → escrows 80_000 and 120_000, client wallet 0;
   5. the freelancer tries to approve → 409;
   6. freelancer submits both, client approves both → freelancer wallet 200_000, both escrows
      0, client wallet 0, deal status `completed`;
   7. `GET /deals/{id}/events/verify` → `{"valid": true}`, and the event list has `seq` 1..n
      with no gaps.
   Plus `test_gate1_cannot_fund_before_lock` and `test_gate1_cannot_overspend` (top up 50_000,
   funding the 80_000 milestone → 409).

9. `backend/app/services/contracts.py` — two small fixes found in the M3-06 review, nothing else:
   - `create_deal`: if `client_id == freelancer_id`, raise
     `ContractError("Client and freelancer must be different users")` before any insert.
   - `accept_version`: if the caller's acceptance timestamp is already set on that version,
     raise `ContractError("You already accepted this version")`.
10. `backend/tests/integration/test_services_contracts.py` — add three tests, change nothing
    else: `test_same_user_cannot_be_both_sides`, `test_cannot_accept_twice`, and
    `test_custom_revision_limit_is_used` (terms `revisions_per_milestone=1`: the second
    `request_revision` raises `TransitionError` with `"(1)"`).

**Rules:** only these files. No new dependencies, no schema change, no `.env`. `logging`,
never `print`. Ruff must pass. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Then a live smoke test on the dev database (fake seed users): start
`uv run uvicorn app.main:app --port 8765`, create a deal as the client with curl, accept it as
the freelancer, call `/deals/{id}/events/verify`, stop the server, check port 8765 is free.
