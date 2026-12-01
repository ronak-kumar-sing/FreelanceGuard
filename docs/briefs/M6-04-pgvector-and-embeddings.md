# Brief M6-04 — pgvector, `documents` and `chunks` tables, embedding client

- **Milestone:** M6 Part B. Design doc: "Tech stack" (pgvector + Postgres full-text), tables
  `documents` and `chunks`, AI feature 4. Decision D10.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-3.8-flash-high`, effort high.
- **Can run in parallel with:** M6-03b (no shared files).
- **Status:** done 2026-11-24

## Design (Opus)

- **New dependency (approved in the M6 plan):** `pgvector` (Python package, SQLAlchemy type
  `pgvector.sqlalchemy.Vector`). The supervisor adds it: `uv add pgvector`.
- **Extension:** the migration starts with `op.execute("CREATE EXTENSION IF NOT EXISTS vector")`
  (pgvector 0.8.7 is installed in Homebrew Postgres 18). Downgrade does not drop the extension.
- **`documents`:** `id` uuid PK; `slug` varchar(100) unique (for example `jp-freelance-act-en`);
  `title` varchar(300); `jurisdiction` (`Country`); `source_url` varchar(500); `source_note`
  varchar(500) (for example "Unofficial English translation. Only the Japanese text is legally
  binding. Public Data License 1.0."); `file_sha256` varchar(64); `created_at` default now().
- **`chunks`:** `id` uuid PK; `document_id` FK documents (on delete cascade); `position` int
  (check `>= 1`); `heading` varchar(200) (for example `"Article 3 (Clear Indication of Terms)"`);
  `text` text; `embedding` `Vector(1024)`; `embedding_model` varchar(100);
  `tsv` `TSVECTOR` **generated always** as
  `to_tsvector('english', coalesce(heading, '') || ' ' || text)` stored
  (SQLAlchemy `Computed(..., persisted=True)`); unique (`document_id`, `position`).
  Indexes: HNSW on `embedding` with `vector_cosine_ops` (`m=16, ef_construction=64`), GIN on `tsv`.
- **`EMBEDDING_DIM: Final = 1024`** in `app/ai/embeddings.py`; checked against the model at
  runtime (`EmbeddingDimensionError` if a vector has a different length).
- **Embedding client** (`app/ai/embeddings.py`), raw `httpx` like the LLM client:
  `class EmbeddingClient(Protocol)`: `model: str`, `embed(texts: Sequence[str]) -> list[list[float]]`.
  `OllamaEmbeddingClient(base_url, model, timeout_seconds, transport=None)` posts to
  `/api/embed` with `{"model", "input": [...], "truncate": true}` and reads `embeddings`.
  Batches of at most 32 texts per request. Errors → `LLMUnavailable` (reuse it).
  `FakeEmbeddingClient` (in `app/ai/testing.py`): deterministic unit vectors of length 1024
  made from a SHA-256 of the text (same text → same vector), for tests without a model.
- **Settings:** `embedding_model: str = "qwen3-embedding:0.6b"` and a factory
  `make_embedding_client(settings)` in `app/ai/factory.py`.

## Who does what

| Step | Who |
| --- | --- |
| `uv add pgvector` | Supervisor |
| Write models, client, settings, tests | Antigravity worker |
| Autogenerate migration `m6 documents and chunks`, add the `CREATE EXTENSION` line at the top of `upgrade()` if autogenerate did not, review, downgrade/upgrade on test, upgrade both DBs | Supervisor |
| Ruff, pytest, `alembic check`; one live embed call with `qwen3-embedding:0.6b` | Supervisor |

---

## Prompt for the worker (send exactly this, with the Design section pasted in)

You are writing code for FreelanceGuard, a Python 3.12 backend managed with uv. You can read and
edit files only. You cannot run commands. Do not try to. Use SQLAlchemy 2.x, `pgvector.sqlalchemy.Vector`,
and `httpx`. Do not invent functions; if you are unsure of a `pgvector` API, use only `Vector(dim)`
and the `cosine_distance` comparator.

**Read first and reuse:** `app/db/models.py`, `app/db/base.py`, `app/config.py`,
`app/ai/factory.py`, `app/ai/testing.py`, `app/ai/llm_client.py` (`LLMUnavailable`),
`app/ai/providers/ollama.py` (the httpx style), `tests/conftest.py`.

[Supervisor: paste the Design section here.]

**Edit or create only these files:**

1. `backend/app/db/models.py` — add `DocumentRow` and `ChunkRow`. Nothing else.
2. `backend/app/ai/embeddings.py` (new) — `EMBEDDING_DIM`, `EmbeddingDimensionError`,
   `EmbeddingClient`, `OllamaEmbeddingClient`.
3. `backend/app/ai/testing.py` — add `FakeEmbeddingClient`. Nothing else changes.
4. `backend/app/config.py` — add `embedding_model`. `backend/app/ai/factory.py` — add
   `make_embedding_client`. `.env.example` — add `EMBEDDING_MODEL=qwen3-embedding:0.6b`.
5. `backend/tests/unit/test_embeddings.py` (`httpx.MockTransport`): request body shape,
   batching (70 texts → 3 requests), wrong dimension → `EmbeddingDimensionError`, HTTP error →
   `LLMUnavailable`, `FakeEmbeddingClient` is deterministic and unit length.
6. `backend/tests/integration/test_chunks_db.py` (`db_session`, `FakeEmbeddingClient`):
   - `test_vector_extension_installed`
   - `test_insert_chunk_and_tsv_is_generated` (`tsv` is not null after flush and refresh)
   - `test_cosine_order` (three chunks; the query vector of chunk B returns B first, using
     `ChunkRow.embedding.cosine_distance(vec)` in `order_by`)
   - `test_full_text_match` (`tsv @@ plainto_tsquery('english', 'payment deadline')` finds the
     chunk whose text says "the payment deadline")
   - `test_position_unique_per_document` (`IntegrityError` in `begin_nested`)
   - `test_delete_document_cascades`

**Rules:** only these files. No `.env`. No real documents yet (fake text only). Ruff must pass.
Do not write the migration. When done, list every file and one line each.

---

## Acceptance checks (supervisor, in `backend/`)

```bash
uv add pgvector
uv run alembic revision --autogenerate -m "m6 documents and chunks"
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg:///freelanceguard_test uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run alembic check
```

Live: embed two fake sentences with `OllamaEmbeddingClient` (`qwen3-embedding:0.6b`); report
the dimension and latency.
