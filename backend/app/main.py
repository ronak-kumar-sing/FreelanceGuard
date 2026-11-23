"""DealGuard API application entry point."""

import logging
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

import app as app_package
from app.api import deals
from app.config import Settings, get_settings
from app.services.deal_repository import InMemoryDealRepository

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: Literal["ok"]
    env: str
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the DealGuard FastAPI application."""
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)
    application = FastAPI(title="DealGuard API", version=app_package.__version__)
    application.state.settings = settings
    application.state.deal_repository = InMemoryDealRepository()
    application.include_router(deals.router)

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            env=settings.app_env,
            version=app_package.__version__,
        )

    logger.info("DealGuard API created (env=%s)", settings.app_env)
    return application


# Used by uvicorn: uv run uvicorn app.main:app --reload
app = create_app()
