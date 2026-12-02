"""Admin AI usage telemetry endpoints for FreelanceGuard."""

import logging
from datetime import UTC, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUserId, DbSession, Now
from app.db.models import User
from app.schemas.api import UsageSummaryOut
from app.services.ai_usage import usage_summary

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/ai-usage", response_model=UsageSummaryOut)
def get_ai_usage(
    session: DbSession,
    now: Now,
    current_user: CurrentUserId,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> UsageSummaryOut:
    """Return aggregated AI usage, latency, and reference costs for admins."""
    user = session.get(User, current_user)
    if user is None or not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins only",
        )

    until = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    since = until - timedelta(days=days)
    summary = usage_summary(session, since=since, until=until)
    logger.info("AI usage summary fetched by admin %s (days=%d)", current_user, days)
    return UsageSummaryOut.from_domain(summary)
