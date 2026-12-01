"""Authentication API endpoints for FreelanceGuard."""

import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import CurrentUserId, DbSession, Now
from app.config import Settings
from app.db.models import User
from app.db.seed import ADMIN_ID, CLIENT_ID, FREELANCER_ID
from app.schemas.api import (
    AuthConfigOut,
    DemoLoginIn,
    DemoUserOut,
    LoginIn,
    LoginOut,
    SignupIn,
    UserOut,
)
from app.services.auth import (
    DuplicateEmailError,
    authenticate,
    create_access_token,
    signup,
)

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "fg_session"

_DEMO_USERS: tuple[DemoUserOut, ...] = (
    DemoUserOut(id=CLIENT_ID, display_name="Asha Client", role_label="Client"),
    DemoUserOut(id=FREELANCER_ID, display_name="Kenji Freelancer", role_label="Freelancer"),
    DemoUserOut(id=ADMIN_ID, display_name="Admin", role_label="Admin"),
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _demo_login_active(settings: Settings) -> bool:
    """Return True when demo login is enabled and the app is not in production."""
    return settings.demo_login_enabled and settings.app_env != "prod"


def _issue_session(
    user: User,
    response: Response,
    settings: Settings,
    now: datetime,
) -> LoginOut:
    """Create an access token, set the session cookie, and return LoginOut."""
    token = create_access_token(user.id, settings, now)
    max_age = settings.access_token_minutes * 60
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=max_age,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return LoginOut(access_token=token, user=UserOut.from_row(user))


@router.get("/config", response_model=AuthConfigOut)
def auth_config(request: Request) -> AuthConfigOut:
    """Return public authentication configuration and demo user choices."""
    settings = request.app.state.settings
    demo_login = _demo_login_active(settings)
    return AuthConfigOut(
        auth_mode=settings.auth_mode,
        demo_login=demo_login,
        demo_users=list(_DEMO_USERS) if demo_login else [],
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED, response_model=UserOut)
def auth_signup(
    body: SignupIn,
    session: DbSession,
    now: Now,
) -> UserOut:
    """Register a new user account."""
    try:
        user = signup(
            session,
            email=body.email,
            display_name=body.display_name,
            password=body.password,
            now=now,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return UserOut.from_row(user)


@router.post("/login", response_model=LoginOut)
def auth_login(
    body: LoginIn,
    response: Response,
    request: Request,
    session: DbSession,
    now: Now,
) -> LoginOut:
    """Authenticate a user and set the httpOnly session cookie."""
    user = authenticate(session, email=body.email, password=body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wrong email or password",
        )
    return _issue_session(user, response, request.app.state.settings, now)


@router.post("/demo-login", response_model=LoginOut)
def auth_demo_login(
    body: DemoLoginIn,
    response: Response,
    request: Request,
    session: DbSession,
    now: Now,
) -> LoginOut:
    """Log in as an existing user without a password when demo login is active."""
    settings = request.app.state.settings
    if not _demo_login_active(settings):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )
    user = session.get(User, body.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    logger.info("demo login: %s", user.id)
    return _issue_session(user, response, settings, now)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def auth_logout(request: Request, response: Response) -> None:
    """Clear the session cookie."""
    settings = request.app.state.settings
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.get("/me", response_model=UserOut)
def auth_me(
    session: DbSession,
    current_user: CurrentUserId,
) -> UserOut:
    """Return the currently authenticated user."""
    user = session.get(User, current_user)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Log in first",
        )
    return UserOut.from_row(user)
