"""Integration tests for MCP mount and lifespan toggles on FastAPI application."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.ai.testing import FakeEmbeddingClient
from app.config import Settings
from app.main import create_app


def test_mcp_route_not_mounted_when_disabled(db_session: Session) -> None:
    """When mcp_enabled is False, no /mcp route exists on the application."""
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(_env_file=None, app_env="test", mcp_enabled=False)
    application = create_app(
        settings=settings,
        session_factory=session_factory,
        embedding_client=FakeEmbeddingClient(),
    )

    # Route list does not contain /mcp
    mcp_routes = [r for r in application.routes if getattr(r, "path", None) == "/mcp"]
    assert len(mcp_routes) == 0

    with TestClient(application) as client:
        response = client.get("/mcp")
        assert response.status_code == 404


def test_mcp_route_mounted_when_enabled(db_session: Session) -> None:
    """When mcp_enabled is True, /mcp route exists and lifespan runs session manager."""
    session_factory: sessionmaker[Session] = sessionmaker(bind=db_session.get_bind())
    settings = Settings(_env_file=None, app_env="test", mcp_enabled=True)
    application = create_app(
        settings=settings,
        session_factory=session_factory,
        embedding_client=FakeEmbeddingClient(),
    )

    # Route list contains /mcp mount
    mcp_routes = [r for r in application.routes if getattr(r, "path", None) == "/mcp"]
    assert len(mcp_routes) == 1
    assert application.state.mcp_server is not None

    with TestClient(application) as client:
        # Requesting /mcp without bearer token is rejected by MCP Auth middleware
        response = client.get("/mcp")
        assert response.status_code != 404
