# Brief M2-01 — App skeleton: settings, logging, health endpoint

- **Milestone:** M2 FastAPI + Pydantic. Design doc: "Tech stack" (Backend API). Decision D5.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| A. Add the approved dependencies | Supervisor (shell) |
| B. Write the code and tests below | Antigravity worker |
| C. Run Ruff and pytest in `backend/` | Supervisor |

### Step A (supervisor, in `backend/`)

```bash
uv add fastapi pydantic-settings uvicorn
uv add --dev httpx
```

Then tell the worker the installed versions (from `uv.lock`).

---

## Prompt for the worker (send exactly this, plus the installed versions)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use the FastAPI, Pydantic v2 and
pydantic-settings v2 APIs for the versions you are told are installed. Do not invent functions.

**Goal:** a FastAPI app with typed settings, logging, and a health endpoint.

**Create only these files:**

1. `backend/app/config.py`:
   - Module docstring (one sentence).
   - `ENV_FILE = Path(__file__).resolve().parents[2] / ".env"` — the `.env` in the repository
     root. Add a comment: "Never commit .env. See .env.example."
   - `class Settings(BaseSettings)` with:
     - `app_env: Literal["dev", "test", "prod"] = "dev"`
     - `log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"`
     - `model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")`
   - `@lru_cache def get_settings() -> Settings` that returns `Settings()`.

2. `backend/app/main.py`:
   - Module docstring (one sentence).
   - `logger = logging.getLogger(__name__)`.
   - `class HealthResponse(BaseModel)`: `status: Literal["ok"]`, `env: str`, `version: str`.
   - `def create_app(settings: Settings | None = None) -> FastAPI`:
     - uses `settings or get_settings()`;
     - calls `logging.basicConfig(level=settings.log_level)`;
     - creates `FastAPI(title="FreelanceGuard API", version=app.__version__)` (import the package
       as `import app as app_package` to avoid a name clash with a local variable called
       `app`, and use `app_package.__version__`);
     - stores the settings on `application.state.settings`;
     - adds `GET /health` with `response_model=HealthResponse` that returns
       `status="ok"`, `env=settings.app_env`, `version=app_package.__version__`;
     - logs one `logger.info` line: `"FreelanceGuard API created (env=%s)"`;
     - returns the app.
   - At the bottom: `app = create_app()` with a comment: "Used by uvicorn: uv run uvicorn
     app.main:app --reload".

3. `backend/tests/integration/__init__.py` — empty.

4. `backend/tests/integration/test_health.py` (`-> None`, one-line docstring each). Never read
   the real `.env` in tests: always build settings as `Settings(_env_file=None, ...)`. Use
   `monkeypatch.delenv("APP_ENV", raising=False)` and the same for `LOG_LEVEL` where a test
   checks defaults.
   - `test_health_returns_ok`: `TestClient(create_app(Settings(_env_file=None, app_env="test")))`;
     `GET /health` gives 200 and JSON `{"status": "ok", "env": "test", "version": "0.1.0"}`.
   - `test_settings_defaults`: `Settings(_env_file=None)` has `app_env == "dev"` and
     `log_level == "INFO"`.
   - `test_settings_rejects_unknown_env`: `Settings(_env_file=None, app_env="staging")` raises
     `pydantic.ValidationError`.

**Rules:**
- Create only the four files above. Do not edit any other file. Do not read or create `.env`.
- No new dependencies beyond the installed ones. Use `logging`, never `print`.
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
- When done, list every file you created and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass: 33 tests (30 before + 3).
