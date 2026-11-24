"""Hybrid search service combining vector cosine similarity and PostgreSQL full-text search."""

import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country
from app.domain.rrf import rrf_merge


@dataclass(frozen=True, slots=True)
class SearchHit:
    """A single retrieved chunk from hybrid search with RRF score and component ranks."""

    chunk_id: uuid.UUID
    document_slug: str
    document_title: str
    source_note: str
    heading: str | None
    text: str
    score: float
    vector_rank: int | None
    keyword_rank: int | None
    position: int = 1

    @property
    def citation_id(self) -> str:
        """Citation identifier for the chunk (e.g. slug#position)."""
        return f"{self.document_slug}#{self.position}"


def hybrid_search(
    session: Session,
    embedder: EmbeddingClient,
    query: str,
    *,
    jurisdiction: Country | None = None,
    k: int = 5,
    candidates: int = 20,
) -> list[SearchHit]:
    """Perform hybrid retrieval over document chunks using vector and keyword search merged via RRF.

    Args:
        session: Active SQLAlchemy session.
        embedder: Embedding client used to encode query and filter matching model chunks.
        query: User search query string.
        jurisdiction: Optional country code to filter documents.
        k: Maximum number of search hits to return.
        candidates: Candidate limit for each retrieval branch (vector and keyword).

    Returns:
        List of SearchHit instances sorted by RRF score descending.

    Raises:
        ValueError: If query is empty or contains only whitespace.
    """
    if not query or not query.strip():
        raise ValueError("Search query cannot be empty")

    # 1. Vector retrieval branch
    query_vec = embedder.embed([query])[0]
    vector_stmt = (
        sa.select(ChunkRow)
        .join(DocumentRow, ChunkRow.document_id == DocumentRow.id)
        .options(sa.orm.contains_eager(ChunkRow.document))
        .where(ChunkRow.embedding_model == embedder.model)
    )
    if jurisdiction is not None:
        vector_stmt = vector_stmt.where(DocumentRow.jurisdiction == jurisdiction)

    vector_stmt = vector_stmt.order_by(ChunkRow.embedding.cosine_distance(query_vec)).limit(
        candidates
    )
    vector_chunks = list(session.scalars(vector_stmt))

    # 2. Keyword full-text retrieval branch
    tsquery = sa.cast(
        sa.func.replace(sa.cast(sa.func.plainto_tsquery("english", query), sa.Text), "&", "|"),
        TSQUERY,
    )
    keyword_stmt = (
        sa.select(ChunkRow)
        .join(DocumentRow, ChunkRow.document_id == DocumentRow.id)
        .options(sa.orm.contains_eager(ChunkRow.document))
        .where(
            ChunkRow.embedding_model == embedder.model,
            ChunkRow.tsv.op("@@")(tsquery),
        )
    )
    if jurisdiction is not None:
        keyword_stmt = keyword_stmt.where(DocumentRow.jurisdiction == jurisdiction)

    keyword_stmt = keyword_stmt.order_by(sa.func.ts_rank_cd(ChunkRow.tsv, tsquery).desc()).limit(
        candidates
    )
    keyword_chunks = list(session.scalars(keyword_stmt))

    # 3. Reciprocal Rank Fusion merge
    vector_ids = [c.id for c in vector_chunks]
    keyword_ids = [c.id for c in keyword_chunks]
    merged = rrf_merge([vector_ids, keyword_ids])
    top_merged = merged[:k]

    vector_ranks = {c.id: rank for rank, c in enumerate(vector_chunks, start=1)}
    keyword_ranks = {c.id: rank for rank, c in enumerate(keyword_chunks, start=1)}
    chunks_by_id = {c.id: c for c in vector_chunks}
    chunks_by_id.update({c.id: c for c in keyword_chunks})

    hits: list[SearchHit] = []
    for chunk_id, score in top_merged:
        chunk = chunks_by_id[chunk_id]
        hits.append(
            SearchHit(
                chunk_id=chunk.id,
                document_slug=chunk.document.slug,
                document_title=chunk.document.title,
                source_note=chunk.document.source_note,
                heading=chunk.heading,
                text=chunk.text,
                score=score,
                vector_rank=vector_ranks.get(chunk_id),
                keyword_rank=keyword_ranks.get(chunk_id),
                position=chunk.position,
            )
        )

    return hits
