"""Retrieval service for rulebook compliance checks and statutory citations."""

import re

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.db.models import ChunkRow, DocumentRow
from app.domain.country import Country
from app.domain.rulebook import RuleCheck
from app.services.retrieval import SearchHit, hybrid_search


def retrieve_for_check(
    session: Session,
    embedder: EmbeddingClient,
    check: RuleCheck,
    *,
    jurisdiction: Country,
    k: int = 3,
) -> list[SearchHit]:
    """Retrieve top-k search hits for a rule check using hybrid search.

    Args:
        session: Active SQLAlchemy session.
        embedder: Embedding client for vector embeddings.
        check: RuleCheck containing retrieval query.
        jurisdiction: Country jurisdiction filter.
        k: Maximum number of search hits to return (default 3).

    Returns:
        List of SearchHit instances for the given check.
    """
    return hybrid_search(session, embedder, check.query, jurisdiction=jurisdiction, k=k)


def matches_expected(hit: SearchHit, check: RuleCheck) -> bool:
    """Check if a search hit matches the expected heading regex of the rule check.

    Args:
        hit: Retrieved search hit.
        check: RuleCheck with expected_heading pattern.

    Returns:
        True if hit.heading matches check.expected_heading, False otherwise.
    """
    if not hit.heading:
        return False
    return bool(re.search(check.expected_heading, hit.heading))


def binding_ja_text(
    session: Session,
    article_heading: str,
    *,
    doc_slug: str | None = None,
) -> str | None:
    """Find legally binding Japanese text for an article reference.

    For an article heading like 'Article 4 ...', finds the text of the first
    chunk (lowest position) of the Japanese law document whose heading starts
    with '第4条'.

    Args:
        session: Active SQLAlchemy session.
        article_heading: Heading from an English hit (e.g. 'Article 4 ...').
        doc_slug: Optional specific document slug. If omitted, defaults to
            searching documents ending with '-ja', prioritizing 'jp-freelance-act-ja'.

    Returns:
        First chunk text starting with 第N条, or None if not found or unparseable.
    """
    m = re.match(r"^(?:Article\s+|第)(\d+)(?:\b|条)", article_heading)
    if not m:
        return None

    art_num = m.group(1)
    prefix = f"第{art_num}条"

    stmt = (
        sa.select(ChunkRow.text)
        .join(DocumentRow, ChunkRow.document_id == DocumentRow.id)
        .where(ChunkRow.heading.startswith(prefix))
    )

    if doc_slug is not None:
        stmt = stmt.where(DocumentRow.slug == doc_slug).order_by(ChunkRow.position.asc())
    else:
        stmt = stmt.where(DocumentRow.slug.endswith("-ja")).order_by(
            sa.case((DocumentRow.slug == "jp-freelance-act-ja", 0), else_=1),
            ChunkRow.position.asc(),
        )

    return session.scalars(stmt.limit(1)).first()
