"""Shared API response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DependencyCheck(BaseModel):
    """Health status for a single backing service."""

    status: Literal["healthy", "degraded", "unhealthy"]
    latency_ms: float | None = None
    detail: str | None = None


class DatabaseDependencyCheck(DependencyCheck):
    """PostgreSQL health status including pgvector extension state."""

    pgvector_enabled: bool = False
    pgvector_version: str | None = None


class HealthResponse(BaseModel):
    """Liveness response payload."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Readiness response summarizing live checks against backing services."""

    status: Literal["ready", "not_ready"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    checks: dict[str, DependencyCheck | DatabaseDependencyCheck]


class IntegrationStatus(BaseModel):
    """Non-secret configuration status of an external service or module."""

    name: str
    status: Literal["configured", "disabled", "unconfigured"]
    summary: str


class SystemStatusResponse(BaseModel):
    """Non-secret runtime configuration summary for diagnostics and UI."""

    app_name: str
    version: str
    environment: str
    storage_backend: str
    embedding_model: str
    embedding_dimension: int = Field(ge=64)
    gemini_model: str
    integrations: list[IntegrationStatus]
    timestamp: datetime
