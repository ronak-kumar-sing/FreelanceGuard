"""Service functions for MCP personal access token lifecycle."""

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import McpTokenRow

logger = logging.getLogger(__name__)

TOKEN_PREFIX: Final = "dgp_"
TOKEN_DAYS: Final = 30
MAX_ACTIVE_TOKENS: Final = 5


def hash_token(token: str) -> str:
    """Return the SHA-256 hexadecimal digest of the given token."""
    return hashlib.sha256(token.encode("utf-8", errors="surrogatepass")).hexdigest()


def create_token(
    session: Session,
    *,
    user_id: UUID,
    name: str,
    now: datetime,
) -> tuple[McpTokenRow, str]:
    """Create a new MCP personal access token for a user.

    Returns a tuple of (McpTokenRow, plain_token). The plain token is returned only once
    and is never stored in the database.
    """
    cleaned_name = name.strip()
    if not (1 <= len(cleaned_name) <= 60):
        raise ValueError("Token name must be between 1 and 60 characters")

    active_stmt = (
        select(sa.func.count())
        .select_from(McpTokenRow)
        .where(
            McpTokenRow.user_id == user_id,
            McpTokenRow.revoked_at.is_(None),
            McpTokenRow.expires_at > now,
        )
    )
    active_count = session.execute(active_stmt).scalar_one()
    if active_count >= MAX_ACTIVE_TOKENS:
        raise ValueError("You already have 5 active MCP tokens; revoke one first")

    raw_secret = secrets.token_urlsafe(32)
    plain_token = f"{TOKEN_PREFIX}{raw_secret}"
    t_hash = hash_token(plain_token)
    prefix = raw_secret[:8]
    expires_at = now + timedelta(days=TOKEN_DAYS)

    row = McpTokenRow(
        id=uuid.uuid4(),
        user_id=user_id,
        name=cleaned_name,
        token_hash=t_hash,
        prefix=prefix,
        scopes=["deals:read", "drafts:write"],
        created_at=now,
        expires_at=expires_at,
        revoked_at=None,
    )
    session.add(row)
    session.flush()

    logger.info("Created MCP token %s for user %s", row.id, user_id)
    return row, plain_token


def list_tokens(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
) -> list[McpTokenRow]:
    """List all MCP personal access tokens for the given user, newest first."""
    stmt = (
        select(McpTokenRow)
        .where(McpTokenRow.user_id == user_id)
        .order_by(McpTokenRow.created_at.desc())
    )
    return list(session.execute(stmt).scalars().all())


def revoke_token(
    session: Session,
    *,
    user_id: UUID,
    token_id: UUID,
    now: datetime,
) -> McpTokenRow:
    """Revoke an MCP personal access token owned by the user.

    Raises LookupError if the token does not exist or belongs to another user.
    """
    row = session.get(McpTokenRow, token_id)
    if row is None or row.user_id != user_id:
        raise LookupError("MCP token not found")

    if row.revoked_at is None:
        row.revoked_at = now
        session.flush()
        logger.info("Revoked MCP token %s for user %s", token_id, user_id)

    return row


def resolve_token(
    session: Session,
    token: str,
    now: datetime,
) -> McpTokenRow | None:
    """Resolve an MCP token to its database row if valid and active.

    Returns None if the token does not start with dgp_, exceeds 200 characters,
    is revoked, or is expired. Never raises for a bad token.
    """
    if not isinstance(token, str):
        return None
    if not token.startswith(TOKEN_PREFIX):
        return None
    if len(token) > 200:
        return None

    t_hash = hash_token(token)
    stmt = select(McpTokenRow).where(McpTokenRow.token_hash == t_hash)
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        return None
    if row.revoked_at is not None:
        return None
    if row.expires_at <= now:
        return None

    return row
