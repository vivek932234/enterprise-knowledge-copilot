"""Pytest fixtures for backend unit and API tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.database import DatabaseHealthResult
from app.core.redis import RedisHealthResult
from app.main import create_app


@dataclass
class FakeDatabaseManager:
    """Test double isolating HTTP routing tests from live PostgreSQL."""

    result: DatabaseHealthResult
    disposed: bool = False

    async def check_health(self) -> DatabaseHealthResult:
        return self.result

    async def dispose(self) -> None:
        self.disposed = True


@dataclass
class FakeRedisManager:
    """Test double isolating HTTP routing tests from live Redis."""

    result: RedisHealthResult
    closed: bool = False

    async def check_health(self) -> RedisHealthResult:
        return self.result

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test settings independent of local `.env`."""
    return Settings(
        _env_file=None,
        environment="test",
        postgres_user="test_user",
        postgres_password="p@ss:w/ord?with#special%chars+1&2=3",
        postgres_host="localhost",
        postgres_port=5432,
        postgres_db="test_copilot",
        redis_host="localhost",
        redis_port=6379,
        langfuse_enabled=False,
    )


@pytest.fixture
async def healthy_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """HTTP client wired to healthy backing service doubles."""
    app = create_app(
        test_settings,
        db_manager=FakeDatabaseManager(
            DatabaseHealthResult(
                ok=True,
                latency_ms=1.2,
                pgvector_enabled=True,
                pgvector_version="0.8.0",
            )
        ),
        redis_manager=FakeRedisManager(RedisHealthResult(ok=True, latency_ms=0.8)),
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
