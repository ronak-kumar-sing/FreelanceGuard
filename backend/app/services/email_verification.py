"""Email verification token creation, validation, and outbox queueing."""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

import jwt
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import EmailOutboxRow, User
from app.services.auth import JWT_ISSUER, AuthError, _get_jwt_secret

logger = logging.getLogger(__name__)

_INVALID_LINK_MSG: Final = "This link is not valid any more"
_VERIFY_TOKEN_HOURS: Final = 24
_VERIFY_EMAIL_KIND: Final = "verify_email"
_VERIFY_EMAIL_SUBJECT: Final = "Verify your FreelanceGuard email"


def create_verify_token(
    user_id: UUID,
    settings: Settings,
    now: datetime,
) -> str:
    """Create a signed 24-hour HS256 JWT email verification token."""
    secret = _get_jwt_secret(settings)
    iat = int(now.timestamp())
    exp = int((now + timedelta(hours=_VERIFY_TOKEN_HOURS)).timestamp())
    payload = {
        "sub": str(user_id),
        "iat": iat,
        "exp": exp,
        "jti": uuid.uuid4().hex,
        "typ": "email_verify",
        "iss": JWT_ISSUER,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def verify_email_token(
    session: Session,
    token: str,
    settings: Settings,
) -> User:
    """Validate an email verification token and mark the corresponding user verified."""
    if not isinstance(token, str) or not token:
        raise AuthError(_INVALID_LINK_MSG)

    try:
        secret = _get_jwt_secret(settings)
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "jti"]},
        )
    except Exception as exc:
        raise AuthError(_INVALID_LINK_MSG) from exc

    if payload.get("typ") != "email_verify":
        raise AuthError(_INVALID_LINK_MSG)

    sub = payload.get("sub")
    if not isinstance(sub, str):
        raise AuthError(_INVALID_LINK_MSG)

    try:
        user_id = UUID(sub)
    except ValueError as exc:
        raise AuthError(_INVALID_LINK_MSG) from exc

    user = session.get(User, user_id)
    if user is None:
        raise AuthError(_INVALID_LINK_MSG)

    user.email_verified = True
    session.flush()
    return user


def queue_verification_email(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime,
    app_url: str | None = None,
) -> EmailOutboxRow:
    """Queue a verification email in the database outbox and log only its row ID."""
    token = create_verify_token(user.id, settings, now)
    base_url = (app_url if app_url is not None else settings.app_url).rstrip("/")
    link = f"{base_url}/verify-email?token={token}"
    body = f"Open this link to verify your email: {link}\n\nIt expires in 24 hours."
    row = EmailOutboxRow(
        id=uuid.uuid4(),
        user_id=user.id,
        to_email=user.email,
        kind=_VERIFY_EMAIL_KIND,
        subject=_VERIFY_EMAIL_SUBJECT,
        body=body,
        created_at=now,
    )
    session.add(row)
    session.flush()
    logger.info("Queued verification email: %s", row.id)
    return row
