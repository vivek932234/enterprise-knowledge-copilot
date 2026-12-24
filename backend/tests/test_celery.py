"""Smoke tests for Celery worker configuration and ping task."""

from __future__ import annotations

from app.workers.celery_app import celery_app, ping_task


def test_celery_app_configured_and_ping_task_registered() -> None:
    assert celery_app.main == "enterprise_copilot"
    assert celery_app.conf.task_serializer == "json"
    assert "copilot.system.ping" in celery_app.tasks
    assert ping_task() == {"status": "pong"}
