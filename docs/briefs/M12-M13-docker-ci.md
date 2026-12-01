# Brief M12–M13 — Dockerfile, Docker Compose, GitHub Actions CI, the daily timer job, eval gate

- **Milestones:** M12 ("Docker + Docker Compose") and M13 ("GitHub Actions: Ruff, pytest and evals
  on every push; fail if eval scores drop. Daily scheduled job for the 7-day timer and ghost
  protocol"). Golden rule 4: GitHub Actions is free for public repos; nothing here costs money.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Runs after:** M13-01 (`python -m app.services.timers`). **Status:** ready to run
- **Note:** Docker is not installed on the laptop. CI builds the image on GitHub instead, so the
  Dockerfile is still tested.

## Design (Opus)

### 1. Backend image (`backend/Dockerfile`, `backend/.dockerignore`)

- **Base and install:** start from `python:3.12-slim`. Copy in the `uv` binary from the official
  `ghcr.io/astral-sh/uv` image (`COPY --from=...`). Work in `/app`.
  - Copy `pyproject.toml` and `uv.lock` first, then run `uv sync --frozen --no-dev
    --no-install-project`, so this layer is cached.
  - Then copy the app and run `uv sync --frozen --no-dev`.
- **Runtime:**
  - run as a non-root user;
  - `EXPOSE 8000`;
  - `CMD`: `uv run --no-sync alembic upgrade head && uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port 8000`
    (through `sh -c`);
  - `HEALTHCHECK` on `/health`, using Python's `urllib`, because `curl` is not in the slim image.
- **`.dockerignore`:** `.venv`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `tests/evals/results`
  is fine to keep, and **`.env`** (never copy secrets into the image).

### 2. `docker-compose.yml` (repo root)

- **`db`:** a `pgvector/pgvector` Postgres image (use a current tag; the supervisor checks Docker
  Hub). It has:
  - fake local credentials (`freelanceguard` / `freelanceguard`, the db `freelanceguard`);
  - a named volume;
  - a `pg_isready` healthcheck.
- **`api`:** builds `./backend`, and `depends_on` `db` (healthy). Environment:
  - `DATABASE_URL=postgresql+psycopg://freelanceguard:freelanceguard@db:5432/freelanceguard`;
  - `APP_ENV=dev`;
  - `OLLAMA_BASE_URL=http://host.docker.internal:11434` (Ollama runs on the host);
  - the port `8000:8000`;
  - `env_file: .env` with `required: false`.
- A comment at the top: "Local development only. Fake data only."

### 3. CI (`.github/workflows/ci.yml`), on push and pull_request to main

- **Job `backend`** (ubuntu-latest):
  - **Database:** a `pgvector/pgvector` service with a health check.
  - **Install:** check out the repo; set up uv; `uv sync --frozen` in `backend/`.
  - **Lint:** `uv run ruff check .` and `uv run ruff format --check .`.
  - **Test database:** create `freelanceguard_test` with `psql`. Then run `uv run alembic upgrade
    head` with `DATABASE_URL` pointing at it.
  - **Tests:** `uv run pytest` with `TEST_DATABASE_URL` set. The default markers already skip
    `live` and `eval`.
  - **Eval gate:** `uv run python -m tests.evals.check_regression` (see 5).
- **Job `frontend`:** set up Node 22, then in `apps/mobile` run `npm ci`, `npx tsc --noEmit -p .`
  and `npx expo export --platform web`.
- **Job `docker`:** `docker build backend` (build only, no push).
- Set minimal permissions (`contents: read`) and `concurrency` cancel-in-progress per ref.

### 4. Daily timers (`.github/workflows/timers.yml`)

- `schedule: cron "30 3 * * *"` (09:00 IST) plus `workflow_dispatch`.
- **Steps:** set up uv, then `uv sync --frozen --no-dev`, then `uv run python -m
  app.services.timers`, with `DATABASE_URL: ${{ secrets.DATABASE_URL }}`.
- **When the secret is missing:** check this at the start with a shell step and stop. Log "No
  DATABASE_URL secret: skipping", and exit 0.
- A comment says: "Set the repository secret DATABASE_URL to the Neon connection string after
  deploy (M14)."

### 5. Eval gate (`backend/tests/evals/check_regression.py`, `backend/tests/evals/baseline.json`)

- **`baseline.json`:** for each feature, `{"metric": <primary>, "value": <number>,
  "direction": "higher" | "lower"}`. Generate the values from the **current** committed
  `tests/evals/results/*.json`. `direction` is "lower" for `leaks` and for any metric name
  containing `leak`, `followed` or `wrong`; otherwise "higher".
- **`check_regression.py`:** load every result's primary metric and compare it with the
  baseline. It fails, with a clear message per feature, when:
  - a "higher" metric drops by more than **0.02**;
  - a "lower" metric rises at all;
  - a feature in the baseline has no result file.

  It prints a short table with `logging` and exits 1 on failure, otherwise 0.
- **`backend/tests/unit/test_check_regression.py`:** cover a pass, a drop, a lower-is-better rise,
  a missing result, and the 0.02 tolerance.
- A comment in the script says: "This checks the committed eval results. The evals themselves
  need the local models and run with `-m eval`; rerun them and commit the results when a prompt
  changes."

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing build, CI and small Python files for FreelanceGuard. You can read and edit files
only. **Use only your file tools. Never try to run a shell command: it will be denied and your run
will stop.** Read only files inside the workspace. No new dependencies. Never put a secret or a
real credential in any file; compose uses fake local credentials only.

**Read first:** `backend/pyproject.toml`, `backend/app/config.py`, `backend/app/main.py`,
`backend/tests/conftest.py`, `backend/tests/evals/framework.py`, `backend/tests/evals/build_report.py`,
one file in `backend/tests/evals/results/`, `render.yaml`, `apps/mobile/package.json`, `.gitignore`.

[Supervisor: paste "Design" here, plus the exact versions you verified (see the acceptance checks).]

**Create only:** `backend/Dockerfile`, `backend/.dockerignore`, `docker-compose.yml`,
`.github/workflows/ci.yml`, `.github/workflows/timers.yml`,
`backend/tests/evals/check_regression.py`, `backend/tests/evals/baseline.json`,
`backend/tests/unit/test_check_regression.py`. When done, list every file and one line each.

---

## Acceptance checks (supervisor)

1. **Before the worker:** look up the current major versions with `gh api`, for example
   `gh api repos/actions/checkout/releases/latest -q .tag_name`. Do the same for
   `actions/setup-node`, `astral-sh/setup-uv`, and a current `pgvector/pgvector` Postgres tag:
   `curl -s "https://hub.docker.com/v2/repositories/pgvector/pgvector/tags?page_size=50"`, which
   is public. Give these versions to the worker. Never guess a version.
2. Validate the YAML (`uv run python -c "import yaml, sys; ..."` only if PyYAML is already
   installed; otherwise check by reading). Run `uv run python -m tests.evals.check_regression`
   (exit 0), the new unit tests, `ruff check`, `ruff format --check` and the full pytest suite.
3. Do not commit. Claude pushes, then watches the first CI run on GitHub.
