"""Authentication service functions for signup, login, and JWT access tokens."""

import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

import jwt
import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User
from app.services.passwords import (
    DUMMY_HASH,
    hash_password,
    needs_rehash,
    verify_password,
)

logger = logging.getLogger(__name__)

JWT_ISSUER: Final = "freelanceguard"
_EMAIL_RE: Final = re.compile(r"^[^\s@]+@(?:[^\s@.]+(?:\.[^\s@.]+)+)$")
_FAKE_MODE_SECRET: Final = secrets.token_urlsafe(48)

COMMON_PASSWORDS: Final[frozenset[str]] = frozenset(
    {
        "password123",
        "password1234",
        "qwerty12345",
        "qwertyuiop",
        "1234567890",
        "12345678901",
        "123456789012",
        "abcdefghij",
        "letmein123",
        "welcome123",
        "admin12345",
        "iloveyou12",
        "iloveyou123",
        "monkey1234",
        "dragon1234",
        "sunshine12",
        "princess12",
        "football12",
        "baseball12",
        "freelanceguard",
    }
)


class AuthError(Exception):
    """Raised when authentication credentials are missing or invalid."""


class DuplicateEmailError(ValueError):
    """Raised when attempting to register an already-used email address."""


def _get_jwt_secret(settings: Settings) -> str:
    """Return the configured JWT signing secret or an ephemeral secret in fake mode."""
    if settings.jwt_secret is not None:
        secret = settings.jwt_secret.get_secret_value()
        if secret:
            return secret
    if settings.auth_mode == "fake":
        return _FAKE_MODE_SECRET
    raise AuthError("Log in first")


def signup(
    session: Session,
    *,
    email: str,
    display_name: str,
    password: str,
    now: datetime,
) -> User:
    """Create a new user account after validating email, display name, and password."""
    clean_email = email.strip().lower()
    if not clean_email or len(clean_email) > 320 or not _EMAIL_RE.fullmatch(clean_email):
        raise ValueError("Enter a valid email address")

    clean_name = display_name.strip()
    if not (2 <= len(clean_name) <= 60):
        raise ValueError("Display name must be between 2 and 60 characters")

    if not (10 <= len(password) <= 128):
        raise ValueError("Password must be between 10 and 128 characters")

    if password.lower() in COMMON_PASSWORDS:
        raise ValueError("Choose a less common password")

    existing = session.execute(
        select(User).where(sa.func.lower(User.email) == clean_email)
    ).scalar_one_or_none()
    if existing is not None:
        raise DuplicateEmailError("This email is already registered")

    user = User(
        id=uuid.uuid4(),
        email=clean_email,
        display_name=clean_name,
        password_hash=hash_password(password),
        email_verified=False,
        is_admin=False,
        created_at=now,
    )
    session.add(user)
    session.flush()
    logger.info("User signed up: %s", user.id)
    return user


def authenticate(
    session: Session,
    *,
    email: str,
    password: str,
) -> User | None:
    """Authenticate a user by email and password, rehashing if parameters changed."""
    clean_email = email.strip().lower()
    if not clean_email:
        verify_password(password, DUMMY_HASH)
        return None

    user = session.execute(
        select(User).where(sa.func.lower(User.email) == clean_email)
    ).scalar_one_or_none()
    if user is None or not user.password_hash:
        verify_password(password, DUMMY_HASH)
        return None

    if not verify_password(password, user.password_hash):
        return None

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        session.flush()
        logger.info("Rehashed password for user %s", user.id)

    return user


def create_access_token(
    user_id: UUID,
    settings: Settings,
    now: datetime,
) -> str:
    """Create a signed HS256 JWT access token for the given user."""
    secret = _get_jwt_secret(settings)
    iat = int(now.timestamp())
    exp = int((now + timedelta(minutes=settings.access_token_minutes)).timestamp())
    payload = {
        "sub": str(user_id),
        "iat": iat,
        "exp": exp,
        "jti": uuid.uuid4().hex,
        "typ": "access",
        "iss": JWT_ISSUER,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> UUID:
    """Decode and validate an HS256 JWT access token, returning the user UUID."""
    if not isinstance(token, str) or not token:
        raise AuthError("Log in first")
    try:
        secret = _get_jwt_secret(settings)
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "jti"]},
        )
    except jwt.InvalidTokenError as exc:
        raise AuthError("Log in first") from exc
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError("Log in first") from exc

    if payload.get("typ") != "access":
        raise AuthError("Log in first")

    sub = payload.get("sub")
    if not isinstance(sub, str):
        raise AuthError("Log in first")

    try:
        return UUID(sub)
    except ValueError as exc:
        raise AuthError("Log in first") from exc
