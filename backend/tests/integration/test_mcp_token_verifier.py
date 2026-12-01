"""Integration tests for FreelanceGuardTokenVerifier."""

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.db.seed import CLIENT_ID, seed_users
from app.mcp_server.auth import FreelanceGuardTokenVerifier
from app.services.mcp_tokens import create_token, revoke_token

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def seed(db_session: Session) -> None:
    """Ensure seed users exist."""
    seed_users(db_session)


def test_verifier_good_token_and_bad_token(db_session: Session) -> None:
    """FreelanceGuardTokenVerifier returns AccessToken for valid token and None for invalid."""
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    verifier = FreelanceGuardTokenVerifier(session_factory, clock=lambda: NOW)

    row, token = create_token(db_session, user_id=CLIENT_ID, name="Laptop", now=NOW)
    db_session.commit()

    # Good token gives subject == str(user_id) and scopes
    access_token = asyncio.run(verifier.verify_token(token))
    assert access_token is not None
    assert access_token.token == token
    assert access_token.subject == str(CLIENT_ID)
    assert access_token.scopes == ["deals:read", "drafts:write"]
    assert access_token.client_id == "freelanceguard-pat"
    assert access_token.expires_at == int(row.expires_at.timestamp())

    # Bad token gives None
    assert asyncio.run(verifier.verify_token("fgp_invalid_token")) is None
    assert asyncio.run(verifier.verify_token("invalid_prefix_12345")) is None

    # Revoked token gives None
    revoke_token(db_session, user_id=CLIENT_ID, token_id=row.id, now=NOW)
    db_session.commit()
    assert asyncio.run(verifier.verify_token(token)) is None
