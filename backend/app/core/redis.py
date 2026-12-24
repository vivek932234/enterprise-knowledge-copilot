"""Async Redis client manager and live connectivity health check."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from redis.asyncio import Redis

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RedisHealthResult:
    """Result of probing Redis connectivity."""

    ok: bool
    latency_ms: float
    error: str | None = None


class RedisManager:
    """Owns the async Redis connection pool."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.client: Redis = Redis.from_url(
            settings.resolved_redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )

    async def check_health(self) -> RedisHealthResult:
        """Execute a live Redis PING probe."""
        start = time.perf_counter()
        try:
            pong = await self.client.ping()
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return RedisHealthResult(ok=bool(pong), latency_ms=elapsed_ms)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.warning(
                "Redis readiness check failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            return RedisHealthResult(
                ok=False,
                latency_ms=elapsed_ms,
                error="Redis connection failed.",
            )

    async def close(self) -> None:
        """Close Redis connections cleanly on shutdown."""
        await self.client.aclose()
