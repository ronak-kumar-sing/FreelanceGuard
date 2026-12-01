"""Personal access token API endpoints for FreelanceGuard MCP authentication."""

import logging
from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentUserId, DbSession, Now
from app.schemas.api import McpTokenCreatedOut, McpTokenIn, McpTokenOut
from app.services.mcp_tokens import create_token, list_tokens, revoke_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me/mcp-tokens", tags=["mcp-tokens"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=McpTokenCreatedOut,
)
def create_mcp_token(
    body: McpTokenIn,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> McpTokenCreatedOut:
    """Create a new MCP personal access token for the current user."""
    row, plain_token = create_token(
        session=session,
        user_id=current_user,
        name=body.name,
        now=now,
    )
    return McpTokenCreatedOut.from_row_and_token(row, plain_token)


@router.get(
    "",
    response_model=list[McpTokenOut],
)
def get_mcp_tokens(
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> list[McpTokenOut]:
    """List all MCP tokens for the current user, newest first."""
    rows = list_tokens(session=session, user_id=current_user, now=now)
    return [McpTokenOut.from_row(row, now) for row in rows]


@router.delete(
    "/{token_id}",
    response_model=McpTokenOut,
)
def delete_mcp_token(
    token_id: UUID,
    session: DbSession,
    current_user: CurrentUserId,
    now: Now,
) -> McpTokenOut:
    """Revoke an MCP personal access token owned by the current user."""
    row = revoke_token(
        session=session,
        user_id=current_user,
        token_id=token_id,
        now=now,
    )
    return McpTokenOut.from_row(row, now)
