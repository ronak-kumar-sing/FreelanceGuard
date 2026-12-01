# Brief M6-07b — Rulebook rules in code + retrieval for each check

- **Milestone:** M6 Part B. Design doc: AI feature 4 (Rulebook Check), clause 9 (Required terms,
  Japan), problem 16. Decision D10.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M6-06. M6-07c (AI explanations, endpoint) runs after this one.
- **Status:** done 2026-11-24 (no follow-ups; 11/11 checks have the right citation in the top 3)

## What Opus already did (2026-11-24)

- Downloaded the official Indian Contract Act, 1872 PDF from India Code to
  `docs/rulebook/sources/in-contract-act-1872.pdf` (53 pages, 568 KB, SHA-256
  `d756d45a58c4cd8440e70a0189ea1fda9d7c5dfcdd6ef31a5f2ecd9cb209c59d`) and checked the text of
  sections 10, 29, 55, 62, 73 and 74.
- Wrote **our own** checklist `docs/rulebook/india-good-practice.md` (5 sections `IN-1` … `IN-5`,
  short quotes from those sections). It is a FreelanceGuard summary, not law.
- **Not included:** MSMED Act s.15 (45-day payment for micro and small suppliers). India Code
  returned 504 errors, so the text is not verified. Add it later, only after reading it.

## Design (Opus)

**Golden rule 7: code decides each check. Retrieval only finds the text to cite. The AI
(M6-07c) only explains.**

### `app/domain/rulebook.py` (pure, no database)

```python
class CheckStatus(StrEnum):
    PASS = "pass"
    MISSING = "missing"   # a required term is absent or breaks the rule
    WARNING = "warning"   # FreelanceGuard cannot fully check this

@dataclass(frozen=True, slots=True)
class RuleCheck:
    id: str                 # "JP-PAYMENT-DATE"
    title: str              # "Payment date within 60 days"
    status: CheckStatus
    detail: str             # written by code, plain English, with the deal's numbers
    query: str              # retrieval query (English)
    expected_heading: str   # regex the right citation's heading must match (for evals)

JP_MAX_PAYMENT_DAYS: Final = 60

def run_rule_checks(deal: Deal) -> list[RuleCheck]   # by deal.country; order as in the tables below
```

**Japan (`Country.JP`), 6 checks:**

| id | title | status rule (code) | detail example | query | expected_heading |
| --- | --- | --- | --- | --- | --- |
| `JP-SCOPE` | Details of the work in writing | pass if every milestone has ≥1 `done_when` item | "3 milestones, each with a 'done when' checklist." | `clearly indicate the details of the work to be performed in writing` | `^(Article 3\b\|第3条)` |
| `JP-FEE` | Remuneration amount | pass if every milestone price > 0 | "Total ¥120,000 over 3 milestones." (use `Money` formatting if it exists, else the integer and currency) | `remuneration amount clearly indicated` | `^(Article 3\b\|第3条)` |
| `JP-PAYMENT-METHOD` | Payment method | always pass | "Paid through FreelanceGuard's held payment (clause 2): money is held before work starts." | `date of payment and other matters indicated in writing` | `^(Article 3\b\|第3条)` |
| `JP-PAYMENT-DATE` | Payment date within 60 days | pass if `terms.payment_due_max_days <= 60` **and** `terms.auto_release_days <= terms.payment_due_max_days`; else missing | pass: "Paid on approval, or automatically 7 days after submission; the contract limit is 60 days." missing: "The contract allows 90 days to pay; the Act allows at most 60 days after receiving the work." | `date of remuneration payment no later than 60 days from receiving the work` | `^(Article 4\b\|第4条)` |
| `JP-DELIVERY-DATE` | Delivery date | pass if every milestone has a `due_date` | "Due dates: 2026-12-15, 2027-01-10." | `date of delivery of the work` | `^(Article 3\b\|第3条)` |
| `JP-FTC-RULES` | Other matters in the Fair Trade Commission Rules | always warning | "Article 3 also requires 'other matters' set by the Rules of the Fair Trade Commission. FreelanceGuard has not loaded those Rules yet, so check them yourself." | `other matters pursuant to the Rules of the Fair Trade Commission` | `^(Article 3\b\|第3条)` |

**India (`Country.IN`), 5 checks:**

| id | title | status rule | query | expected_heading |
| --- | --- | --- | --- | --- |
| `IN-SCOPE` | Certain scope | pass if every milestone has `done_when` | `agreement meaning not certain is void scope` | `^IN-1 ` |
| `IN-FEE` | Agreed fee | pass if every price > 0 | `lawful consideration fee for the work` | `^IN-2 ` |
| `IN-DUE-DATES` | Due dates and missed deadlines | pass if every milestone has a `due_date` and `terms.abandonment_grace_days >= 1` | `failure to perform at the specified time time of the essence` | `^IN-3 ` |
| `IN-CHANGES` | Changes only by agreement | always pass ("A locked contract changes only through a new accepted version.") | `alter the contract by agreement new contract` | `^IN-4 ` |
| `IN-REMEDIES` | Agreed remedies for a breach | always pass ("Remedies for abandonment are agreed in clause 6; FreelanceGuard adds no penalty amounts.") | `compensation for breach of contract penalty` | `^IN-5 ` |

In the tables, `\|` is only Markdown escaping: the real regex is `^(Article 3\b|第3条)`.
Write each `detail` from the deal's real numbers (the examples show the style). Never raise
for a bad term: report `missing` instead.

### India document ingestion (`app/ai/rag/sources.py`, `app/ai/rag/ingest.py`)

```python
@dataclass(frozen=True, slots=True)
class MarkdownSource:
    key: str; title: str; jurisdiction: Country; source_url: str; source_note: str; path: Path

IN_GOOD_PRACTICE = MarkdownSource(
    key="in-good-practice",
    title="India freelance good practice (FreelanceGuard summary of the Indian Contract Act, 1872)",
    jurisdiction=Country.IN,
    source_url="https://www.indiacode.nic.in/handle/123456789/2187",
    source_note="FreelanceGuard's own summary with short quotes from the Indian Contract Act, 1872 (India Code). Not legal advice.",
    path=REPO_ROOT / "docs/rulebook/india-good-practice.md",
)
```

`SOURCES` becomes `dict[str, LawSource | MarkdownSource]`. `ingest_markdown(session, embedder, source)
-> DocumentRow`: `parse_sections` (from `app/services/markdown_sections.py`), then `add_document`
with `slug=source.key`, `file_sha256` = SHA-256 of the Markdown file. `main` picks
`ingest_law` or `ingest_markdown` by type. Move the duplicated `file_sha256` into one place
(`app/ai/rag/sources.py`) and import it in `ingest.py` and `parse_pdf.py`.

### Retrieval per check (`app/services/rulebook_retrieval.py`)

```python
def retrieve_for_check(session, embedder, check: RuleCheck, *, jurisdiction: Country, k: int = 3) -> list[SearchHit]
    # hybrid_search(check.query, jurisdiction=jurisdiction, k=k)
def matches_expected(hit: SearchHit, check: RuleCheck) -> bool
    # re.match(check.expected_heading, hit.heading or "")
def binding_ja_text(session, article_heading: str) -> str | None
    # for a hit from "jp-freelance-act-en" with heading "Article 4 ...", return the text of the
    # first chunk (lowest position) of "jp-freelance-act-ja" whose heading starts with "第4条"; else None
```

Code **does not** pick the "right" hit. The top `k` hits go to the AI in M6-07c as `[L1]…[Lk]`.
`matches_expected` is only for tests and evals ("citations correct").

## Prompt for the worker (send exactly this, with the two sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. No new dependencies, no schema change,
no AI calls. The working directory is the repo root; `app/...` means `backend/app/...`.

**Read first and reuse:** `app/domain/deal.py`, `app/domain/clauses.py` (`ContractTerms`),
`app/domain/money.py`, `app/domain/country.py`, `app/ai/rag/sources.py`, `app/ai/rag/ingest.py`,
`app/ai/rag/parse_pdf.py`, `app/services/markdown_sections.py`, `app/services/rulebook_store.py`,
`app/services/retrieval.py` (`SearchHit`), `app/ai/testing.py` (`FakeEmbeddingClient`),
`tests/integration/test_law_ingest.py`, `tests/live/test_live_law_retrieval.py`,
`docs/rulebook/india-good-practice.md` (read only).

[Supervisor: paste "What Opus already did" and "Design" here.]

**Create or edit only these files:**

1. `backend/app/domain/rulebook.py` (new).
2. `backend/app/ai/rag/sources.py`, `backend/app/ai/rag/ingest.py`, `backend/app/ai/rag/parse_pdf.py`
   (only the `file_sha256` move in parse_pdf).
3. `backend/app/services/rulebook_retrieval.py` (new).
4. `backend/tests/unit/test_rulebook_rules.py`: a default JP deal → 5 pass + 1 warning, ids in
   order; `payment_due_max_days=90` → `JP-PAYMENT-DATE` missing and the detail says 90;
   `auto_release_days=70` with `payment_due_max_days=60` → missing; a default IN deal → 5 pass;
   every `expected_heading` compiles as a regex; details contain the deal's numbers.
5. `backend/tests/integration/test_rulebook_retrieval.py` (`db_session` + `FakeEmbeddingClient`):
   `ingest_markdown` of the real India file → 5 chunks with headings `IN-1 …`–`IN-5 …`;
   re-ingest replaces; `retrieve_for_check` returns at most `k` hits from the right jurisdiction
   only; `matches_expected` true/false cases; `binding_ja_text` with the fake bilingual fixture
   ingested through `ingest_law` (as in `test_law_ingest.py`) returns the 第N条 text, and `None`
   for an unknown article.
6. `backend/tests/live/test_live_rulebook_retrieval.py` (`@pytest.mark.live`, real
   `OllamaEmbeddingClient`, real JP law via `ingest_law` + real India file via `ingest_markdown`
   in `db_session`): for every check of a default JP deal and a default IN deal, is any of the
   top 3 hits `matches_expected`? Print each check id with the top-3 headings and the hit rate;
   assert hit rate ≥ 0.8.

**Rules:** only these files. No `.env`. No `print` in app code. Ruff must pass. Do not delete or
weaken tests. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
uv run pytest -m live -s tests/live/test_live_rulebook_retrieval.py
uv run python -m app.ai.rag.ingest in-good-practice
```

The last command uses the **dev** database `freelanceguard` (default `.env` URL); do not ingest into
`freelanceguard_test`. Report the per-check top-3 headings and the hit rate.
