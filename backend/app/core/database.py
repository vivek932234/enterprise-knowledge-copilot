"""Async SQLAlchemy 2.x database engine, sessions, tenant RLS context, and health checks."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DatabaseHealthResult:
    """Result of probing PostgreSQL and the pgvector extension."""

    ok: bool
    latency_ms: float
    pgvector_enabled: bool = False
    pgvector_version: str | None = None
    error: str | None = None


async def set_tenant_context(session: AsyncSession, organization_id: uuid.UUID) -> None:
    """Set transaction-local PostgreSQL GUC driving Row-Level Security policies."""
    await session.execute(
        text("SELECT set_config('app.current_organization_id', :org_id, true)"),
        {"org_id": str(organization_id)},
    )


class DatabaseManager:
    """Owns the async SQLAlchemy engine and session factory."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.engine: AsyncEngine = create_async_engine(
            settings.async_database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_pre_ping=True,
            echo=False,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def check_health(self) -> DatabaseHealthResult:
        """Execute a live connectivity probe and verify pgvector extension state."""
        start = time.perf_counter()
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                row = await conn.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                )
                ext_version = row.scalar_one_or_none()
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return DatabaseHealthResult(
                ok=True,
                latency_ms=elapsed_ms,
                pgvector_enabled=ext_version is not None,
                pgvector_version=str(ext_version) if ext_version else None,
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.warning(
                "PostgreSQL readiness check failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            return DatabaseHealthResult(
                ok=False,
                latency_ms=elapsed_ms,
                pgvector_enabled=False,
                error="Database connection failed.",
            )

    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """Yield an async database session."""
        async with self.session_factory() as session:
            yield session

    async def dispose(self) -> None:
        """Close pooled connections cleanly on shutdown."""
        await self.engine.dispose()
