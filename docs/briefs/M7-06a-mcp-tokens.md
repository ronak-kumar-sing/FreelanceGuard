# Brief M7-06a — Personal access tokens for the MCP server

- **Milestone:** M7 Part C. Design doc: AI feature 7 (MCP server). Threat model section 5b.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs before:** M7-06b (the MCP server uses the verifier from this slice).
- **Status:** done 2026-11-26 (resume for file tools; migration 4797f12a55e4)

## Why

The MCP SDK says request headers are client input and must never be treated as identity. So
the MCP server cannot use our fake `X-User-Id` login. Each user creates a **personal access
token** in FreelanceGuard; their MCP client sends it as `Authorization: Bearer <token>`. This slice
builds the tokens and the verifier. It is normal code, with no AI.

## Facts checked by Opus in the installed SDK (mcp 2.3.0, 2026-11-26)

```python
from mcp.server.auth.provider import TokenVerifier, AccessToken
# class TokenVerifier(Protocol):
#     async def verify_token(self, token: str) -> AccessToken | None
# AccessToken fields: token, client_id, scopes, expires_at, resource, subject, claims
```

## Design (Opus)

### Table `mcp_tokens` (`app/db/models.py`)

| Column | Type and rule |
| --- | --- |
| `id` | uuid PK |
| `user_id` | FK users |
| `name` | varchar(60), what the user calls it, e.g. "My laptop" |
| `token_hash` | varchar(64), unique: the SHA-256 hex of the full token. **The token itself is never stored.** |
| `prefix` | varchar(12): the first 8 characters after `fgp_`, to show in lists |
| `scopes` | jsonb list, default `["deals:read", "drafts:write"]` |
| `created_at` | default now() |
| `expires_at` | not null |
| `revoked_at` | nullable |

Index on `user_id`.

### Service (`app/services/mcp_tokens.py`)

```python
TOKEN_PREFIX: Final = "fgp_"
TOKEN_DAYS: Final = 30
MAX_ACTIVE_TOKENS: Final = 5

def hash_token(token: str) -> str                     # sha256 hex
def create_token(session, *, user_id, name, now) -> tuple[McpTokenRow, str]   # (row, plain token)
def list_tokens(session, *, user_id, now) -> list[McpTokenRow]                # newest first, with an `active` flag in the schema
def revoke_token(session, *, user_id, token_id, now) -> McpTokenRow
def resolve_token(session, token: str, now) -> McpTokenRow | None
```

**`create_token`:**
- The token is `"fgp_" + secrets.token_urlsafe(32)`.
- `expires_at` is `now + 30 days`.
- `name` must be 1–60 characters after `strip()`.
- A user may have at most **5 active** tokens (not revoked and not expired). Otherwise
  `ValueError("You already have 5 active MCP tokens; revoke one first")`.
- Event: none, because tokens are about the user, not a deal. Log only the token id and the user id.

**`revoke_token`:**
- Only the owner may revoke. Another user gets `LookupError`, the same as "not found", so we
  don't reveal that it exists.
- Revoking twice is fine: it returns the row unchanged.

**`resolve_token`:**
- Returns `None` if the text does not start with `fgp_`, or is longer than 200 characters.
- Looks up by `hash_token(token)`.
- Returns `None` if the token is revoked or expired (`expires_at <= now`).
- Never raises for a bad token.

### Verifier (`app/mcp_server/auth.py`; `app/mcp_server/__init__.py` empty)

```python
class FreelanceGuardTokenVerifier:   # implements TokenVerifier
    def __init__(self, session_factory, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None
    async def verify_token(self, token: str) -> AccessToken | None
```

`verify_token` runs `resolve_token` in a worker thread (`anyio.to_thread.run_sync`, since
`anyio` already comes with Starlette) with its own short session, closed after use. It
returns:
```python
AccessToken(token=token, client_id="freelanceguard-pat", scopes=row.scopes,
            expires_at=int(row.expires_at.timestamp()), subject=str(row.user_id))
```
or `None`. It never logs the token.

### API (`app/api/mcp_tokens.py`, register in `app/main.py`)

These use the existing fake login (`CurrentUserId`) until M10.

- `POST /me/mcp-tokens`, body `{"name": str}` → 201 `{"id", "name", "prefix", "expires_at", "token"}`.
  **This is the only response that ever contains the plain token.**
- `GET /me/mcp-tokens` → a list of `{"id", "name", "prefix", "created_at", "expires_at", "revoked_at", "active"}`.
- `DELETE /me/mcp-tokens/{token_id}` → 200 with the same shape.

## Prompt for the worker (send exactly this, with the Why, Facts and Design sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. **Use only your file tools. Never try to run a shell command: it will be denied
and your run will stop.** The working directory is the repo root; `app/...` means
`backend/app/...`. Pydantic v2, SQLAlchemy 2.x. `mcp` 2.3.0 is installed: use only the two names
listed in "Facts checked by Opus". No new dependencies. Do not write the migration.

**Read first:** `app/db/models.py`, `app/db/base.py`, `app/api/deps.py`, `app/api/drafts.py`
(the endpoint style), `app/main.py`, `app/schemas/api.py`, `tests/integration/conftest.py`,
`tests/conftest.py`.

[Supervisor: paste "Why", "Facts checked by Opus" and "Design" here.]

**Edit or create only these files:**

1. `backend/app/db/models.py`: add `McpTokenRow`. Nothing else changes.
2. `backend/app/services/mcp_tokens.py` (new).
3. `backend/app/mcp_server/__init__.py` (empty) and `backend/app/mcp_server/auth.py` (new).
4. `backend/app/api/mcp_tokens.py` (new). In `backend/app/main.py`, register the router only.
5. `backend/app/schemas/api.py`: add `McpTokenIn`, `McpTokenCreatedOut`, `McpTokenOut`.
6. Tests (fake data only):
   - `backend/tests/integration/test_mcp_tokens.py` (`db_session`):
     - the plain token starts with `fgp_` and is **not** stored anywhere in the row;
     - `resolve_token` works for a fresh token;
     - `None` for a wrong token, a revoked token, an expired token, a missing `fgp_` prefix,
       and a 500-character string;
     - the max of 5 active tokens, and a 6th after revoking one works;
     - another user's revoke → `LookupError`;
     - revoking twice is fine.
   - `backend/tests/integration/test_mcp_token_verifier.py`: `FreelanceGuardTokenVerifier` with a
     session factory bound to the test connection (as `tests/integration/conftest.py` builds
     the app). Run `verify_token` with `asyncio.run` or `anyio.run`. Check:
     - a good token gives `subject == str(user_id)` and the scopes;
     - a bad or revoked token gives `None`.
   - `backend/tests/integration/test_mcp_tokens_api.py`:
     - create 201 with a token;
     - the list never contains `token` or `token_hash`;
     - delete 200;
     - another user's delete 404;
     - an empty name 422.

**Rules:** only these files. No `.env`. **Never log a token or a token hash.** No `print` in app
code. Ruff must pass (lines at most 100 characters). When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run alembic revision --autogenerate -m "m7 mcp tokens"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic downgrade -1
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Review the migration:
- the unique index on `token_hash`;
- the `user_id` foreign key;
- no checkpoint tables.
