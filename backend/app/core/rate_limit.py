"""Redis-backed fixed-window rate limiting dependency."""

from __future__ import annotations

import logging

from fastapi import Request

from app.core.config import Settings
from app.core.exceptions import RateLimitError
from app.core.redis import RedisManager

logger = logging.getLogger(__name__)


def rate_limit(scope: str, *, max_requests: int | None = None, window_seconds: int = 60):
    """Return a FastAPI dependency enforcing per-IP Redis-backed rate limits."""

    async def _dependency(request: Request) -> None:
        settings: Settings = request.app.state.settings
        if settings.environment == "test":
            return

        limit = max_requests if max_requests is not None else settings.rate_limit_per_minute
        client_ip = request.client.host if request.client else "unknown"
        key = f"rl:{scope}:{client_ip}"
        redis_manager: RedisManager = request.app.state.redis_manager

        try:
            count = await redis_manager.client.incr(key)
            if count == 1:
                await redis_manager.client.expire(key, window_seconds)
            if count > limit:
                ttl = await redis_manager.client.ttl(key)
                raise RateLimitError(retry_after_seconds=max(1, ttl))
        except RateLimitError:
            raise
        except Exception as exc:
            logger.warning(
                "Rate limiter degraded; allowing request",
                extra={"context": {"scope": scope, "error_type": type(exc).__name__}},
            )

    return _dependency
