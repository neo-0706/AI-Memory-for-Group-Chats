"""Centralized, secret-safe structured logging configuration."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any, TextIO
from urllib.parse import urlparse

from neorecall.core.config import Settings, get_settings

REDACTED = "[REDACTED]"

_MIN_LITERAL_SECRET_LEN = 4

# Patterns for common secrets that may appear even if not in Settings.
_URL_PASSWORD_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)[^@\s/]+(?=@)")
_TELEGRAM_TOKEN_RE = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b")

_RESERVED_KEYS = frozenset({"timestamp", "level", "logger", "message", "exception", "stack_info"})

_STANDARD_RECORD_ATTRS = frozenset(
    logging.makeLogRecord({}).__dict__.keys() | {"message", "asctime"}
)


def _format_timestamp(created: float) -> str:
    return (
        datetime.fromtimestamp(created, tz=UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _extract_secrets(settings: Settings) -> tuple[str, ...]:
    """Collect concrete secret strings to redact from log output."""
    candidates: set[str] = set()

    token = settings.telegram_bot_token.get_secret_value()
    if len(token) >= _MIN_LITERAL_SECRET_LEN:
        candidates.add(token)

    if settings.llm_api_key is not None:
        llm_key = settings.llm_api_key.get_secret_value()
        if len(llm_key) >= _MIN_LITERAL_SECRET_LEN:
            candidates.add(llm_key)

    db_url = settings.database_url.get_secret_value()
    if len(db_url) >= _MIN_LITERAL_SECRET_LEN:
        candidates.add(db_url)
    if db_url:
        parsed = urlparse(db_url)
        # Skip ultra-short passwords for global substring replacement to avoid
        # corrupting normal words; URLs themselves are still redacted by regex.
        if parsed.password and len(parsed.password) >= _MIN_LITERAL_SECRET_LEN:
            candidates.add(parsed.password)

    # Replace longest secrets first so full URLs are masked before nested passwords.
    return tuple(sorted(candidates, key=len, reverse=True))


def _redact_text(text: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    text = _URL_PASSWORD_RE.sub(rf"\1{REDACTED}", text)
    text = _TELEGRAM_TOKEN_RE.sub(REDACTED, text)
    return text


def _redact_value(value: Any, secrets: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        return _redact_text(value, secrets)
    if isinstance(value, dict):
        return {k: _redact_value(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(item, secrets) for item in value]
    return value


def _extract_extras(record: logging.LogRecord) -> dict[str, Any]:
    return {
        key: value
        for key, value in record.__dict__.items()
        if key not in _STANDARD_RECORD_ATTRS and key not in _RESERVED_KEYS
    }


class _BaseRedactingFormatter(logging.Formatter):
    """Shared base formatter providing UTC timestamps and secret redaction."""

    def __init__(self, secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._secrets = secrets

    def _redact(self, text: str) -> str:
        return _redact_text(text, self._secrets)


class StructuredTextFormatter(_BaseRedactingFormatter):
    """Human-readable structured formatter for development and test environments."""

    def format(self, record: logging.LogRecord) -> str:
        parts = [
            _format_timestamp(record.created),
            record.levelname,
            record.name,
            self._redact(record.getMessage()),
        ]

        extras = _extract_extras(record)
        if extras:
            formatted_extras = " ".join(
                f"{key}={self._redact(str(value))}" for key, value in extras.items()
            )
            parts.append(formatted_extras)

        line = " | ".join(parts)

        if record.exc_info:
            line = f"{line}\n{self._redact(self.formatException(record.exc_info))}"
        if record.stack_info:
            line = f"{line}\n{self._redact(self.formatStack(record.stack_info))}"

        return line


class JsonFormatter(_BaseRedactingFormatter):
    """Single-line JSON formatter suitable for production log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": _format_timestamp(record.created),
            "level": record.levelname,
            "logger": record.name,
            "message": self._redact(record.getMessage()),
        }

        for key, value in _extract_extras(record).items():
            payload[key] = _redact_value(value, self._secrets)

        if record.exc_info:
            payload["exception"] = self._redact(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack_info"] = self._redact(self.formatStack(record.stack_info))

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(
    settings: Settings | None = None,
    *,
    stream: TextIO | None = None,
) -> None:
    """Configure the root logger using application settings.

    Uses human-readable structured logs in development/test and JSON lines in
    staging/production. Calling this multiple times replaces existing handlers
    on the root logger instead of duplicating output.
    """
    active_settings = settings if settings is not None else get_settings()
    secrets = _extract_secrets(active_settings)

    formatter: logging.Formatter
    if active_settings.app_env in {"staging", "production"}:
        formatter = JsonFormatter(secrets=secrets)
    else:
        formatter = StructuredTextFormatter(secrets=secrets)

    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setLevel(active_settings.log_level)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(active_settings.log_level)
    root_logger.addHandler(handler)
