"""FastAPI application entrypoint and factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_v1_router
from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.redis import RedisManager
from app.core.security import generate_request_id
from app.schemas.common import HealthResponse

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    db_manager: DatabaseManager | None = None,
    redis_manager: RedisManager | None = None,
) -> FastAPI:
    """Construct the FastAPI application with injected infrastructure managers."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings)

    active_db = db_manager or DatabaseManager(resolved_settings)
    active_redis = redis_manager or RedisManager(resolved_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s v%s (%s)",
            resolved_settings.app_name,
            resolved_settings.app_version,
            resolved_settings.environment,
            extra={
                "context": {
                    "database": resolved_settings.safe_database_url_display,
                    "langfuse_active": resolved_settings.is_langfuse_active,
                    "gemini_configured": resolved_settings.is_gemini_configured,
                }
            },
        )
        if not resolved_settings.is_jwt_configured:
            logger.warning(
                "JWT_SECRET_KEY is not configured or shorter than 32 chars "
                "(required starting Phase 2 and in staging/production)."
            )
        if resolved_settings.langfuse_enabled and not resolved_settings.is_langfuse_active:
            logger.warning(
                "Langfuse is enabled but credentials are incomplete; tracing remains disabled."
            )
        try:
            yield
        finally:
            await active_db.dispose()
            await active_redis.close()
            logger.info("Shutdown complete; database and Redis pools disposed.")

    app = FastAPI(
        title="Enterprise Knowledge & Action Copilot API",
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.db_manager = active_db
    app.state.redis_manager = active_redis

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def attach_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or generate_request_id()
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    register_exception_handlers(app)

    @app.get("/health", response_model=HealthResponse, tags=["health"], summary="Root liveness")
    async def root_health() -> HealthResponse:
        from datetime import datetime

        return HealthResponse(
            status="ok",
            service=resolved_settings.app_name,
            version=resolved_settings.app_version,
            environment=resolved_settings.environment,
            timestamp=datetime.now(UTC),
        )

    app.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)
    return app


app = create_app()
