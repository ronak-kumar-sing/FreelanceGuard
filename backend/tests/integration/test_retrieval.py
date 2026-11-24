"""Integration tests for hybrid retrieval and rulebook storage."""

import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.testing import FakeEmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country
from app.services.markdown_sections import parse_sections
from app.services.retrieval import hybrid_search
from app.services.rulebook_store import add_document


def _load_sample_sections() -> list[tuple[str, str]]:
    """Load and parse sections from sample_rules.md fixture."""
    fixture_dir = Path(__file__).parents[1] / "fixtures" / "rulebook"
    fixture_path = fixture_dir / "sample_rules.md"
    return parse_sections(fixture_path.read_text(encoding="utf-8"))


def test_add_document_creates_chunks(db_session: Session) -> None:
    """add_document persists 10 chunks with positions 1..10 and embedding_model set."""
    sections = _load_sample_sections()
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    doc = add_document(
        db_session,
        embedder,
        slug="test-sample-rules",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Unofficial translation for testing.",
        file_sha256="0" * 64,
        sections=sections,
    )

    assert doc.slug == "test-sample-rules"

    stmt = sa.select(ChunkRow).where(ChunkRow.document_id == doc.id).order_by(ChunkRow.position)
    chunks = list(db_session.scalars(stmt))

    assert len(chunks) == 10
    assert [c.position for c in chunks] == list(range(1, 11))
    assert all(c.embedding_model == embedder.model for c in chunks)
    assert chunks[0].heading == "Article 1 (Purpose)"
    assert chunks[2].heading == "Article 3 (Payment deadline)"
    assert chunks[9].heading == "Article 10 (Reports)"
    assert all(c.tsv is not None for c in chunks)


def test_reingest_replaces_chunks(db_session: Session) -> None:
    """Re-ingesting a document with the same slug deletes old chunks and inserts new ones."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    sections_initial = [
        ("Article 1", "Initial text one."),
        ("Article 2", "Initial text two."),
        ("Article 3", "Initial text three."),
    ]

    add_document(
        db_session,
        embedder,
        slug="reingest-test-slug",
        title="Initial Document",
        jurisdiction=Country.JP,
        source_url="https://example.com/v1",
        source_note="V1 note",
        file_sha256="1" * 64,
        sections=sections_initial,
    )

    doc_reingest = add_document(
        db_session,
        embedder,
        slug="reingest-test-slug",
        title="Updated Document",
        jurisdiction=Country.JP,
        source_url="https://example.com/v2",
        source_note="V2 note",
        file_sha256="2" * 64,
        sections=[("New Article", "Replacement single chunk text.")],
    )

    stmt = (
        sa.select(ChunkRow)
        .where(ChunkRow.document_id == doc_reingest.id)
        .order_by(ChunkRow.position)
    )
    chunks = list(db_session.scalars(stmt))

    assert len(chunks) == 1
    assert chunks[0].heading == "New Article"
    assert chunks[0].position == 1
    assert chunks[0].text == "Replacement single chunk text."


def test_keyword_query_finds_exact_words(db_session: Session) -> None:
    """Exact keyword search for 'sixty days' ranks Article 3 first."""
    sections = _load_sample_sections()
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="keyword-test-rules",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Test note",
        file_sha256="3" * 64,
        sections=sections,
    )

    hits = hybrid_search(db_session, embedder, "sixty days")

    assert len(hits) > 0
    assert hits[0].heading == "Article 3 (Payment deadline)"
    assert hits[0].keyword_rank == 1


def test_jurisdiction_filter(db_session: Session) -> None:
    """Search hits respect the requested jurisdiction filter."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="rules-jp",
        title="Japan Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/jp",
        source_note="JP Note",
        file_sha256="4" * 64,
        sections=[("Notice Clause", "Advance cancellation notice is mandatory.")],
    )
    add_document(
        db_session,
        embedder,
        slug="rules-in",
        title="India Rules",
        jurisdiction=Country.IN,
        source_url="https://example.com/in",
        source_note="IN Note",
        file_sha256="5" * 64,
        sections=[("Notice Clause", "Advance cancellation notice is mandatory.")],
    )

    jp_hits = hybrid_search(db_session, embedder, "notice", jurisdiction=Country.JP)
    assert len(jp_hits) > 0
    assert all(hit.document_slug == "rules-jp" for hit in jp_hits)

    in_hits = hybrid_search(db_session, embedder, "notice", jurisdiction=Country.IN)
    assert len(in_hits) > 0
    assert all(hit.document_slug == "rules-in" for hit in in_hits)


def test_other_embedding_model_is_ignored(db_session: Session) -> None:
    """A chunk with another embedding_model never appears in the vector list."""
    embedder = FakeEmbeddingClient(model="model-alpha")

    add_document(
        db_session,
        embedder,
        slug="doc-alpha",
        title="Alpha Doc",
        jurisdiction=Country.JP,
        source_url="https://example.com/alpha",
        source_note="Alpha note",
        file_sha256="6" * 64,
        sections=[
            ("Article 1", "Alpha document standard text."),
            ("Article 2", "Payment procedures and guidelines."),
        ],
    )

    doc_beta = DocumentRow(
        slug="doc-beta",
        title="Beta Doc",
        jurisdiction=Country.JP,
        source_url="https://example.com/beta",
        source_note="Beta note",
        file_sha256="7" * 64,
    )
    db_session.add(doc_beta)
    db_session.flush()

    query = "guidelines"
    query_vec = embedder.embed([query])[0]

    # Create chunk with identical vector (distance 0.0) but another model
    other_chunk = ChunkRow(
        document=doc_beta,
        document_id=doc_beta.id,
        position=1,
        heading="Article Beta",
        text="Unrelated content without keyword matches.",
        embedding=query_vec,
        embedding_model="model-beta",
    )
    db_session.add(other_chunk)
    db_session.flush()

    hits = hybrid_search(db_session, embedder, query)

    # other_chunk has vector distance 0.0, but because its model is model-beta,
    # it must never appear in the vector list
    vector_hit_ids = [hit.chunk_id for hit in hits if hit.vector_rank is not None]
    assert other_chunk.id not in vector_hit_ids
    assert all(hit.chunk_id != other_chunk.id for hit in hits)


def test_empty_query_raises(db_session: Session) -> None:
    """An empty or whitespace-only search query raises ValueError."""
    embedder = FakeEmbeddingClient()

    with pytest.raises(ValueError, match="empty"):
        hybrid_search(db_session, embedder, "")

    with pytest.raises(ValueError, match="empty"):
        hybrid_search(db_session, embedder, "   \t\n  ")


def test_hit_has_ranks_and_source_note(db_session: Session) -> None:
    """SearchHit contains component ranks, document source_note, and citation_id."""
    sections = _load_sample_sections()
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="sample-rules-citation",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Ministry reference note for freelance protection.",
        file_sha256="8" * 64,
        sections=sections,
    )

    hits = hybrid_search(db_session, embedder, "sixty days")
    assert len(hits) > 0

    hit = hits[0]
    assert isinstance(hit.chunk_id, uuid.UUID)
    assert hit.document_slug == "sample-rules-citation"
    assert hit.document_title == "Sample Freelance Rules"
    assert hit.source_note == "Ministry reference note for freelance protection."
    assert hit.heading == "Article 3 (Payment deadline)"
    assert "sixty days" in hit.text
    assert isinstance(hit.score, float)
    assert hit.score > 0.0
    assert hit.keyword_rank == 1
    assert hit.position == 3
    assert hit.citation_id == "sample-rules-citation#3"


def test_vector_hits_returned_without_keyword_match(db_session: Session) -> None:
    """A query with no keyword match still returns vector hits."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="vector-only-test",
        title="Vector Only Test Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/vector-only",
        source_note="Test note for vector-only retrieval.",
        file_sha256="9" * 64,
        sections=[
            ("Article 1", "Standard provisions regarding freelancer contracts."),
            ("Article 2", "Payment must be settled within the agreed deadline."),
        ],
    )

    hits = hybrid_search(db_session, embedder, "zzqx unmatched")

    assert len(hits) > 0
    assert all(hit.keyword_rank is None for hit in hits)
    assert all(hit.vector_rank is not None for hit in hits)


def test_keyword_matches_any_word(db_session: Session) -> None:
    """A full question with one matching word receives a keyword_rank under any-word matching."""
    sections = _load_sample_sections()
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="keyword-any-word-test",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Test note",
        file_sha256="a" * 64,
        sections=sections,
    )

    query = "How many days does the business have to pay the freelancer?"
    hits = hybrid_search(db_session, embedder, query, k=10)

    assert len(hits) > 0
    art3_hits = [h for h in hits if h.heading == "Article 3 (Payment deadline)"]
    assert len(art3_hits) > 0
    assert art3_hits[0].keyword_rank is not None


def test_stopword_query_still_returns_vector_hits(db_session: Session) -> None:
    """A query of only stop words gives an empty tsquery; vector hits are returned."""
    sections = _load_sample_sections()
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    add_document(
        db_session,
        embedder,
        slug="stopword-query-test",
        title="Sample Freelance Rules",
        jurisdiction=Country.JP,
        source_url="https://example.com/rules",
        source_note="Test note",
        file_sha256="b" * 64,
        sections=sections,
    )

    query = "what is the which are"
    hits = hybrid_search(db_session, embedder, query)

    assert len(hits) > 0
    assert all(hit.vector_rank is not None for hit in hits)
    assert all(hit.keyword_rank is None for hit in hits)
