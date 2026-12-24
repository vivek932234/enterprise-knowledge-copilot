"""Tests for typed configuration, safe URL.create(), and secret redaction."""

from __future__ import annotations

import logging

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import REDACTED, SecretRedactionFilter


def test_url_create_preserves_special_characters_without_manual_encoding() -> None:
    special_pw = "a:b/c?d#e@f%g+h&i=j k!"
    settings = Settings(
        _env_file=None,
        environment="test",
        postgres_user="copilot_user",
        postgres_password=special_pw,
        postgres_host="db.internal",
        postgres_port=5433,
        postgres_db="enterprise_copilot",
    )

    async_url = settings.async_database_url
    sync_url = settings.sync_database_url

    assert async_url.drivername == "postgresql+asyncpg"
    assert sync_url.drivername == "postgresql+psycopg"
    assert async_url.password == special_pw
    assert sync_url.password == special_pw
    assert async_url.host == "db.internal"
    assert async_url.port == 5433
    assert special_pw not in settings.safe_database_url_display
    assert "***" in settings.safe_database_url_display


def test_redis_url_encodes_special_password() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        redis_host="redis.internal",
        redis_port=6380,
        redis_db=2,
        redis_password="r@d:s/pw?1#2",
    )
    assert settings.resolved_redis_url == "redis://:r%40d%3As%2Fpw%3F1%232@redis.internal:6380/2"


def test_requires_database_credentials_outside_test() -> None:
    with pytest.raises(ValidationError, match="Database configuration missing"):
        Settings(
            _env_file=None,
            environment="development",
            postgres_password=None,
            database_url=None,
        )


def test_requires_strong_jwt_secret_in_production() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            postgres_password="strong-dev-password",
            jwt_secret_key="too-short",
        )


def test_rejects_wildcard_cors_and_invalid_chunk_overlap() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(_env_file=None, environment="test", cors_origins="*")

    with pytest.raises(ValidationError, match="CHUNK_OVERLAP"):
        Settings(_env_file=None, environment="test", chunk_size=500, chunk_overlap=500)


def test_cors_origins_parses_comma_separated_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://app.example.com")
    settings = Settings(_env_file=None, environment="test")
    assert settings.cors_origins == ["http://localhost:5173", "https://app.example.com"]


def test_langfuse_gracefully_disabled_when_keys_missing() -> None:
    disabled_by_flag = Settings(
        _env_file=None,
        environment="test",
        langfuse_enabled=False,
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
    )
    assert disabled_by_flag.is_langfuse_active is False

    missing_keys = Settings(
        _env_file=None,
        environment="test",
        langfuse_enabled=True,
        langfuse_public_key=None,
        langfuse_secret_key=None,
    )
    assert missing_keys.is_langfuse_active is False

    active = Settings(
        _env_file=None,
        environment="test",
        langfuse_enabled=True,
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
        langfuse_host="https://cloud.langfuse.com",
    )
    assert active.is_langfuse_active is True


def test_secret_redaction_filter_scrubs_secrets_and_sensitive_keys() -> None:
    secret = "SuperSecretValue!123"
    log_filter = SecretRedactionFilter([secret])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=f"Failed connecting with {secret}",
        args=(),
        exc_info=None,
    )
    record.context = {"password": secret, "safe_key": "ok", "nested": {"api_key": "abc"}}

    assert log_filter.filter(record) is True
    assert secret not in record.msg
    assert REDACTED in record.msg
    assert record.context["password"] == REDACTED
    assert record.context["safe_key"] == "ok"
    assert record.context["nested"]["api_key"] == REDACTED
