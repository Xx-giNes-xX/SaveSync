"""FastAPI application entrypoint and factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import Settings
from app.database import SaveDatabase
from app.models import HealthResponse
from app.routers.saves import router as saves_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or Settings.from_env()
    resolved_settings.ensure_directories()

    db = SaveDatabase(resolved_settings.db_path)
    db.init_db()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.settings.ensure_directories()
        application.state.db.init_db()
        yield

    application = FastAPI(
        title="SaveSync API",
        version="1.0.0",
        description="Self-hosted REST API for retro & Nintendo 3DS savegame synchronization.",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.db = db

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def health() -> HealthResponse:
        return HealthResponse()

    application.include_router(saves_router)
    return application


app = create_app()
