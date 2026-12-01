# Brief M0-01 — Backend setup (uv, Ruff, pytest)

- **Milestone:** M0 Setup. Design doc section: "Tech stack", row "Language and tooling".
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Status:** done 2026-11-23 (worker passed on the first run; all checks green)

## Who does what

| Step | Who | Why |
| --- | --- | --- |
| A. Create the uv project and add dev tools | Supervisor (shell) | Headless workers cannot run shell commands |
| B. Write the config and the first files | Antigravity worker | The worker writes all code (decision D2) |
| C. Run Ruff and pytest, review the diff | Supervisor (shell) | Never trust a worker's `SUCCESS` alone |

### Step A (supervisor runs, in the worktree root)

```bash
uv init backend --app --no-package --python 3.12 --vcs none --no-readme --name freelanceguard-backend
rm backend/main.py
cd backend && uv add --dev ruff pytest
```

Then give the worker the generated `backend/pyproject.toml` to edit.

> **Lesson (2026-11-23):** without `--no-package`, uv 0.13.7 makes a packaged `src/` layout,
> adds a build system and writes your Git name and email into `pyproject.toml`.
> `--no-package` gives the flat `backend/app/` layout we want.

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend project managed with uv. You can
read and edit files only. You cannot run commands. Do not try to.

**Goal:** finish the M0 setup so that `uv run ruff check .`, `uv run ruff format --check .`
and `uv run pytest` all pass inside `backend/`.

**Edit or create only these files:**

1. `backend/pyproject.toml` — it already exists (made by `uv init`). Keep everything that is
   there, including `[dependency-groups]`. Add at the end:
   - A `[tool.ruff]` table: `line-length = 100`, `target-version = "py312"`.
   - A `[tool.ruff.lint]` table: `select = ["E", "F", "I", "UP", "B"]`.
     (E/F = errors, I = import order, UP = modern Python syntax, B = common bugs.)
   - A `[tool.pytest.ini_options]` table: `testpaths = ["tests"]`, `pythonpath = ["."]`,
     `addopts = "-ra"`.
   - Above each new table, a one-line `#` comment in simple English saying what it is for.
2. `backend/app/__init__.py` — a one-line module docstring: `"""FreelanceGuard backend."""`
   and `__version__ = "0.1.0"`.
3. `backend/tests/__init__.py` — empty file.
4. `backend/tests/unit/__init__.py` — empty file.
5. `backend/tests/unit/test_smoke.py` — one test, `test_app_package_has_version`, that imports
   `app` and asserts `app.__version__ == "0.1.0"`. Give the function a return type `-> None`
   and a one-line docstring.
6. `.env.example` (repository root) — setting names only, no real values:
   ```
   # Copy this file to .env and fill in your own values. Never commit .env.
   APP_ENV=dev
   LOG_LEVEL=INFO
   ```
7. `README.md` (repository root) — keep the first line (the `<img ...>` icon line) exactly as
   it is. Replace the rest with:
   - `# FreelanceGuard`
   - One sentence: FreelanceGuard turns a chat deal into a clear, checkable contract, holds the
     money per milestone (simulated), and uses AI to check the work.
   - A `## Run the checks` section with a bash block: `cd backend`, `uv sync`,
     `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.
   - One line: "Design: `docs/freelanceguard-prototype.md`. Progress: `docs/PROGRESS.md`."

**Rules:**
- Do not edit any other file. Do not touch `CLAUDE.md`, `docs/`, `.gitignore` or `uv.lock`.
- Do not add dependencies. Do not use `print`. Use type hints.
- Do not read or create `.env`.
- Code must pass Ruff with the rules above (sorted imports, double quotes, max 100 chars).
- When done, list every file you changed and one line about each.

---

## Acceptance checks (supervisor runs, in `backend/`)

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All four must pass. Then review the diff against this brief, bring the changes into the main
checkout as **uncommitted** changes, and remove the worktree and its branch. Do not commit.
