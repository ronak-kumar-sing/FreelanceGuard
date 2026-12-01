"""Ingest law and reference documents into the FreelanceGuard rulebook store."""

import logging
import sys

from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.factory import make_embedding_client
from app.ai.rag.law_sections import chunk_sections, parse_law_markdown
from app.ai.rag.sources import (
    NOTE_EN,
    NOTE_JA,
    SOURCES,
    LawSource,
    MarkdownSource,
    file_sha256,
)
from app.config import get_settings
from app.db.models import DocumentRow
from app.db.session import make_engine, make_session_factory
from app.services.markdown_sections import parse_sections
from app.services.rulebook_store import add_document

logger = logging.getLogger(__name__)


def ingest_law(
    session: Session,
    embedder: EmbeddingClient,
    source: LawSource,
) -> tuple[DocumentRow, DocumentRow]:
    """Ingest a bilingual law source into the rulebook database.

    Verifies the source PDF SHA-256 hash, parses the markdown into sections,
    chunks them for English and Japanese, and creates two DocumentRow records.
    Does not commit the transaction.

    Args:
        session: Active SQLAlchemy session.
        embedder: Embedding client for vector embeddings.
        source: LawSource configuration.

    Returns:
        A tuple of (doc_en, doc_ja) DocumentRow instances.

    Raises:
        ValueError: If source PDF SHA-256 does not match source.pdf_sha256.
    """
    actual_hash = file_sha256(source.pdf_path)
    if actual_hash != source.pdf_sha256:
        raise ValueError(
            f"PDF SHA-256 mismatch for {source.key}: "
            f"expected {source.pdf_sha256}, got {actual_hash}"
        )

    markdown = source.parsed_path.read_text(encoding="utf-8")
    sections = parse_law_markdown(markdown, noise_lines=source.noise_lines)
    logger.info("Parsed %d law sections for %s", len(sections), source.key)

    en_chunks = chunk_sections(sections, lang="en", max_chars=1500)
    ja_chunks = chunk_sections(sections, lang="ja", max_chars=600)
    logger.info(
        "Prepared %d EN chunks and %d JA chunks for %s",
        len(en_chunks),
        len(ja_chunks),
        source.key,
    )

    doc_en = add_document(
        session,
        embedder,
        slug=f"{source.key}-en",
        title=source.title_en,
        jurisdiction=source.jurisdiction,
        source_url=source.source_url,
        source_note=NOTE_EN,
        file_sha256=source.pdf_sha256,
        sections=en_chunks,
    )

    doc_ja = add_document(
        session,
        embedder,
        slug=f"{source.key}-ja",
        title=source.title_ja,
        jurisdiction=source.jurisdiction,
        source_url=source.source_url,
        source_note=NOTE_JA,
        file_sha256=source.pdf_sha256,
        sections=ja_chunks,
    )

    return doc_en, doc_ja


def ingest_markdown(
    session: Session,
    embedder: EmbeddingClient,
    source: MarkdownSource,
) -> DocumentRow:
    """Ingest a Markdown reference document into the rulebook database.

    Reads the markdown file, parses sections on '## ' headings,
    computes the file's SHA-256 hash, and creates a DocumentRow record.
    Does not commit the transaction.

    Args:
        session: Active SQLAlchemy session.
        embedder: Embedding client for vector embeddings.
        source: MarkdownSource configuration.

    Returns:
        The newly created DocumentRow instance.
    """
    sha = file_sha256(source.path)
    content = source.path.read_text(encoding="utf-8")
    sections = parse_sections(content)
    logger.info("Parsed %d markdown sections for %s", len(sections), source.key)

    doc = add_document(
        session,
        embedder,
        slug=source.key,
        title=source.title,
        jurisdiction=source.jurisdiction,
        source_url=source.source_url,
        source_note=source.source_note,
        file_sha256=sha,
        sections=sections,
    )
    return doc


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for law and markdown reference ingestion."""
    if argv is None:
        argv = sys.argv[1:]

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if not argv:
        logger.error("Usage: python -m app.ai.rag.ingest <source_key>")
        return 2

    key = argv[0]
    if key not in SOURCES:
        logger.error("Unknown source key: %s (available: %s)", key, list(SOURCES.keys()))
        return 2

    source = SOURCES[key]
    settings = get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    embedder = make_embedding_client(settings)

    with session_factory() as session:
        if isinstance(source, LawSource):
            doc_en, doc_ja = ingest_law(session, embedder, source)
            session.commit()
            logger.info(
                "Successfully ingested %s: EN '%s' (%d chunks), JA '%s' (%d chunks)",
                source.key,
                doc_en.slug,
                len(doc_en.chunks),
                doc_ja.slug,
                len(doc_ja.chunks),
            )
        elif isinstance(source, MarkdownSource):
            doc = ingest_markdown(session, embedder, source)
            session.commit()
            logger.info(
                "Successfully ingested %s: '%s' (%d chunks)",
                source.key,
                doc.slug,
                len(doc.chunks),
            )
        else:
            logger.error("Unsupported source type: %s", type(source))
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
