from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator

import pytest

from neorecall.core.config import Settings
from neorecall.core.logging import REDACTED, configure_logging

TEST_TOKEN = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef"
TEST_DB_PASSWORD = "super-secret-db-password"
TEST_DB_URL = f"postgresql+asyncpg://neorecall:{TEST_DB_PASSWORD}@localhost:5432/neorecall"


def _make_settings(*, app_env: str = "development", log_level: str = "INFO") -> Settings:
    return Settings(
        _env_file=None,
        app_env=app_env,
        log_level=log_level,
        telegram_bot_token=TEST_TOKEN,
        database_url=TEST_DB_URL,
    )


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    """Restore root logger state so tests never interfere with each other."""
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    try:
        yield
    finally:
        root.handlers[:] = original_handlers
        root.setLevel(original_level)


def test_development_logs_are_structured_text_with_required_fields() -> None:
    stream = io.StringIO()
    configure_logging(_make_settings(app_env="development", log_level="INFO"), stream=stream)

    logger = logging.getLogger("neorecall.test.dev")
    logger.info("Application started", extra={"chat_id": 42})

    output = stream.getvalue().strip()
    parts = [part.strip() for part in output.split("|")]
    assert len(parts) == 5
    assert parts[0].endswith("Z")
    assert parts[1] == "INFO"
    assert parts[2] == "neorecall.test.dev"
    assert parts[3] == "Application started"
    assert parts[4] == "chat_id=42"


def test_production_logs_are_valid_json_with_required_fields() -> None:
    stream = io.StringIO()
    configure_logging(_make_settings(app_env="production", log_level="INFO"), stream=stream)

    logger = logging.getLogger("neorecall.test.prod")
    logger.info("Catch-up requested", extra={"group_id": 100})

    payload = json.loads(stream.getvalue().strip())
    assert payload["timestamp"].endswith("Z")
    assert payload["level"] == "INFO"
    assert payload["logger"] == "neorecall.test.prod"
    assert payload["message"] == "Catch-up requested"
    assert payload["group_id"] == 100


def test_log_level_filters_lower_severity_messages() -> None:
    stream = io.StringIO()
    configure_logging(_make_settings(app_env="development", log_level="WARNING"), stream=stream)

    logger = logging.getLogger("neorecall.test.level")
    logger.debug("debug message")
    logger.info("info message")
    logger.warning("warning message")

    output = stream.getvalue()
    assert "debug message" not in output
    assert "info message" not in output
    assert "warning message" in output


def test_exceptions_and_tracebacks_are_logged_in_text_and_json() -> None:
    dev_stream = io.StringIO()
    configure_logging(_make_settings(app_env="development"), stream=dev_stream)
    dev_logger = logging.getLogger("neorecall.test.exc.dev")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        dev_logger.exception("Unhandled error")

    dev_output = dev_stream.getvalue()
    assert "Unhandled error" in dev_output
    assert "Traceback (most recent call last):" in dev_output
    assert "RuntimeError: boom" in dev_output

    prod_stream = io.StringIO()
    configure_logging(_make_settings(app_env="production"), stream=prod_stream)
    prod_logger = logging.getLogger("neorecall.test.exc.prod")
    try:
        raise ValueError("bad input")
    except ValueError:
        prod_logger.exception("Request failed")

    payload = json.loads(prod_stream.getvalue().strip())
    assert payload["level"] == "ERROR"
    assert payload["message"] == "Request failed"
    assert "Traceback (most recent call last):" in payload["exception"]
    assert "ValueError: bad input" in payload["exception"]


def test_secrets_are_redacted_in_messages_extras_and_tracebacks() -> None:
    other_token = "987654321:ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ"
    other_db_url = "postgresql+asyncpg://admin:another-secret@db.internal:5432/prod"
    stream = io.StringIO()
    configure_logging(_make_settings(app_env="production"), stream=stream)

    logger = logging.getLogger("neorecall.test.secrets")
    try:
        raise RuntimeError(f"Failed connecting to {TEST_DB_URL} with token {TEST_TOKEN}")
    except RuntimeError:
        logger.exception(
            "Error calling %s (password=%s, other=%s)",
            other_token,
            TEST_DB_PASSWORD,
            other_db_url,
            extra={"token": TEST_TOKEN, "nested": {"dsn": TEST_DB_URL}},
        )

    raw_output = stream.getvalue()
    for secret in (TEST_TOKEN, TEST_DB_PASSWORD, TEST_DB_URL, other_token, "another-secret"):
        assert secret not in raw_output

    payload = json.loads(raw_output.strip())
    assert REDACTED in payload["message"]
    assert REDACTED in payload["exception"]
    assert payload["token"] == REDACTED
    assert payload["nested"]["dsn"] == REDACTED


def test_llm_api_key_is_redacted_in_logs() -> None:
    llm_key = "sk-test-llm-secret-value-999"
    settings = Settings(
        _env_file=None,
        app_env="production",
        log_level="INFO",
        telegram_bot_token=TEST_TOKEN,
        database_url=TEST_DB_URL,
        llm_api_key=llm_key,
    )
    stream = io.StringIO()
    configure_logging(settings, stream=stream)
    logging.getLogger("neorecall.test.llm").error("Provider rejected key %s", llm_key)

    output = stream.getvalue()
    assert llm_key not in output
    assert REDACTED in output


def test_short_password_does_not_corrupt_ordinary_log_text() -> None:
    short_db_url = "postgresql+asyncpg://user:p@localhost:5432/neorecall"
    settings = Settings(
        _env_file=None,
        app_env="production",
        log_level="INFO",
        telegram_bot_token=TEST_TOKEN,
        database_url=short_db_url,
    )
    stream = io.StringIO()
    configure_logging(settings, stream=stream)

    logging.getLogger("neorecall.test.short").info(
        "Bot started for %s",
        "postgresql+asyncpg://other:p@db.internal:5432/prod",
        extra={"app_env": "production"},
    )

    payload = json.loads(stream.getvalue().strip())
    assert payload["app_env"] == "production"
    assert (
        payload["message"]
        == f"Bot started for postgresql+asyncpg://other:{REDACTED}@db.internal:5432/prod"
    )


def test_reconfiguring_logging_replaces_handlers_without_duplication() -> None:
    first_stream = io.StringIO()
    second_stream = io.StringIO()

    configure_logging(_make_settings(), stream=first_stream)
    configure_logging(_make_settings(), stream=second_stream)

    logging.getLogger("neorecall.test.idempotent").info("hello once")

    assert first_stream.getvalue() == ""
    assert len(second_stream.getvalue().strip().splitlines()) == 1
    assert len(logging.getLogger().handlers) == 1
