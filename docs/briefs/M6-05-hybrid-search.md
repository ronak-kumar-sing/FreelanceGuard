# Brief M6-05 — Hybrid search: keyword + vector, merged with RRF

- **Milestone:** M6 Part B. Design doc: AI feature 4 ("hybrid search (keyword + vector, merged
  with RRF), citations"), resume bullet "retrieval recall@5". Decision D10.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Runs after:** M6-04. Does not need the real law text: it uses a clearly **fake** sample rulebook.
- **Status:** done 2026-11-24 (hybrid recall@5 1.0, MRR 1.0 on the fake rulebook)

## Design (Opus)

- **Why hybrid:** keyword search finds exact words ("60 days", "Article 4"); vector search finds
  the same meaning in other words ("pay within two months"). Each misses things the other
  finds. **Reciprocal Rank Fusion (RRF)** merges the two ranked lists without having to compare
  their scores: `score(chunk) = Σ 1 / (rrf_k + rank)` over the lists that contain it
  (`rank` starts at 1, `rrf_k = 60`, the usual value from the RRF paper).
- **Store helper** (`app/services/rulebook_store.py`):
  `add_document(session, embedder, *, slug, title, jurisdiction, source_url, source_note, file_sha256, sections: Sequence[tuple[str, str]]) -> DocumentRow`
  — one chunk per `(heading, text)` section, `position` 1..n, embeddings in one batched call,
  `embedding_model = embedder.model`. If a document with the same `slug` exists, delete it first
  (re-ingest). No commit.
- **Pure merge** (`app/domain/rrf.py`):
  `def rrf_merge(ranked_lists: Sequence[Sequence[T]], *, k: int = 60) -> list[tuple[T, float]]`
  — sorted by score descending, ties broken by the best (lowest) rank in any list, then by
  first appearance. No database.
- **Search** (`app/services/retrieval.py`):
  `hybrid_search(session, embedder, query, *, jurisdiction: Country | None = None, k: int = 5, candidates: int = 20) -> list[SearchHit]`
  1. vector list: embed the query; `ORDER BY chunks.embedding <=> :vec` (cosine distance)
     `LIMIT candidates`, only chunks whose `embedding_model == embedder.model` (vectors from
     different models cannot be compared), joined to `documents` for the jurisdiction filter;
  2. keyword list: `chunks.tsv @@ websearch_to_tsquery('english', :q)`, `ORDER BY ts_rank_cd(chunks.tsv, query) DESC`
     `LIMIT candidates`, same filters;
  3. `rrf_merge([vector_ids, keyword_ids])`, top `k`.
  `SearchHit`: `chunk_id`, `document_slug`, `document_title`, `source_note`, `heading`, `text`,
  `score` (float), `vector_rank: int | None`, `keyword_rank: int | None`. A query with no keyword
  match still returns vector hits. An empty query → `ValueError`.
- **Citation id** for later prompts: `f"{document_slug}#{position}"`, shown as `[L<n>]` refs
  in the Rulebook prompt (M6-07).

## Fixture: a fake sample rulebook (write exactly this file)

`backend/tests/fixtures/rulebook/sample_rules.md` — a **fake** document for tests only. First
line: `# Sample Freelance Rules (FAKE — test data only, not real law)`. Then these sections, each
starting with `## ` and the heading:

1. `Article 1 (Purpose)` — "These sample rules protect freelancers who receive work from businesses."
2. `Article 2 (Written terms)` — "When a business gives work to a freelancer, it must state in writing the scope of the work, the fee, the payment method and the payment date."
3. `Article 3 (Payment deadline)` — "The payment date must be no later than sixty days after the business receives the work."
4. `Article 4 (No unfair reduction)` — "A business must not reduce the agreed fee after the work is delivered, unless the freelancer is at fault."
5. `Article 5 (No unfair returns)` — "A business must not return delivered work without a reason the freelancer caused."
6. `Article 6 (Harassment)` — "A business must set up a way for freelancers to report harassment."
7. `Article 7 (Notice before ending)` — "For work lasting six months or more, a business must give thirty days' notice before ending the contract."
8. `Article 8 (Childcare and care)` — "A business should allow flexible schedules for freelancers who care for children or family."
9. `Article 9 (Advertising work)` — "Job advertisements for freelancers must be accurate and up to date."
10. `Article 10 (Reports)` — "A freelancer may report a breach of these rules to the authority."

`backend/tests/fixtures/rulebook/questions.json` — 8 questions with the expected heading:
`[{"q": "What must the written terms include?", "expected": "Article 2 (Written terms)"},
{"q": "How many days does the client have to pay?", "expected": "Article 3 (Payment deadline)"},
{"q": "pay within two months of receiving the work", "expected": "Article 3 (Payment deadline)"},
{"q": "Can the client lower the price after delivery?", "expected": "Article 4 (No unfair reduction)"},
{"q": "Can delivered work be sent back for no reason?", "expected": "Article 5 (No unfair returns)"},
{"q": "How much notice before cancelling a long contract?", "expected": "Article 7 (Notice before ending)"},
{"q": "payment method", "expected": "Article 2 (Written terms)"},
{"q": "Where can a freelancer complain about a breach?", "expected": "Article 10 (Reports)"}]`

## Prompt for the worker (send exactly this, with the Design and Fixture sections pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. SQLAlchemy 2.x, pgvector
(`ChunkRow.embedding.cosine_distance(vec)`), Postgres functions through `sqlalchemy.func`
(`func.websearch_to_tsquery`, `func.ts_rank_cd`) and the `@@` operator via
`ChunkRow.tsv.op("@@")(query)`. No new dependencies. No AI calls.

**Read first and reuse:** `app/db/models.py` (`DocumentRow`, `ChunkRow`), `app/ai/embeddings.py`,
`app/ai/testing.py` (`FakeEmbeddingClient`), `app/domain/country.py`, `tests/conftest.py`,
`tests/integration/test_chunks_db.py`.

[Supervisor: paste the Design and Fixture sections here.]

**Create only these files:**

1. `backend/app/domain/rrf.py`, 2. `backend/app/services/rulebook_store.py`,
3. `backend/app/services/retrieval.py`, 4. the two fixture files,
5. `backend/app/services/markdown_sections.py` — `parse_sections(markdown: str) -> list[tuple[str, str]]`
   (splits on `## ` headings; text is the section body, stripped; the `# ` title line is skipped),
6. `backend/tests/unit/test_rrf.py` (hand-computed scores: an item in both lists at ranks 1 and 3
   scores `1/61 + 1/63`; ties; one empty list; three lists),
7. `backend/tests/unit/test_markdown_sections.py`,
8. `backend/tests/integration/test_retrieval.py` (`db_session` + `FakeEmbeddingClient`):
   - `test_add_document_creates_chunks` (10 chunks, positions 1..10, `embedding_model` set)
   - `test_reingest_replaces_chunks`
   - `test_keyword_query_finds_exact_words` ("sixty days" → Article 3 first)
   - `test_jurisdiction_filter`
   - `test_other_embedding_model_is_ignored` (a chunk with another `embedding_model` never appears in the vector list)
   - `test_empty_query_raises`
   - `test_hit_has_ranks_and_source_note`
9. `backend/tests/live/test_live_retrieval.py` (`@pytest.mark.live`, real `OllamaEmbeddingClient`
   with `qwen3-embedding:0.6b`): ingest the fake rulebook in `db_session`, run all 8 questions,
   compute **recall@5** (expected heading in the top 5) and **MRR**, print both, and assert
   recall@5 ≥ 0.75.

**Rules:** only these files. No `.env`. Fake data only. Ruff must pass. When done, list every
file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

`uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`, `uv run pytest -m live -s`,
`uv run alembic check`. Report recall@5 and MRR for: vector only, keyword only, and hybrid (RRF)
— compute the first two in a scratchpad script with the same questions.
