# Brief M10-01 — Real login: passwords, JWT, httpOnly cookie, bearer for the app

- **Milestone:** M10. CLAUDE.md M10: "argon2 passwords, JWT in httpOnly cookies, email
  verification, per-user access check on every query, rate limits, daily AI budget per user".
  Golden rule 3 (email only, no ID documents), rule 6 (secrets in `.env`). Decisions D15, D18.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs before:** M10-02 (email verification), M10-03 (rate limits and the AI budget).
- **Status:** ready to run (updated 2026-12-01: default `auth_mode` is `"fake"` until M10-01b)

## D18 (recorded in `docs/decisions.md`)

`argon2-cffi` is not installed, and new downloads wait for Jyoti (D17). Python's standard
library has **scrypt** (`hashlib.scrypt`), which OWASP also accepts for passwords. So
passwords use scrypt, with OWASP's parameters `N=2**14, r=8, p=5` (about 16 MB of memory per
hash). The stored format names the algorithm, so a later switch to argon2 can rehash on the
next login. JWTs use `PyJWT`, which is already installed (it comes with `mcp`). It is declared
as a direct dependency with `uv add pyjwt`, from the lock file.

## Design (Opus)

### 1. Settings (`app/config.py`) and `.env.example`

| Setting | Default and rule |
| --- | --- |
| `auth_mode: Literal["jwt", "fake"]` | `"fake"` **for now** (rollout, 2026-12-01: the app has no login screen until M10-01b, which switches the default to `"jwt"`). `"fake"` keeps the old `X-User-Id` login and is refused in prod |
| `jwt_secret: SecretStr \| None` | `None` |
| `access_token_minutes: int` | `720` (12 hours) |
| `cookie_secure: bool` | `False` (dev over http); `True` is required when `app_env == "prod"` |

`validate_security(settings) -> Settings` is called in `create_app`:
- `app_env == "prod"` and `auth_mode == "fake"` → `RuntimeError`.
- `auth_mode == "jwt"` and `jwt_secret is None`:
  - in prod → `RuntimeError("Set JWT_SECRET in .env")`;
  - in dev or test → generate a random secret with `secrets.token_urlsafe(48)`, keep it only in
    memory, and log **one** warning, without the secret: "No JWT_SECRET set: using a temporary
    secret; logins reset on restart".
- `app_env == "prod"` and not `cookie_secure` → `RuntimeError`.

`.env.example` gets these lines, each with a one-line comment:
- `AUTH_MODE=jwt`;
- `JWT_SECRET=` (comment: "generate with: python -c 'import secrets;print(secrets.token_urlsafe(48))'");
- `ACCESS_TOKEN_MINUTES=720`;
- `COOKIE_SECURE=false`.

**Tests:** `tests/integration/conftest.py` builds the app with `auth_mode="fake"`, so the
existing tests keep using `X-User-Id`. The new auth tests build their own app with
`auth_mode="jwt"`.

### 2. Passwords (`app/services/passwords.py`, pure)

```python
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 5
def hash_password(password: str) -> str      # "scrypt$16384$8$5$<salt b64url>$<hash b64url>", 16-byte salt, 32-byte key
def verify_password(password: str, stored: str) -> bool   # hmac.compare_digest; False on any malformed value
def needs_rehash(stored: str) -> bool        # True if the params differ from the current ones
DUMMY_HASH: Final                            # a hash computed once at import, used to equalise timing
```

`maxmem` for `hashlib.scrypt` is `64 * 1024 * 1024`.

### 3. Accounts and tokens (`app/services/auth.py`)

- **Users table:** add `password_hash: varchar(200), nullable` to `User`. The seed users have
  no password.
- **`signup(session, *, email, display_name, password, now) -> User`:**
  - the email is `strip().lower()`, matches a simple email pattern, and is at most 320
    characters;
  - the display name is 2–60 characters after `strip()`;
  - the password is 10–128 characters, and is not in a small built-in list of 20 very common
    passwords (`"password123"`, `"qwerty12345"`, …);
  - a duplicate email → `ValueError("This email is already registered")`;
  - `email_verified=False`, `is_admin=False`;
  - log only the user id.
- **`authenticate(session, *, email, password) -> User | None`:**
  - if there is no user, or no `password_hash`: run `verify_password(password, DUMMY_HASH)`
    anyway (so the timing is the same), then return `None`;
  - on success, if `needs_rehash`, store a new hash.
- **`create_access_token(user_id, settings, now) -> str`:** HS256 with claims `sub` (the
  user id as a string), `iat`, `exp` (now + `access_token_minutes`), `jti`
  (`uuid4().hex`), `typ: "access"`, `iss: "freelanceguard"`.
- **`decode_access_token(token, settings) -> UUID`:** `jwt.decode(token, secret,
  algorithms=["HS256"], issuer="freelanceguard", options={"require": ["exp", "iat", "sub", "jti"]})`,
  and `typ` must be `"access"`. Any error → `AuthError("Log in first")`.

### 4. API (`app/api/auth.py`, register in `app/main.py`)

| Endpoint | Behaviour |
| --- | --- |
| `POST /auth/signup` | Body `{email, display_name, password}` → 201 `{id, email, display_name, email_verified}`. Duplicate → 409. |
| `POST /auth/login` | Body `{email, password}` → 200 `{"access_token", "token_type": "bearer", "user": {...}}` **and** sets the cookie `fg_session` (httpOnly, `SameSite=Lax`, `Secure=settings.cookie_secure`, `Path=/`, `Max-Age` = the token lifetime). Wrong email or password → 401 `"Wrong email or password"` (the same text for both). |
| `POST /auth/logout` | Clears the cookie → 204. |
| `GET /auth/me` | The current user → 200, or 401. |

In `fake` mode, `/auth/login` still works, so the frontend can be tested later.

### 5. Who is calling (`app/api/deps.py`, `current_user_id`)

- **`auth_mode == "fake"`:** exactly the current behaviour.
- **`auth_mode == "jwt"`:** read `Authorization: Bearer <token>` first, else the `fg_session`
  cookie. Decode it, and the user must still exist. Otherwise 401 `"Log in first"`.
  **`X-User-Id` is ignored completely** in jwt mode.
- **CSRF guard (cookie only):** when the token came from the **cookie** and the method is not
  GET, HEAD or OPTIONS, the request must have the header `X-FreelanceGuard-CSRF: 1`. Otherwise 403
  `"Missing CSRF header"`. A browser on another site cannot add custom headers without CORS
  permission. Bearer requests do not need it.

## Prompt for the worker (send exactly this, with the D18 and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. Use only the standard library (`hashlib`, `hmac`, `secrets`, `base64`) and
`jwt` (PyJWT: `jwt.encode`, `jwt.decode`, `jwt.InvalidTokenError`). No other new dependencies.
Do not write the migration. Never log a password, a hash, a token or the secret.

**Read first:** `backend/app/api/deps.py`, `backend/app/config.py`, `backend/app/main.py`,
`backend/app/db/models.py` (`User`), `backend/app/db/seed.py`, `backend/app/api/profiles.py`
(the style), `backend/app/schemas/api.py`, `backend/tests/integration/conftest.py`,
`backend/tests/integration/test_deals_api.py`, `.env.example`.

[Supervisor: paste "D18" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/config.py` (the 4 settings and `validate_security`) and `.env.example` (the 4 lines).
2. `backend/app/db/models.py`: `User.password_hash` only.
3. `backend/app/services/passwords.py` (new) and `backend/app/services/auth.py` (new).
4. `backend/app/api/auth.py` (new). `backend/app/api/deps.py`: `current_user_id` only.
   `backend/app/main.py`: `validate_security` and the router only.
5. `backend/app/schemas/api.py`: `SignupIn`, `LoginIn`, `UserOut`, `LoginOut`.
6. `backend/tests/integration/conftest.py`: build the app with `auth_mode="fake"`. Nothing else changes.
7. Tests:
   - `backend/tests/unit/test_passwords.py`:
     - the hash format;
     - verify right and wrong passwords;
     - a malformed stored value → `False`;
     - two hashes of the same password differ (random salt);
     - `needs_rehash`.
   - `backend/tests/unit/test_security_settings.py`:
     - prod + fake → error;
     - prod + no secret → error;
     - prod + not `cookie_secure` → error;
     - dev without a secret → a temporary secret is set, and the warning does not contain it.
   - `backend/tests/integration/test_auth.py`:
     - signup rules (email, name, password, common password, duplicate);
     - login sets the cookie with the right flags;
     - `/auth/me` with a bearer token and with the cookie;
     - a wrong password and an unknown email give the **same** 401 text;
     - an expired token → 401;
     - a token signed with another secret → 401;
     - a token with `typ: "refresh"` → 401;
     - `X-User-Id` is ignored in jwt mode;
     - a cookie POST without the CSRF header → 403, and with it → OK;
     - a bearer POST without the header → OK;
     - logout clears the cookie;
     - a rehash happens when the params change.
   - Every existing test must still pass, unchanged.

**Rules:** only these files. No `.env`. No `print` in app code. Ruff must pass (lines at most
100 characters). When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv add pyjwt          # already in uv.lock through mcp; must not download anything new
uv run alembic revision --autogenerate -m "m10 user password hash"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Also:
- compare the test names before and after (none removed);
- grep the app code for `print(`, and for logging calls that contain `password`, `token` or `secret`;
- if `uv add pyjwt` tries to download anything new, stop and report.
