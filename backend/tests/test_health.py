"""Tests for health, readiness, system status, and centralized error handling."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.database import DatabaseHealthResult
from app.core.redis import RedisHealthResult
from app.main import create_app
from tests.conftest import FakeDatabaseManager, FakeRedisManager


async def test_root_and_v1_liveness(healthy_client: AsyncClient) -> None:
    for path in ("/health", "/api/v1/health"):
        resp = await healthy_client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "X-Request-ID" in resp.headers


async def test_readiness_ready_when_postgres_pgvector_and_redis_healthy(
    healthy_client: AsyncClient,
) -> None:
    resp = await healthy_client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["checks"]["postgres"]["status"] == "healthy"
    assert body["checks"]["postgres"]["pgvector_enabled"] is True
    assert body["checks"]["redis"]["status"] == "healthy"


async def test_readiness_returns_503_when_pgvector_missing(test_settings: Settings) -> None:
    app = create_app(
        test_settings,
        db_manager=FakeDatabaseManager(
            DatabaseHealthResult(ok=True, latency_ms=1.0, pgvector_enabled=False)
        ),
        redis_manager=FakeRedisManager(RedisHealthResult(ok=True, latency_ms=0.5)),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"]["status"] == "degraded"


async def test_readiness_returns_503_when_redis_down(test_settings: Settings) -> None:
    app = create_app(
        test_settings,
        db_manager=FakeDatabaseManager(
            DatabaseHealthResult(
                ok=True, latency_ms=1.0, pgvector_enabled=True, pgvector_version="0.8.0"
            )
        ),
        redis_manager=FakeRedisManager(
            RedisHealthResult(ok=False, latency_ms=2.0, error="Redis connection failed.")
        ),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    assert resp.json()["checks"]["redis"]["status"] == "unhealthy"


async def test_system_status_hides_secrets_and_reports_disabled_langfuse(
    healthy_client: AsyncClient,
    test_settings: Settings,
) -> None:
    resp = await healthy_client.get("/api/v1/system/status")
    assert resp.status_code == 200
    text_body = resp.text
    assert test_settings.postgres_password is not None
    assert test_settings.postgres_password.get_secret_value() not in text_body

    data = resp.json()
    by_name = {item["name"]: item for item in data["integrations"]}
    assert by_name["Langfuse Observability"]["status"] == "disabled"
    assert by_name["Google Gemini LLM"]["status"] == "unconfigured"


async def test_error_envelope_for_not_found(healthy_client: AsyncClient) -> None:
    resp = await healthy_client.get("/api/v1/nonexistent-endpoint")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "HTTP_404"
    assert "request_id" in body["error"]
