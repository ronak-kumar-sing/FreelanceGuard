# Brief M10-02 — Email verification with a local outbox (no real email, ₹0)

- **Milestone:** M10 Auth and security. Golden rule 3: "No ID documents. Email verification only."
  Golden rule 4 (₹0: no email service). Decisions D18, D25, D26 (below).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M10-01b. **Status:** ready to run

## D26 (Claude records it)

Email verification works end to end, but no email is really sent: every message is written to an
`email_outbox` table. Outside production the app shows the user's own outbox ("Demo inbox"), so
the verify link can be clicked in a demo. A real email provider can be added later behind the same
outbox. An unverified user can log in and look around, but cannot create a deal or accept a
contract.

## Design (Opus)

### 1. Table (`backend/app/db/models.py`)

`EmailOutboxRow` (`email_outbox`) with these columns:
- `id` (UUID);
- `user_id` (FK to users, indexed);
- `to_email` (`varchar(320)`);
- `kind` (`varchar(40)`, e.g. `"verify_email"`);
- `subject` (`varchar(200)`);
- `body` (`text`);
- `created_at` (timestamptz, server default now).

The supervisor generates the migration.

### 2. Verification token (`backend/app/services/email_verification.py`, new)

- `create_verify_token(user_id, settings, now) -> str`: HS256 JWT with `sub`, `iat`, `exp` (now + 24
  h), `jti`, `typ: "email_verify"`, and `iss: "freelanceguard"`. Use the same secret as access
  tokens; reuse the helper in `services/auth.py` that picks it.
- `verify_email_token(session, token, settings) -> User`: decode it (require `exp`, `iat`, `sub`
  and `jti`, and `typ == "email_verify"`), load the user, set `email_verified = True`, and append no
  event (users have no deal). Any error raises `AuthError("This link is not valid any more")`.
- `queue_verification_email(session, user, settings, now, app_url)`: writes one outbox row.
  - subject: "Verify your FreelanceGuard email";
  - body: the plain text "Open this link to verify your email: {app_url}/verify-email?token={token}",
    plus "It expires in 24 hours.";
  - log only the outbox row id.
- Setting: `app_url: str = "http://localhost:8081"` (the web app; used only in email links), plus
  an `.env.example` line.

### 3. Endpoints (`backend/app/api/auth.py`)

- Signup also calls `queue_verification_email`.
- `POST /auth/verify-email` with `{token}` → 200 `UserOut`. No login is needed: the token is the
  proof.
- `POST /auth/resend-verification` (logged in) → 204. If the user is already verified, also 204
  and nothing is queued.
- `GET /auth/outbox` (logged in) → the current user's last 20 outbox rows, newest first
  (`{id, subject, body, created_at}`). **Only when `app_env != "prod"`**; otherwise 404.

### 4. Enforcement (`backend/app/api/deps.py` plus the two endpoints)

- A dependency `VerifiedUserId`: like `CurrentUserId`, but 403 `"Verify your email first"` when
  the user's `email_verified` is false. **Only in `auth_mode == "jwt"`**: fake mode is a
  test-only login without real accounts, so it skips the check. This keeps every existing test
  unchanged.
- Use it on `POST /deals` (create a deal) and `POST /deals/{id}/versions/{n}/accept`, and nowhere
  else.
- Seeded users: `seed_users` (`seed.py`) must set `email_verified=True` when it creates the 3 demo
  users **and** on existing rows (they were created unverified, as `rescue_seed.py` already does
  for its users). After the change, the supervisor reruns `python -m app.db.seed` on the dev DB.

### 4b. `UserOut` includes `is_admin` (small fix found in M10-01c)

`UserOut` (`backend/app/schemas/api.py`) adds `is_admin: bool`, filled from the user row. The app
already reads it to label admins.

### 5. Tests (`backend/tests/integration/test_email_verification.py`, new)

- signup → 1 outbox row with a link;
- verify with that token → `email_verified` true;
- an expired token, a token with the wrong `typ`, a token for a missing user, and a tampered
  token → 400 with the same text;
- resend for a verified user queues nothing;
- `/auth/outbox` shows only the current user's rows, and returns 404 when `app_env="prod"`;
- in jwt mode, an unverified user gets 403 on create deal and on accept, and a verified user gets
  OK; in fake mode, there is no check;
- `/auth/me` returns `is_admin` (true for the seeded admin);
- every existing test still passes, unchanged. The fake-mode conftest users are seeded verified.

## Prompt for the worker (send exactly this, with D26 and Design pasted in)

You are writing code for FreelanceGuard, a Python 3.12 FastAPI backend in `backend/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** No new dependencies. Do not write the migration. All data is
fake. Never log a token, an email body or an email address.

**Read first:** `backend/app/services/auth.py`, `backend/app/api/auth.py`, `backend/app/api/deps.py`,
`backend/app/api/deals.py`, `backend/app/config.py`, `backend/app/db/models.py` (`User`),
`backend/app/db/seed.py`, `backend/app/services/rescue_seed.py`, `backend/app/schemas/api.py`,
`backend/tests/integration/test_auth.py`, `backend/tests/integration/conftest.py`, `.env.example`.

[Supervisor: paste "D26" and "Design" here.]

**Edit or create only these files:** `backend/app/db/models.py` (the new table only),
`backend/app/services/email_verification.py`, `backend/app/api/auth.py`, `backend/app/api/deps.py`,
`backend/app/api/deals.py` (the 2 dependencies only), `backend/app/config.py` (`app_url`),
`.env.example`, `backend/app/schemas/api.py`, `backend/app/db/seed.py` and
`backend/app/services/rescue_seed.py` (only if users are not verified), and the new test file.

When done, list every file and one line each.

---

## Acceptance checks (supervisor)

Run in this order:
1. Generate the migration with autogenerate. It may only add `email_outbox`.
2. Upgrade dev and test, then on test run downgrade -1 and upgrade again.
3. `ruff check`, `ruff format --check`, the full pytest suite, `alembic check`.
4. The test-name comparison.

Do not restart the running API. Do not commit.

## Follow-up 1 (Claude, after the first run)

`tests/integration/test_auth.py::test_csrf_guard_for_cookie_vs_bearer_posts` signs up an
unverified user in jwt mode and then creates a deal, which D26 now blocks. That test is about the
CSRF guard, not about verification. Decision: change only its **setup**, so the user is verified
right after signup (set `email_verified = True` through the test's DB session, or verify with the
token from her outbox row). All CSRF assertions stay exactly the same. No other existing test may
change.
