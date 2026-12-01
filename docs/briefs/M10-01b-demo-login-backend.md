# Brief M10-01b — Demo login and auth config (backend), and real login by default

- **Milestone:** M10 Auth and security. Decisions D18, D19, D22, D25 (below).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M10-01 (real login: passwords, JWT, cookie, bearer).
- **Status:** ready to run

## D25 (Claude records it in `docs/decisions.md`)

Real login (JWT) becomes the default. Demos must still be fast, so outside production there is a
**demo login**: one click logs in as a seeded fake user, and the server issues a real token. The
demo user switcher (D19) now calls the demo login, so `X-User-Id` is no longer used outside tests.
The public demo (`APP_ENV=demo`) keeps demo login on (fake data only, D22). Production refuses it.

## Design (Opus)

### 1. Settings (`backend/app/config.py`, `.env.example`)

- `auth_mode` default changes from `"fake"` to **`"jwt"`**.
- `demo_login_enabled: bool = True`.
- `validate_security`: `app_env == "prod"` and `demo_login_enabled` → `RuntimeError("Demo login must be off in production")`.
- `.env.example`: `DEMO_LOGIN_ENABLED=true` with the comment
  `# One-click login as seeded fake users (never in production)`.

### 2. Endpoints (`backend/app/api/auth.py`, `backend/app/schemas/api.py`)

- **`GET /auth/config`** (no login needed) → `AuthConfigOut`:
  - `{"auth_mode": "jwt" | "fake", "demo_login": bool, "demo_users": [...]}`;
  - `demo_users` is the 3 seeded users from `app/db/seed.py` (`CLIENT_ID`, `FREELANCER_ID`,
    `ADMIN_ID`), each `{"id", "display_name", "role_label"}` with the labels "Client",
    "Freelancer" and "Admin";
  - it is an empty list when `demo_login` is false.
- **`POST /auth/demo-login`** with the body `{"user_id": UUID}`:
  - only when `settings.demo_login_enabled` and `settings.app_env != "prod"`; otherwise 404
    `"Not found"` (do not reveal that the feature exists);
  - the user must exist (any user, so the demo can open as a rescue candidate); otherwise 404
    `"User not found"`;
  - returns exactly what `POST /auth/login` returns (`LoginOut`, the same cookie);
  - logs only the user id and the words "demo login".
- Both endpoints are allowed in fake mode too.

### 3. Tests (`backend/tests/integration/test_auth_demo.py`, new)

- config lists the 3 demo users when enabled, and none when disabled;
- demo-login returns a working token: `/auth/me` works with the bearer token and with the cookie;
- an unknown user → 404;
- demo login disabled → 404;
- `app_env="prod"` + `demo_login_enabled=True` → `validate_security` raises;
- in jwt mode, `X-User-Id` alone → 401 on `GET /deals`.
- Every existing test must still pass, unchanged. `tests/integration/conftest.py` already builds
  the app with `auth_mode="fake"`.

## Prompt for the worker (send exactly this, with D25 and Design pasted in)

You are writing code for FreelanceGuard, a Python 3.12 FastAPI backend in `backend/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** No new dependencies. No migration. All data is fake. Never log a
password, a token or a secret.

**Read first:** `backend/app/config.py`, `backend/app/api/auth.py`, `backend/app/services/auth.py`,
`backend/app/api/deps.py`, `backend/app/schemas/api.py`, `backend/app/db/seed.py`,
`backend/tests/integration/test_auth.py`, `backend/tests/integration/conftest.py`, `.env.example`.

[Supervisor: paste "D25" and "Design" here.]

**Edit or create only these files:** `backend/app/config.py`, `.env.example`,
`backend/app/api/auth.py`, `backend/app/schemas/api.py`,
`backend/tests/integration/test_auth_demo.py`.

**Rules:** only these files. Ruff must pass (lines at most 100 characters). When done, list every
file and one line each.

---

## Acceptance checks (supervisor)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run alembic check`,
and the test-name comparison. Do not restart the running API. Do not commit.

## Follow-up 1 (Claude, after the first run)

The brief contradicted itself: "prod must switch demo login off" vs "no existing test changes".
Decision: the two existing prod-settings tests in `backend/tests/unit/test_security_settings.py`
describe a correct production setup, so they now pass `demo_login_enabled=False` (no other
change, nothing weakened). In `validate_security`, the missing-`JWT_SECRET` check runs before the
demo-login check, so a prod setup missing both gets the more basic error first.
