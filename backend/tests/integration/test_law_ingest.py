"""Integration tests for bilingual law document ingestion."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.rag.ingest import file_sha256, ingest_law
from app.ai.rag.law_sections import chunk_sections, parse_law_markdown
from app.ai.rag.sources import NOTE_EN, NOTE_JA, LawSource
from app.ai.testing import FakeEmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country


@pytest.fixture
def fake_law_fixture_path() -> Path:
    return Path(__file__).parents[1] / "fixtures" / "rulebook" / "fake_bilingual_law.md"


def _make_fake_source(tmp_path: Path, fixture_path: Path, *, wrong_hash: bool = False) -> LawSource:
    pdf_path = tmp_path / "mock_fake_law.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 Mock PDF content for test")
    actual_hash = file_sha256(pdf_path)
    return LawSource(
        key="fake-bilingual-law",
        title_en="Sample Act (FAKE — test data only)",
        title_ja="サンプル法（テスト用）",
        jurisdiction=Country.JP,
        source_url="https://example.com/fake-law",
        pdf_path=pdf_path,
        parsed_path=fixture_path,
        pdf_sha256="0" * 64 if wrong_hash else actual_hash,
        noise_lines=frozenset({"Fake Act Header Line"}),
    )


def test_ingest_law_creates_two_documents_with_expected_chunks(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Ingesting a LawSource creates <key>-en and <key>-ja documents with chunk_sections counts."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_fake_source(tmp_path, fake_law_fixture_path)

    doc_en, doc_ja = ingest_law(db_session, embedder, source)

    assert doc_en.slug == "fake-bilingual-law-en"
    assert doc_ja.slug == "fake-bilingual-law-ja"
    assert doc_en.source_note == NOTE_EN
    assert doc_ja.source_note == NOTE_JA
    assert doc_en.file_sha256 == source.pdf_sha256
    assert doc_ja.file_sha256 == source.pdf_sha256

    # Verify chunk counts match chunk_sections
    markdown = fake_law_fixture_path.read_text(encoding="utf-8")
    sections = parse_law_markdown(markdown, noise_lines=source.noise_lines)
    expected_en = chunk_sections(sections, lang="en", max_chars=1500)
    expected_ja = chunk_sections(sections, lang="ja", max_chars=600)

    chunks_en = list(
        db_session.scalars(
            sa.select(ChunkRow).where(ChunkRow.document_id == doc_en.id).order_by(ChunkRow.position)
        )
    )
    chunks_ja = list(
        db_session.scalars(
            sa.select(ChunkRow).where(ChunkRow.document_id == doc_ja.id).order_by(ChunkRow.position)
        )
    )

    assert len(chunks_en) == len(expected_en)
    assert len(chunks_ja) == len(expected_ja)
    assert [c.position for c in chunks_en] == list(range(1, len(expected_en) + 1))
    assert [c.position for c in chunks_ja] == list(range(1, len(expected_ja) + 1))


def test_ingest_law_wrong_hash_raises_value_error(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """A wrong PDF hash raises ValueError and persists no documents."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    bad_source = _make_fake_source(tmp_path, fake_law_fixture_path, wrong_hash=True)

    with pytest.raises(ValueError, match="mismatch"):
        ingest_law(db_session, embedder, bad_source)

    stmt = sa.select(DocumentRow).where(
        DocumentRow.slug.in_(["fake-bilingual-law-en", "fake-bilingual-law-ja"])
    )
    assert list(db_session.scalars(stmt)) == []


def test_reingest_law_replaces_chunks(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """Re-ingesting the same law source replaces previous chunks."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source = _make_fake_source(tmp_path, fake_law_fixture_path)

    # First ingest
    doc_en_1, doc_ja_1 = ingest_law(db_session, embedder, source)
    en_id_1 = doc_en_1.id
    chunks_en_1_count = len(doc_en_1.chunks)

    # Re-ingest
    doc_en_2, doc_ja_2 = ingest_law(db_session, embedder, source)

    # Old document was replaced
    assert doc_en_2.id != en_id_1
    assert len(doc_en_2.chunks) == chunks_en_1_count

    # Check total documents with this slug is still 1 per language
    docs_en = list(
        db_session.scalars(
            sa.select(DocumentRow).where(DocumentRow.slug == "fake-bilingual-law-en")
        )
    )
    docs_ja = list(
        db_session.scalars(
            sa.select(DocumentRow).where(DocumentRow.slug == "fake-bilingual-law-ja")
        )
    )
    assert len(docs_en) == 1
    assert len(docs_ja) == 1
