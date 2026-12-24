"""Celery application instance configured with Redis broker and backend."""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings


def create_celery_app() -> Celery:
    """Create and configure the Celery application from validated settings."""
    settings = get_settings()
    broker_url = settings.resolved_redis_url
    app = Celery(
        "enterprise_copilot",
        broker=broker_url,
        backend=broker_url,
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
    )
    return app


celery_app = create_celery_app()


@celery_app.task(name="copilot.system.ping")
def ping_task() -> dict[str, str]:
    """Verify end-to-end Celery worker execution via Redis broker."""
    return {"status": "pong"}
