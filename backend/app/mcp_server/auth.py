"""Authentication provider and token verifier for FreelanceGuard MCP server."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

import anyio.to_thread
from mcp.server.auth.provider import AccessToken, TokenVerifier
from sqlalchemy.orm import Session

from app.services.mcp_tokens import resolve_token

logger = logging.getLogger(__name__)


class FreelanceGuardTokenVerifier(TokenVerifier):
    """Implements TokenVerifier for personal access tokens."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        resource: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock
        self._resource = resource

    async def verify_token(self, token: str) -> AccessToken | None:
        """Verify an MCP bearer access token against FreelanceGuard tokens table."""

        def _resolve() -> AccessToken | None:
            now = self._clock()
            session: Session = self._session_factory()
            try:
                row = resolve_token(session, token, now)
                if row is None:
                    return None
                return AccessToken(
                    token=token,
                    client_id="freelanceguard-pat",
                    scopes=list(row.scopes),
                    expires_at=int(row.expires_at.timestamp()),
                    subject=str(row.user_id),
                    resource=self._resource,
                )
            finally:
                session.close()

        return await anyio.to_thread.run_sync(_resolve)
