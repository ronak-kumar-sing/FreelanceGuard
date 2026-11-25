"""Integration tests for rulebook retrieval and citation resolution."""

import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.rag.ingest import ingest_law, ingest_markdown
from app.ai.rag.sources import IN_GOOD_PRACTICE, LawSource, file_sha256
from app.ai.testing import FakeEmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country
from app.domain.rulebook import CheckStatus, RuleCheck
from app.services.retrieval import SearchHit
from app.services.rulebook_retrieval import (
    binding_ja_text,
    matches_expected,
    retrieve_for_check,
)


@pytest.fixture
def fake_law_fixture_path() -> Path:
    return Path(__file__).parents[1] / "fixtures" / "rulebook" / "fake_bilingual_law.md"


def _make_fake_source(tmp_path: Path, fixture_path: Path) -> LawSource:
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
        pdf_sha256=actual_hash,
        noise_lines=frozenset({"Fake Act Header Line"}),
    )


def test_ingest_markdown_real_india_file(db_session: Session) -> None:
    """Ingesting the real India markdown file creates 5 chunks with IN-1..IN-5 headings."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    doc = ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)

    assert doc.slug == IN_GOOD_PRACTICE.key
    assert doc.jurisdiction == Country.IN
    assert doc.title == IN_GOOD_PRACTICE.title
    assert doc.file_sha256 == file_sha256(IN_GOOD_PRACTICE.path)

    chunks = list(
        db_session.scalars(
            sa.select(ChunkRow).where(ChunkRow.document_id == doc.id).order_by(ChunkRow.position)
        )
    )
    assert len(chunks) == 5
    for i, chunk in enumerate(chunks, start=1):
        assert chunk.position == i
        assert chunk.heading is not None
        assert chunk.heading.startswith(f"IN-{i} ")


def test_reingest_markdown_replaces_chunks(db_session: Session) -> None:
    """Re-ingesting the India markdown file replaces existing document and chunks."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")

    doc1 = ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)
    doc1_id = doc1.id

    doc2 = ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)
    assert doc2.id != doc1_id
    assert len(doc2.chunks) == 5

    docs = list(
        db_session.scalars(sa.select(DocumentRow).where(DocumentRow.slug == IN_GOOD_PRACTICE.key))
    )
    assert len(docs) == 1


def test_retrieve_for_check_returns_at_most_k_hits_from_right_jurisdiction(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """retrieve_for_check returns at most k hits filtered to the requested jurisdiction."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    ingest_markdown(db_session, embedder, IN_GOOD_PRACTICE)
    source_jp = _make_fake_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source_jp)

    check_in = RuleCheck(
        id="IN-SCOPE",
        title="Certain scope",
        status=CheckStatus.PASS,
        detail="detail",
        query="agreement meaning not certain is void scope",
        expected_heading=r"^IN-1 ",
    )
    hits_in = retrieve_for_check(db_session, embedder, check_in, jurisdiction=Country.IN, k=3)
    assert 1 <= len(hits_in) <= 3
    assert all(h.document_slug == "in-good-practice" for h in hits_in)

    check_jp = RuleCheck(
        id="JP-SCOPE",
        title="Details of the work in writing",
        status=CheckStatus.PASS,
        detail="detail",
        query="clearly indicate the details of the work to be performed in writing",
        expected_heading=r"^(Article 3\b|第3条)",
    )
    hits_jp = retrieve_for_check(db_session, embedder, check_jp, jurisdiction=Country.JP, k=2)
    assert 1 <= len(hits_jp) <= 2
    assert all(h.document_slug.startswith("fake-bilingual-law") for h in hits_jp)


def test_matches_expected_true_and_false_cases() -> None:
    """matches_expected correctly checks heading against expected_heading regex."""
    check_jp = RuleCheck(
        id="JP-SCOPE",
        title="Details of the work in writing",
        status=CheckStatus.PASS,
        detail="",
        query="",
        expected_heading=r"^(Article 3\b|第3条)",
    )
    check_in = RuleCheck(
        id="IN-SCOPE",
        title="Certain scope",
        status=CheckStatus.PASS,
        detail="",
        query="",
        expected_heading=r"^IN-1 ",
    )

    def _hit(heading: str | None) -> SearchHit:
        return SearchHit(
            chunk_id=uuid.uuid4(),
            document_slug="test-slug",
            document_title="test-title",
            source_note="note",
            heading=heading,
            text="text",
            score=0.5,
            vector_rank=1,
            keyword_rank=1,
            position=1,
        )

    # True cases
    assert matches_expected(_hit("Article 3 (Delivery of Documents)"), check_jp) is True
    assert matches_expected(_hit("Article 3"), check_jp) is True
    assert matches_expected(_hit("第3条（書面の交付）"), check_jp) is True
    assert matches_expected(_hit("第3条"), check_jp) is True
    assert matches_expected(_hit("IN-1 Clear scope (Indian Contract Act, 1872)"), check_in) is True

    # False cases
    assert matches_expected(_hit("Article 4 (Payment Due Date)"), check_jp) is False
    assert matches_expected(_hit("Article 30 (Other matters)"), check_jp) is False
    assert matches_expected(_hit("第4条（支払期日）"), check_jp) is False
    assert matches_expected(_hit(None), check_jp) is False
    assert matches_expected(_hit(""), check_jp) is False
    assert matches_expected(_hit("IN-2 Agreed fee"), check_in) is False
    assert matches_expected(_hit(None), check_in) is False


def test_binding_ja_text_returns_japanese_text_and_none_for_unknown(
    db_session: Session,
    tmp_path: Path,
    fake_law_fixture_path: Path,
) -> None:
    """binding_ja_text resolves Article N heading to 第N条 Japanese text, or None."""
    embedder = FakeEmbeddingClient(model="fake-embed-v1")
    source_jp = _make_fake_source(tmp_path, fake_law_fixture_path)
    ingest_law(db_session, embedder, source_jp)

    text_4 = binding_ja_text(
        db_session, "Article 4 (Payment Due Date)", doc_slug="fake-bilingual-law-ja"
    )
    assert text_4 is not None
    assert "第四条" in text_4
    assert "六十日以内" in text_4

    text_1 = binding_ja_text(db_session, "Article 1 (Purpose)", doc_slug="fake-bilingual-law-ja")
    assert text_1 is not None
    assert "第一条" in text_1

    # Unknown article number returns None
    assert (
        binding_ja_text(db_session, "Article 999 (Nonexistent)", doc_slug="fake-bilingual-law-ja")
        is None
    )

    # Non-article headings return None
    assert (
        binding_ja_text(db_session, "Supplementary Provisions", doc_slug="fake-bilingual-law-ja")
        is None
    )
    assert binding_ja_text(db_session, "IN-1 Clear scope", doc_slug="fake-bilingual-law-ja") is None
