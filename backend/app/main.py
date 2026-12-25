"""FreelanceGuard API application entry point."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.cors import CORSMiddleware

import app as app_package
from app.ai.embeddings import EmbeddingClient
from app.ai.factory import make_embedding_client
from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
)
from app.api import (
    ai,
    ai_usage,
    assistant,
    auth,
    change_requests,
    deals,
    documents,
    drafts,
    mcp_tokens,
    profiles,
    rescue,
    rescue_invites,
    submissions,
)
from app.config import Settings, get_settings, validate_security
from app.db.session import make_engine, make_session_factory
from app.domain.hashing import ChainError
from app.domain.ledger import InsufficientFundsError, LedgerError
from app.domain.state_machine import TransitionError
from app.mcp_server.server import build_mcp_server
from app.services.contracts import AccessDenied, ContractError
from app.services.rate_limit import SlidingWindowLimiter

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle."""
    mcp_server = getattr(application.state, "mcp_server", None)
    if mcp_server is not None:
        async with mcp_server.session_manager.run():
            yield
    else:
        yield
    pool = getattr(application.state, "agent_pool", None)
    if pool is not None:
        pool.close()


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: Literal["ok"]
    env: str
    version: str


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    llm_client: LLMClient | None = None,
    embedding_client: EmbeddingClient | None = None,
    agent_app: Any | None = None,
    mcp_server: Any | None = None,
) -> FastAPI:
    """Create and configure the FreelanceGuard FastAPI application."""
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)
    settings = validate_security(settings)

    if session_factory is None:
        engine = make_engine(settings.database_url)
        session_factory = make_session_factory(engine)

    application = FastAPI(
        title="FreelanceGuard API",
        version=app_package.__version__,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Content-Type", "X-User-Id", "X-FreelanceGuard-CSRF", "Authorization"],
    )
    application.state.settings = settings
    application.state.session_factory = session_factory
    application.state.llm_client = llm_client
    application.state.embedding_client = embedding_client
    application.state.agent_app = agent_app
    application.state.agent_pool = None
    application.state.mcp_server = None
    application.state.auth_limiter = SlidingWindowLimiter(
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60.0,
    )
    application.state.ai_limiter = SlidingWindowLimiter(
        limit=settings.rate_limit_ai_per_minute,
        window_seconds=60.0,
    )
    application.state.monotonic = time.monotonic

    if mcp_server is not None:
        application.state.mcp_server = mcp_server
        mcp_app = mcp_server.streamable_http_app(streamable_http_path="/")
        application.mount("/mcp", mcp_app)
    elif settings.mcp_enabled:

        def embedder_factory() -> EmbeddingClient:
            if application.state.embedding_client is not None:
                return application.state.embedding_client
            return make_embedding_client(settings)

        server = build_mcp_server(
            session_factory=session_factory,
            embedder_factory=embedder_factory,
            settings=settings,
        )
        application.state.mcp_server = server
        mcp_app = server.streamable_http_app(streamable_http_path="/")
        application.mount("/mcp", mcp_app)

    application.include_router(auth.router)
    application.include_router(deals.router)
    application.include_router(change_requests.router)
    application.include_router(documents.router)
    application.include_router(ai.router)
    application.include_router(submissions.router)
    application.include_router(drafts.router)
    application.include_router(assistant.router)
    application.include_router(mcp_tokens.router)
    application.include_router(profiles.router)
    application.include_router(rescue.router)
    application.include_router(rescue_invites.router)
    application.include_router(ai_usage.router)

    def lookup_error_handler(request: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    def access_denied_handler(request: Request, exc: AccessDenied) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    def conflict_error_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    def fixed_message_handler(code: int, detail: str):
        def handler(request: Request, exc: Exception) -> JSONResponse:
            logger.warning("%s on %s", type(exc).__name__, request.url.path)
            return JSONResponse(status_code=code, content={"detail": detail})

        return handler

    # Endpoints that catch these keep their own answer; this covers all the others.
    unavailable = "The AI model is not available right now"
    for error_type, code, detail in (
        (LLMUnavailable, 503, unavailable),
        (LLMOutputInvalid, 502, "The AI answer was not valid. Try again."),
        (LLMInputTooLong, 413, "The text is too long"),
        (LLMError, 503, unavailable),
        (DataError, 422, "Some text or numbers cannot be saved. Check your input."),
    ):
        application.add_exception_handler(error_type, fixed_message_handler(code, detail))

    application.add_exception_handler(LookupError, lookup_error_handler)
    application.add_exception_handler(AccessDenied, access_denied_handler)
    application.add_exception_handler(ContractError, conflict_error_handler)
    application.add_exception_handler(TransitionError, conflict_error_handler)
    application.add_exception_handler(LedgerError, conflict_error_handler)
    application.add_exception_handler(InsufficientFundsError, conflict_error_handler)
    application.add_exception_handler(ChainError, conflict_error_handler)
    application.add_exception_handler(ValueError, value_error_handler)

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            env=settings.app_env,
            version=app_package.__version__,
        )

    logger.info("FreelanceGuard API created (env=%s)", settings.app_env)
    return application


# Used by uvicorn: uv run uvicorn app.main:app --reload
app = create_app()
