# Brief M2-02 — Pydantic schemas for deals

- **Milestone:** M2 FastAPI + Pydantic. Design doc: "Architecture and data". Decisions D4, D5.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M2-01.
- **Status:** done 2026-11-23

## Who does what

| Step | Who |
| --- | --- |
| Write the code and tests below | Antigravity worker |
| Run Ruff and pytest in `backend/` | Supervisor |

---

## Prompt for the worker (send exactly this)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use the Pydantic v2 API only.

**Context:** the domain types already exist as frozen dataclasses. Read and reuse them, do not
copy them: `backend/app/domain/money.py` (`Money`, `Currency`), `country.py` (`Country`),
`clauses.py` (`ContractTerms`, `Clause`, `ClauseType`), `deal.py` (`Deal`, `Milestone`,
`MilestoneStatus`). Schemas are the shapes of JSON going in and out of the API. They convert
to and from the domain types. The domain types keep all business rules; the schemas only
check the JSON shape.

**Create only these files:**

1. `backend/app/schemas/__init__.py` — one-line docstring: `"""API request and response schemas."""`

2. `backend/app/schemas/deal.py`:
   - Module docstring (one or two simple sentences).
   - `PriceInt = Annotated[int, Field(strict=True, ge=1, description="Price in the smallest unit: paise for INR, yen for JPY")]`
     (strict rejects floats, strings and booleans).
   - `class MilestoneIn(BaseModel)`: `title: str`, `done_when: list[str] = Field(min_length=1)`,
     `price: PriceInt`, `due_date: date`.
   - `class TermsIn(BaseModel)`: the six `ContractTerms` field names, each typed
     `Annotated[int, Field(strict=True, ge=1)] | None = None`.
     `def to_domain(self) -> ContractTerms`: pass only the fields that are not `None`
     (`self.model_dump(exclude_none=True)`), so the defaults stay in `ContractTerms` only.
   - `class DealIn(BaseModel)`: `title: str`, `country: Country`, `currency: Currency`,
     `milestones: list[MilestoneIn] = Field(min_length=1)`,
     `terms: TermsIn = Field(default_factory=TermsIn)`.
     `def to_domain(self) -> Deal`: builds `Milestone`s with `Money(m.price, self.currency)`,
     `tuple(m.done_when)`, and status `DRAFT`, then the `Deal`. It does not catch the domain's
     `ValueError` (the API layer turns it into a 422 later).
   - `class MilestoneOut(BaseModel)`: `title: str`, `done_when: list[str]`, `price: int`,
     `currency: Currency`, `due_date: date`, `status: MilestoneStatus`.
     `@classmethod from_domain(cls, milestone: Milestone) -> "MilestoneOut"`.
   - `class TermsOut(BaseModel)`: the six terms as plain `int`.
     `@classmethod from_domain(cls, terms: ContractTerms) -> "TermsOut"`.
   - `class ClauseOut(BaseModel)`: `number: int`, `type: ClauseType`, `title: str`, `text: str`.
     `@classmethod from_domain(cls, clause: Clause) -> "ClauseOut"`.
   - `class DealOut(BaseModel)`: `id: UUID`, `title: str`, `country: Country`,
     `currency: Currency`, `total_price: int`, `milestones: list[MilestoneOut]`,
     `terms: TermsOut`.
     `@classmethod from_domain(cls, deal_id: UUID, deal: Deal) -> "DealOut"`; `total_price` is
     `deal.total_price().amount`.
   - A one-line docstring on every class.

3. `backend/tests/unit/test_schemas.py` (`-> None`, one-line docstring each). Fake data: a deal
   titled `"Brand kit for a cafe"`, country `"IN"`, currency `"INR"`, two milestones:
   `"Logo design"` (done_when `["3 logo options as PNG"]`, price `1500000`, due `"2026-12-15"`)
   and `"Menu card"` (done_when `["Print-ready PDF"]`, price `500000`, due `"2026-12-22"`).
   Build input with `DealIn.model_validate({...})` from plain dicts, like JSON.
   - `test_deal_in_to_domain` (2 milestones, `Money(1_500_000, Currency.INR)`, status DRAFT)
   - `test_terms_default_from_domain` (no terms given → `ContractTerms()` values)
   - `test_terms_partial_override` (`{"revisions_per_milestone": 5}` → 5, others default)
   - `test_price_rejects_float` (`10.5` raises `ValidationError`)
   - `test_price_rejects_string` (`"1500000"` raises `ValidationError`)
   - `test_price_rejects_zero` (`0` raises `ValidationError`)
   - `test_deal_needs_milestones` (`[]` raises `ValidationError`)
   - `test_blank_title_raises_domain_error` (title `"   "` passes the schema but
     `to_domain()` raises `ValueError`)
   - `test_deal_out_from_domain` (`DealOut.from_domain(uuid4(), deal)` has
     `total_price == 2_000_000` and `currency == Currency.INR`; `model_dump(mode="json")` has
     `"price": 1500000` as an int)

**Rules:**
- Create only the three files above. Do not edit any other file.
- No new dependencies. No `print`. Type hints everywhere.
- Code must pass Ruff (`E, F, I, UP, B`, line length 100, sorted imports, double quotes).
- When done, list every file you created and one line about each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

All must pass: 42 tests (33 before + 9).
