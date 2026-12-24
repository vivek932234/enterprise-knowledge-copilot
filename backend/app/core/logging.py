"""Structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings

REDACTED = "[REDACTED]"

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|api[_-]?key|token|authorization|credential)",
    re.IGNORECASE,
)


class SecretRedactionFilter(logging.Filter):
    """Scrub known secret values and credential-like key patterns from log records."""

    def __init__(self, secret_values: list[str] | None = None) -> None:
        super().__init__()
        self._secrets = sorted(set(secret_values or []), key=len, reverse=True)

    def _redact_text(self, text: str) -> str:
        result = text
        for secret in self._secrets:
            if secret in result:
                result = result.replace(secret, REDACTED)
        return result

    def _redact_mapping(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {
                k: REDACTED if _SENSITIVE_KEY_PATTERN.search(str(k)) else self._redact_mapping(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [self._redact_mapping(item) for item in value]
        if isinstance(value, str):
            return self._redact_text(value)
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = self._redact_mapping(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(self._redact_mapping(arg) for arg in record.args)
        if hasattr(record, "context") and isinstance(record.context, dict):
            record.context = self._redact_mapping(record.context)
        return True


class JsonFormatter(logging.Formatter):
    """Emit structured single-line JSON log entries."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None)
        if request_id:
            payload["request_id"] = request_id
        context = getattr(record, "context", None)
        if context:
            payload["context"] = context
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(settings: Settings) -> None:
    """Configure root logger with structured JSON formatting and secret redaction."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(SecretRedactionFilter(settings.get_secret_values()))

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(settings.log_level)

    for noisy in ("uvicorn.access", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
