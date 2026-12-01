# Brief M2-03 — Deals API with in-memory storage

- **Milestone:** M2 FastAPI + Pydantic. Design doc: "Architecture and data". Decision D5.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M2-01 and M2-02.
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Run Ruff and pytest in `backend/` | Supervisor |

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use the installed FastAPI and
Pydantic v2 APIs only.

**Context:** read and reuse `backend/app/main.py` (`create_app`), `backend/app/config.py`,
`backend/app/schemas/deal.py` (`DealIn`, `DealOut`, `ClauseOut`) and the domain types in
`backend/app/domain/`. There is no database yet: deals are stored in memory. In a later
milestone a Postgres repository replaces the in-memory one, so the API must depend on a
`DealRepository` protocol, not on the in-memory class.

**Edit or create only these files:**

1. `backend/app/services/__init__.py` — one-line docstring: `"""Business services (normal code, no AI)."""`

2. `backend/app/services/deal_repository.py`:
   - Module docstring.
   - `class DealRepository(Protocol)` with `add(self, deal: Deal) -> UUID`,
     `get(self, deal_id: UUID) -> Deal | None`, `list_all(self) -> list[tuple[UUID, Deal]]`.
   - `class InMemoryDealRepository` implementing them with a `dict[UUID, Deal]` and `uuid4()`.
     `list_all` returns deals in the order they were added.
   - Docstrings on both classes.

3. `backend/app/api/__init__.py` — one-line docstring: `"""HTTP routers."""`

4. `backend/app/api/deals.py`:
   - Module docstring. `logger = logging.getLogger(__name__)`.
   - `router = APIRouter(prefix="/deals", tags=["deals"])`.
   - `def get_repository(request: Request) -> DealRepository`: returns
     `request.app.state.deal_repository`.
   - Use `Annotated[DealRepository, Depends(get_repository)]` for the dependency.
   - `POST ""` → status 201, `response_model=DealOut`. Calls `body.to_domain()`; if that raises
     `ValueError`, raise `HTTPException(status_code=422, detail=str(error))` (use `from error`).
     Saves the deal, logs `logger.info("Deal created: %s", deal_id)`, returns
     `DealOut.from_domain(...)`.
   - `GET ""` → `list[DealOut]`, all deals.
   - `GET "/{deal_id}"` (`deal_id: UUID`) → `DealOut`; unknown id → `HTTPException(404, "Deal not found")`.
   - `GET "/{deal_id}/clauses"` → `list[ClauseOut]` from `deal.clauses()`; unknown id → 404.
   - Put the 404 lookup in one small helper function so it is not repeated.

5. `backend/app/main.py` — edit `create_app` only: set
   `application.state.deal_repository = InMemoryDealRepository()` and
   `application.include_router(deals.router)`. Change nothing else.

6. `backend/tests/integration/test_deals_api.py` (`-> None`, one-line docstring each).
   - A pytest fixture `client` that returns
     `TestClient(create_app(Settings(_env_file=None, app_env="test")))`, so every test gets a
     fresh app with empty storage. Never read the real `.env`.
   - A helper `def deal_payload(**changes: object) -> dict[str, object]` with the fake deal:
     title `"Brand kit for a cafe"`, country `"JP"`, currency `"JPY"`, one milestone
     `"Logo design"` (done_when `["3 logo options as PNG"]`, price `30000`, due `"2026-12-15"`),
     then applies `changes` at the top level.
   - `test_create_deal_returns_201` (201, has `id`, `total_price == 30000`, milestone status
     `"draft"`)
   - `test_get_deal_by_id` (create, then `GET /deals/{id}` gives the same JSON)
   - `test_list_deals` (create two; `GET /deals` returns 2 in order)
   - `test_unknown_deal_returns_404` (random `uuid4()`)
   - `test_invalid_id_returns_422` (`GET /deals/not-a-uuid`)
   - `test_japan_deal_has_nine_clauses` (`GET /deals/{id}/clauses` returns 9, last `type` is
     `"required_terms_jp"`)
   - `test_float_price_returns_422`
   - `test_blank_title_returns_422_with_message` (title `"   "`; status 422 and the
     `detail` text contains `"Deal title cannot be empty"`)

**Rules:**
- Edit or create only the six files above. Do not edit any other file.
- No new dependencies. Use `logging`, never `print`. Type hints everywhere.
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
  Ruff rule B008 forbids function calls in default arguments: that is why we use
  `Annotated[..., Depends(...)]`.
- When done, list every file you changed and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass: 50 tests (42 before + 8). Then start the server once and call it:

```bash
uv run uvicorn app.main:app --port 8765 &
curl -s localhost:8765/health
```
