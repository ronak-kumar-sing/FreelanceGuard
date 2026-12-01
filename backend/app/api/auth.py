"""Authentication API endpoints for FreelanceGuard."""

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.api.deps import CurrentUserId, DbSession, Now
from app.db.models import User
from app.schemas.api import LoginIn, LoginOut, SignupIn, UserOut
from app.services.auth import (
    DuplicateEmailError,
    authenticate,
    create_access_token,
    signup,
)

SESSION_COOKIE_NAME = "fg_session"

router = APIRouter(prefix="/auth", tags=["auth"])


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
    settings = request.app.state.settings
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
