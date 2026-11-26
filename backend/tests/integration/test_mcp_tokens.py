"""Integration tests for MCP tokens service."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.db.seed import CLIENT_ID, FREELANCER_ID, seed_users
from app.services.mcp_tokens import (
    create_token,
    hash_token,
    resolve_token,
    revoke_token,
)

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def seed(db_session: Session) -> None:
    """Ensure seed users exist."""
    seed_users(db_session)


def test_plain_token_prefix_and_not_stored_in_row(db_session: Session) -> None:
    """Plain token starts with dgp_ and is not stored in the database row."""
    row, token = create_token(db_session, user_id=CLIENT_ID, name="Laptop", now=NOW)

    assert token.startswith("dgp_")
    # Verify prefix is the 8 characters after dgp_
    assert row.prefix == token[4:12]
    assert len(row.prefix) == 8

    # Verify plain token is never stored in any column
    for col in row.__table__.columns:
        val = getattr(row, col.name)
        assert val != token

    # Token hash matches SHA-256 of plain token
    assert row.token_hash == hash_token(token)
    assert token not in repr(row)


def test_resolve_token_fresh(db_session: Session) -> None:
    """resolve_token succeeds for a fresh token."""
    row, token = create_token(db_session, user_id=CLIENT_ID, name="Desktop", now=NOW)

    resolved = resolve_token(db_session, token, now=NOW)
    assert resolved is not None
    assert resolved.id == row.id
    assert resolved.user_id == CLIENT_ID
    assert resolved.scopes == ["deals:read", "drafts:write"]


def test_resolve_token_returns_none_for_invalid_cases(db_session: Session) -> None:
    """resolve_token returns None for wrong, revoked, expired, prefix-less, or long tokens."""
    row, token = create_token(db_session, user_id=CLIENT_ID, name="Phone", now=NOW)

    # 1. Wrong token
    wrong_token = "dgp_" + "x" * 32
    assert resolve_token(db_session, wrong_token, now=NOW) is None

    # 2. Missing dgp_ prefix
    no_prefix = token.removeprefix("dgp_")
    assert resolve_token(db_session, no_prefix, now=NOW) is None

    # 3. 500-character string
    long_token = "dgp_" + "y" * 500
    assert resolve_token(db_session, long_token, now=NOW) is None

    # 4. Expired token (expires_at <= now)
    assert resolve_token(db_session, token, now=row.expires_at) is None
    assert resolve_token(db_session, token, now=row.expires_at + timedelta(seconds=1)) is None

    # 5. Revoked token
    revoke_token(db_session, user_id=CLIENT_ID, token_id=row.id, now=NOW)
    assert resolve_token(db_session, token, now=NOW) is None


def test_max_active_tokens_limit_and_revocation(db_session: Session) -> None:
    """User cannot exceed 5 active tokens, but revoking one allows a 6th."""
    created = []
    for i in range(5):
        r, t = create_token(db_session, user_id=CLIENT_ID, name=f"Device {i}", now=NOW)
        created.append(r)

    # Attempting a 6th active token raises ValueError
    with pytest.raises(ValueError, match="already have 5 active MCP tokens; revoke one first"):
        create_token(db_session, user_id=CLIENT_ID, name="Device 5", now=NOW)

    # Revoke one active token
    revoke_token(db_session, user_id=CLIENT_ID, token_id=created[0].id, now=NOW)

    # Creating a 6th token now succeeds
    r6, t6 = create_token(db_session, user_id=CLIENT_ID, name="Device 5", now=NOW)
    assert r6 is not None
    assert r6.name == "Device 5"


def test_another_user_revoke_raises_lookup_error(db_session: Session) -> None:
    """Revoking a token owned by another user raises LookupError."""
    row, _ = create_token(db_session, user_id=FREELANCER_ID, name="Freelancer Mac", now=NOW)

    with pytest.raises(LookupError, match="MCP token not found"):
        revoke_token(db_session, user_id=CLIENT_ID, token_id=row.id, now=NOW)


def test_revoking_twice_is_fine(db_session: Session) -> None:
    """Revoking an already revoked token returns the row unchanged."""
    row, _ = create_token(db_session, user_id=CLIENT_ID, name="Test Device", now=NOW)

    first = revoke_token(db_session, user_id=CLIENT_ID, token_id=row.id, now=NOW)
    assert first.revoked_at == NOW

    later = NOW + timedelta(minutes=10)
    second = revoke_token(db_session, user_id=CLIENT_ID, token_id=row.id, now=later)
    assert second.id == first.id
    assert second.revoked_at == NOW
