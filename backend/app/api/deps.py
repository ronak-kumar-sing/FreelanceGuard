"""Dependencies for FreelanceGuard API endpoints."""

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingClient
from app.ai.factory import make_embedding_client, make_llm_client
from app.ai.llm_client import LLMClient
from app.ai.providers.ollama import OllamaClient
from app.db.models import User
from app.services.auth import AuthError, decode_access_token


def get_db(request: Request) -> Generator[Session, None, None]:
    """Provide a transactional database session per request.

    It commits before the response is sent (scope="function"), so a failed commit returns
    an error to the client.
    """
    session_factory = request.app.state.session_factory
    session: Session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(UTC)


DbSession = Annotated[Session, Depends(get_db, scope="function")]
Now = Annotated[datetime, Depends(get_now)]


def current_user_id(
    request: Request,
    session: DbSession,
    x_user_id: str | None = Header(alias="X-User-Id", default=None),
) -> UUID:
    """Extract and validate the authenticated user UUID from request credentials."""
    settings = request.app.state.settings
    if settings.auth_mode == "fake":
        if not x_user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Send X-User-Id (fake login until M10)",
            )
        try:
            user_id = UUID(x_user_id)
        except (ValueError, AttributeError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Send X-User-Id (fake login until M10)",
            ) from None
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Send X-User-Id (fake login until M10)",
            )
        return user_id

    token: str | None = None
    from_cookie = False
    auth_header = request.headers.get("Authorization")
    parts = auth_header.split(None, 1) if auth_header else []
    if parts and parts[0].lower() == "bearer":
        token = parts[1].strip() if len(parts) == 2 else None
    else:
        cookie_token = request.cookies.get("fg_session")
        if cookie_token:
            token = cookie_token
            from_cookie = True

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Log in first",
        )

    try:
        user_id = decode_access_token(token, settings)
    except AuthError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Log in first",
        ) from None

    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Log in first",
        )

    if from_cookie and request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("X-FreelanceGuard-CSRF") != "1":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing CSRF header",
            )

    return user_id


CurrentUserId = Annotated[UUID, Depends(current_user_id, scope="function")]


def verified_user_id(
    request: Request,
    session: DbSession,
    user_id: CurrentUserId,
) -> UUID:
    """Require a verified email address for protected actions in JWT auth mode."""
    settings = request.app.state.settings
    if settings.auth_mode == "jwt":
        user = session.get(User, user_id)
        if user is None or not user.email_verified:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Verify your email first",
            )
    return user_id


VerifiedUserId = Annotated[UUID, Depends(verified_user_id, scope="function")]


def get_llm_client(request: Request) -> LLMClient:
    """Provide the application LLM client, instantiating it lazily if not provided."""
    client = getattr(request.app.state, "llm_client", None)
    if client is None:
        client = make_llm_client(request.app.state.settings)
        request.app.state.llm_client = client
    return client


LLM = Annotated[LLMClient, Depends(get_llm_client)]


def get_private_llm_client(request: Request) -> LLMClient:
    """Local Ollama client for private data, whatever LLM_PROVIDER says (golden rule 5)."""
    client = getattr(request.app.state, "private_llm_client", None)
    if client is None:
        settings = request.app.state.settings
        client = OllamaClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
        request.app.state.private_llm_client = client
    return client


PrivateLLM = Annotated[LLMClient, Depends(get_private_llm_client)]


def get_embedding_client(request: Request) -> EmbeddingClient:
    """Provide the application embedding client, instantiating it lazily if not provided."""
    client = getattr(request.app.state, "embedding_client", None)
    if client is None:
        client = make_embedding_client(request.app.state.settings)
        request.app.state.embedding_client = client
    return client


Embedder = Annotated[EmbeddingClient, Depends(get_embedding_client)]


def get_agent_app(request: Request) -> Any:
    """Provide the application LangGraph assistant agent, instantiating lazily if needed."""
    agent_app = getattr(request.app.state, "agent_app", None)
    if agent_app is None:
        from app.ai.agent.checkpointer import make_postgres_checkpointer
        from app.ai.agent.runner import build_graph

        saver = make_postgres_checkpointer(request.app.state.settings.database_url)
        agent_app = build_graph().compile(checkpointer=saver)
        request.app.state.agent_app = agent_app
        request.app.state.agent_pool = getattr(saver, "conn", None)
    return agent_app


AgentApp = Annotated[Any, Depends(get_agent_app)]
