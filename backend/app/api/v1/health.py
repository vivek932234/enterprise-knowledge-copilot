"""Health and readiness endpoints performing real infrastructure probes."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status

from app.core.config import Settings
from app.core.database import DatabaseManager
from app.core.redis import RedisManager
from app.schemas.common import (
    DatabaseDependencyCheck,
    DependencyCheck,
    HealthResponse,
    ReadinessResponse,
)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def liveness(request: Request) -> HealthResponse:
    """Confirm the API process is running."""
    settings: Settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness probe (PostgreSQL + pgvector + Redis)",
)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    """Verify live connectivity to PostgreSQL (with pgvector) and Redis."""
    settings: Settings = request.app.state.settings
    db_manager: DatabaseManager = request.app.state.db_manager
    redis_manager: RedisManager = request.app.state.redis_manager

    db_result = await db_manager.check_health()
    redis_result = await redis_manager.check_health()

    if db_result.ok and db_result.pgvector_enabled:
        db_check = DatabaseDependencyCheck(
            status="healthy",
            latency_ms=db_result.latency_ms,
            pgvector_enabled=True,
            pgvector_version=db_result.pgvector_version,
            detail="Connected with pgvector extension active.",
        )
    elif db_result.ok and not db_result.pgvector_enabled:
        db_check = DatabaseDependencyCheck(
            status="degraded",
            latency_ms=db_result.latency_ms,
            pgvector_enabled=False,
            detail="PostgreSQL connected, but pgvector extension is not enabled yet.",
        )
    else:
        db_check = DatabaseDependencyCheck(
            status="unhealthy",
            latency_ms=db_result.latency_ms,
            pgvector_enabled=False,
            detail=db_result.error or "PostgreSQL unavailable.",
        )

    redis_check = DependencyCheck(
        status="healthy" if redis_result.ok else "unhealthy",
        latency_ms=redis_result.latency_ms,
        detail="Connected (PING -> PONG)." if redis_result.ok else redis_result.error,
    )

    is_ready = db_check.status == "healthy" and redis_check.status == "healthy"
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
        checks={
            "postgres": db_check,
            "redis": redis_check,
        },
    )
