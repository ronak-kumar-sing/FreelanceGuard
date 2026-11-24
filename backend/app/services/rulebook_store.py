"""Store service for ingesting rulebook documents and their vector/FTS chunks."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country


def add_document(
    session: Session,
    embedder: EmbeddingClient,
    *,
    slug: str,
    title: str,
    jurisdiction: Country,
    source_url: str,
    source_note: str,
    file_sha256: str,
    sections: Sequence[tuple[str, str]],
) -> DocumentRow:
    """Ingest a reference document and generate vector embeddings for its sections.

    One chunk is created per (heading, text) section with position starting at 1.
    All embeddings are computed in a single batched call. If a document with the
    given slug already exists, it is deleted first (re-ingest).
    Does not commit the transaction.

    Args:
        session: Active SQLAlchemy session.
        embedder: Embedding client for generating chunk vectors.
        slug: Unique identifier for the document.
        title: Human-readable document title.
        jurisdiction: Country jurisdiction code.
        source_url: Source URL of the document.
        source_note: Editorial or citation note.
        file_sha256: SHA-256 hash of the source file.
        sections: Sequence of (heading, text) section tuples.

    Returns:
        The newly created DocumentRow instance.
    """
    stmt = sa.select(DocumentRow).where(DocumentRow.slug == slug)
    existing = session.scalars(stmt).first()
    if existing is not None:
        session.delete(existing)
        session.flush()

    doc = DocumentRow(
        slug=slug,
        title=title,
        jurisdiction=jurisdiction,
        source_url=source_url,
        source_note=source_note,
        file_sha256=file_sha256,
    )
    session.add(doc)
    session.flush()

    if sections:
        texts_to_embed = [f"{heading}\n{text}" if heading else text for heading, text in sections]
        embeddings = embedder.embed(texts_to_embed)

        chunks = [
            ChunkRow(
                document=doc,
                document_id=doc.id,
                position=pos,
                heading=heading,
                text=text,
                embedding=emb,
                embedding_model=embedder.model,
            )
            for pos, ((heading, text), emb) in enumerate(
                zip(sections, embeddings, strict=True), start=1
            )
        ]
        session.add_all(chunks)
        session.flush()

    return doc
