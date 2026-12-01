# Brief M6-06 — Ingest Japan's Freelance Act (Docling → articles → chunks)

- **Milestone:** M6 Part B. Design doc: AI feature 4 (Rulebook Check: "parsing, chunking,
  embeddings in pgvector, hybrid search"), tech stack row "Document parsing: Docling". Decision D10.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M6-05.
- **Status:** done 2026-11-24 (1 follow-up worker run; hybrid recall@5 1.0, MRR 0.85 on the real law)

## What the supervisor already did (Opus, 2026-11-24)

- Downloaded the official translation PDF (Japanese Law Translation, translated 2024-08-13) to
  `docs/rulebook/sources/jp-freelance-act-en.pdf`: 21 pages, 348 KB,
  SHA-256 `75287767dce1c6b279b52607b2c874a76463d24105bcd87a340a854985cfecb4`.
- `uv add --group ingest docling` (2.152.0). Docling is **not** a runtime dependency: it needs
  torch (~1 GB) and cannot run on Render's free server. Run it with `uv run --group ingest`.
- Converted the PDF once (no OCR, no table model, 47 s) to
  `docs/rulebook/parsed/jp-freelance-act.md`. The app only reads this Markdown file.

## What the Docling Markdown looks like (real shape, read by Opus)

The file has **Japanese and English side by side**. Each article: an optional Japanese caption
line `（目的）`, an English caption line `(Purpose)`, then list items (`- `) and plain
paragraphs, Japanese first, English next, paragraph by paragraph:

```text
## Chapter I General Provisions
（目的）
(Purpose)
- 第一条 この法律は、…個人が事業者とし て受託した業務に…
- Article 1 In view of the increasing … to a specified entrusted
## 特定受託事業者に係る取引の適正化等に関する法律
## Act on Ensuring Proper Transactions Involving Specified Entrusted Business Operators
（令和五年五月十二日法律第二十五号）
(Act No. 25 of May 12, 2023)
business operator to clearly indicate the details …
- ２ この法律において…
- (2) The term "specified person …" …
## 附 則
## Supplementary Provisions
```

Problems the parser must handle:
1. The table of contents comes before the first chapter heading. Skip everything before the
   first `## ` heading that is not in the table of contents (rule: start at the first line that
   is a caption or an article start).
2. **Page headers land mid-article** (the title lines above, inside Article 1). They are
   listed as `noise_lines` in the source config and dropped; then the next paragraph is simply
   the continuation of the current article.
3. Japanese text has **spaces from PDF line wraps** (`とし て`). Remove a single space between
   two Japanese characters.
4. An English line can start with a cross-reference like `Article 2, paragraph (3) …`. An
   article **starts** only when the number is exactly the previous article number + 1.
5. Some articles have no caption.
6. After the `Supplementary Provisions` / `附 則` heading, everything goes into one
   "Supplementary Provisions" section per language.

## Design (Opus)

**`app/ai/rag/law_sections.py` (pure, no database, no Docling):**

```python
JA_CHARS = r"぀-ヿ㐀-䶿一-鿿＀-￯"

@dataclass(frozen=True, slots=True)
class LawSection:
    number: int | None        # article number; None for Supplementary Provisions
    heading_en: str           # "Article 4 (Payment Due Date)" or "Article 4"
    heading_ja: str           # "第4条（支払期日）" or "第4条"; "附則" for supplementary
    text_en: str              # lines joined with "\n"
    text_ja: str

class LawParseError(ValueError): ...

def is_japanese(line: str) -> bool            # True if the line has any JA_CHARS character
def kanji_number(text: str) -> int            # "一"→1, "十"→10, "十六"→16, "二十三"→23, "二十六"→26; ValueError otherwise (1..99)
def fix_ja_spaces(line: str) -> str           # removes ONE space between two JA characters
def parse_law_markdown(markdown: str, *, noise_lines: frozenset[str]) -> list[LawSection]
def chunk_sections(sections, *, lang: Literal["en", "ja"], max_chars: int) -> list[tuple[str, str]]
```

Rules for `parse_law_markdown`:
- Strip each line; drop empty lines, lines in `noise_lines`, bare page numbers (`^\d+$`), and
  remove a leading `- `.
- `## ` lines are headings: dropped, except the supplementary heading (`## 附 則`, `## 附則`
  or `## Supplementary Provisions`), which starts the supplementary section.
- Captions: a whole line `（…）` (JA) or `(…)` whose content starts with a capital letter (EN,
  so `(i) …` and `(2) …` are never captions). A caption is kept as "pending" and given to the
  **next** article that starts.
- English article start: `^Article (\d+)\b` with number == last English number + 1.
  Japanese article start: `^第([一二三四五六七八九十]+)条` with number == last Japanese number + 1.
- Every other line goes to the current article, to `text_ja` if `is_japanese(line)` (after
  `fix_ja_spaces`), else to `text_en`. Lines before the first article are dropped.
- At the end, check: English and Japanese article numbers are both exactly `1..N`, the same N,
  and every article has non-empty `text_en` and `text_ja`. Else raise `LawParseError` with a
  clear message (which number is missing).

`chunk_sections`: one chunk per section; if the text is longer than `max_chars`, pack whole
lines greedily into parts of at most `max_chars` (a single longer line is its own part), with
headings `"Article 3 (Clear Indication of Terms) (part 2)"` (JA: `"第3条（…）（その2）"`).
Returns `(heading, text)` tuples ready for `add_document`.

**`app/ai/rag/sources.py`:**

```python
REPO_ROOT = Path(__file__).resolve().parents[4]

@dataclass(frozen=True, slots=True)
class LawSource:
    key: str; title_en: str; title_ja: str; jurisdiction: Country
    source_url: str; pdf_path: Path; parsed_path: Path; pdf_sha256: str
    noise_lines: frozenset[str]

JP_FREELANCE_ACT = LawSource(
    key="jp-freelance-act",
    title_en="Act on Ensuring Proper Transactions Involving Specified Entrusted Business Operators (Act No. 25 of 2023)",
    title_ja="特定受託事業者に係る取引の適正化等に関する法律（令和五年法律第二十五号）",
    jurisdiction=Country.JP,
    source_url="https://www.japaneselawtranslation.go.jp/en/laws/view/4795",
    pdf_path=REPO_ROOT / "docs/rulebook/sources/jp-freelance-act-en.pdf",
    parsed_path=REPO_ROOT / "docs/rulebook/parsed/jp-freelance-act.md",
    pdf_sha256="75287767dce1c6b279b52607b2c874a76463d24105bcd87a340a854985cfecb4",
    noise_lines=frozenset({
        "特定受託事業者に係る取引の適正化等に関する法律",
        "Act on Ensuring Proper Transactions Involving Specified Entrusted Business Operators",
        "（令和五年五月十二日法律第二十五号）",
        "(Act No. 25 of May 12, 2023)",
    }),
)
SOURCES = {JP_FREELANCE_ACT.key: JP_FREELANCE_ACT}
NOTE_EN = "Unofficial English translation (Japanese Law Translation, translated 2024-08-13). Only the Japanese text is legally binding. Public Data License 1.0."
NOTE_JA = "Japanese original text (legally binding). Source: Japanese Law Translation. Public Data License 1.0."
```

(The `## ` title lines are dropped as headings already; `noise_lines` catches the plain ones.
Keep both strings in the set anyway.)

**`app/ai/rag/parse_pdf.py`** (run by a human with `uv run --group ingest python -m app.ai.rag.parse_pdf jp-freelance-act`):
imports Docling **inside** `main()` only, so the module imports without Docling.
`PdfPipelineOptions(do_ocr=False, do_table_structure=False)`,
`DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})`,
`.convert(path).document.export_to_markdown()`, writes `parsed_path`. Checks the PDF SHA-256
first (`ValueError` on mismatch). Uses `logging`, never `print`.

**`app/ai/rag/ingest.py`** (run with `uv run python -m app.ai.rag.ingest jp-freelance-act`):
- `def file_sha256(path: Path) -> str`
- `def ingest_law(session, embedder, source: LawSource) -> tuple[DocumentRow, DocumentRow]`:
  check the PDF hash (`ValueError` on mismatch), read `parsed_path`, `parse_law_markdown`,
  then two `add_document` calls (from `app/services/rulebook_store.py`):
  `slug=f"{key}-en"`, `title=title_en`, `source_note=NOTE_EN`, sections from
  `chunk_sections(..., lang="en", max_chars=1500)`; and `slug=f"{key}-ja"`, `title=title_ja`,
  `source_note=NOTE_JA`, `chunk_sections(..., lang="ja", max_chars=600)`. Both use
  `file_sha256=source.pdf_sha256`. No commit inside.
- `main(argv)`: `get_settings()`, `make_engine`, `make_session_factory`, `make_embedding_client`;
  one session, `ingest_law`, commit; logs the section and chunk counts. Unknown key → exit code 2.

**Better keyword search (`app/services/retrieval.py`, change only the tsquery):** M6-05 used
`websearch_to_tsquery`, which needs **every** word, so full questions matched nothing
(keyword recall@5 0.125). Use any-word matching, ranked by `ts_rank_cd`:

```python
tsquery = sa.cast(
    sa.func.replace(sa.cast(sa.func.plainto_tsquery("english", query), sa.Text), "&", "|"),
    TSQUERY,
)
```

(`from sqlalchemy.dialects.postgresql import TSQUERY`). A query of only stop words gives an
empty tsquery: keyword list empty, vector hits still returned.

## Prompt for the worker (send exactly this, with the three sections above pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. No new dependencies, no schema change,
no AI calls. Do not import `docling` at module level anywhere.

**Read first and reuse:** `app/services/rulebook_store.py` (`add_document`),
`app/services/retrieval.py`, `app/services/markdown_sections.py`, `app/ai/factory.py`,
`app/ai/embeddings.py`, `app/ai/testing.py` (`FakeEmbeddingClient`), `app/config.py`,
`app/db/session.py`, `app/domain/country.py`, `tests/integration/test_retrieval.py`,
`tests/live/test_live_retrieval.py`, and the first 120 lines of `../docs/rulebook/parsed/jp-freelance-act.md`
(public law text, read only).

[Supervisor: paste "What the Docling Markdown looks like" and "Design" here.]

**Create or edit only these files:**

1. `backend/app/ai/rag/__init__.py` (empty), `law_sections.py`, `sources.py`, `parse_pdf.py`, `ingest.py`.
2. `backend/app/services/retrieval.py` — only the tsquery change.
3. `backend/tests/fixtures/rulebook/fake_bilingual_law.md` — a **fake** law in the same shape
   (title line `## Sample Act (FAKE — test data only)`, a table of contents, 4 articles in
   Japanese and English, Article 2 without a caption, a fake page header in the middle of
   Article 1 plus a bare page number line `3`, a Japanese line with a wrap space, an English
   line starting `Article 1, paragraph (2) …` inside Article 3, and a Supplementary Provisions
   section). Invent the text.
4. `backend/tests/unit/test_law_sections.py`: `kanji_number` (1, 10, 16, 23, 26, bad input),
   `fix_ja_spaces` (removes the wrap space, keeps spaces between English words), the fixture
   parses to 4 articles + supplementary with the right headings, the page header is dropped
   and Article 1 text continues after it, the cross-reference does not start an article, a
   missing Japanese article → `LawParseError`, `chunk_sections` splits a long text into parts
   with `(part 2)` and never cuts a line.
5. `backend/tests/integration/test_law_ingest.py` (`db_session` + `FakeEmbeddingClient`):
   ingest a `LawSource` built in the test from the fake fixture (a temp PDF file whose hash
   you compute in the test) → two documents `<key>-en` and `<key>-ja`, chunk counts equal the
   `chunk_sections` counts, `source_note` set; wrong hash → `ValueError` and no documents;
   re-ingest replaces the chunks.
6. `backend/tests/integration/test_retrieval.py` — add `test_keyword_matches_any_word`
   (a full question with one matching word now has a `keyword_rank`) and
   `test_stopword_query_still_returns_vector_hits`. Do not change existing tests.
7. `backend/tests/live/test_live_law_retrieval.py` (`@pytest.mark.live`, real
   `OllamaEmbeddingClient`, the **real** parsed file in `db_session`, rolled back): the
   questions below; a hit counts when its heading is `Article N…` or `第N条…` for the expected
   N; print recall@5 and MRR; assert recall@5 ≥ 0.8. Also assert the real file parses to
   26 articles.

   | Question | Article |
   | --- | --- |
   | What terms must the client tell the freelancer in writing when giving work? | 3 |
   | How many days does the client have to pay the freelancer? | 4 |
   | Can the client reduce the fee after the work is delivered? | 5 |
   | Must job advertisements for freelancers be accurate? | 12 |
   | Must the business consider childcare for a freelancer? | 13 |
   | What must a business do about harassment of freelancers? | 14 |
   | How much notice is needed before ending a long contract? | 16 |
   | Who counts as a specified entrusted business operator? | 2 |
   | 報酬はいつまでに支払う必要がありますか | 4 |
   | フリーランスへのハラスメント対策 | 14 |

**Rules:** only these files. No `.env`. Never `print` in app code. Ruff must pass. When done,
list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
uv run pytest -m live -s tests/live/test_live_law_retrieval.py
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run python -m app.ai.rag.ingest jp-freelance-act
```

Report: section and chunk counts (EN and JA), recall@5 and MRR on the real law, and the
keyword-only and vector-only numbers for the same questions (scratchpad script). Re-run the
M6-05 fake-rulebook live test and report whether keyword recall improved.
Also run `uv run --group ingest python -m app.ai.rag.parse_pdf jp-freelance-act` once and
confirm the Markdown file is unchanged (`git diff --stat docs/rulebook/parsed`).
