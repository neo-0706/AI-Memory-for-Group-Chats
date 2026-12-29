from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from neorecall.core.config import Settings, get_settings

VALID_TOKEN = "123456:test-bot-token"
VALID_DB_URL = "postgresql+asyncpg://neorecall:secret@localhost:5432/neorecall"


@pytest.fixture(autouse=True)
def _clean_settings_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure tests run isolated from ambient env vars and cached settings."""
    for key in (
        "APP_ENV",
        "LOG_LEVEL",
        "TELEGRAM_BOT_TOKEN",
        "DATABASE_URL",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_with_required_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.log_level == "INFO"
    assert settings.telegram_bot_token.get_secret_value() == VALID_TOKEN
    assert settings.database_url.get_secret_value() == VALID_DB_URL


def test_normalizes_app_env_and_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", " Production ")
    monkeypatch.setenv("LOG_LEVEL", " debug ")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    settings = Settings(_env_file=None)

    assert settings.app_env == "production"
    assert settings.log_level == "DEBUG"


def test_loads_settings_from_env_file_and_ignores_extra(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=test",
                "LOG_LEVEL=warning",
                f"TELEGRAM_BOT_TOKEN={VALID_TOKEN}",
                f"DATABASE_URL={VALID_DB_URL}",
                "UNRELATED_EXTRA_VAR=ignored",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.app_env == "test"
    assert settings.log_level == "WARNING"
    assert settings.telegram_bot_token.get_secret_value() == VALID_TOKEN
    assert settings.database_url.get_secret_value() == VALID_DB_URL


def test_environment_variables_override_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=development",
                "LOG_LEVEL=INFO",
                f"TELEGRAM_BOT_TOKEN={VALID_TOKEN}",
                f"DATABASE_URL={VALID_DB_URL}",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("LOG_LEVEL", "ERROR")

    settings = Settings(_env_file=env_file)

    assert settings.app_env == "staging"
    assert settings.log_level == "ERROR"


def test_missing_required_settings_raises_validation_error() -> None:
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)

    error_fields = {err["loc"][0] for err in exc_info.value.errors()}
    assert {"telegram_bot_token", "database_url"} <= error_fields


@pytest.mark.parametrize("bad_token", ["", "   ", "123456:bad token"])
def test_invalid_telegram_bot_token_rejected(
    monkeypatch: pytest.MonkeyPatch, bad_token: str
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bad_token)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "bad_db_url",
    [
        "",
        "   ",
        "sqlite:///local.db",
        "postgresql://neorecall:secret@localhost:5432/neorecall",
        "postgresql+asyncpg://",
        "postgresql+asyncpg://neorecall:secret@localhost:5432/",
    ],
)
def test_invalid_database_url_rejected(monkeypatch: pytest.MonkeyPatch, bad_db_url: str) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", bad_db_url)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_invalid_app_env_and_log_level_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "invalid")
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)

    error_fields = {err["loc"][0] for err in exc_info.value.errors()}
    assert {"app_env", "log_level"} <= error_fields


def test_secrets_are_masked_in_repr_and_str(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    settings = Settings(_env_file=None)

    assert VALID_TOKEN not in repr(settings)
    assert VALID_DB_URL not in repr(settings)
    assert VALID_TOKEN not in str(settings.telegram_bot_token)
    assert VALID_DB_URL not in str(settings.database_url)


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)

    first = get_settings()
    second = get_settings()

    assert first is second


def test_llm_settings_defaults_validation_and_secret_masking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", VALID_TOKEN)
    monkeypatch.setenv("DATABASE_URL", VALID_DB_URL)
    monkeypatch.setenv("LLM_API_KEY", "   ")

    settings = Settings(_env_file=None)
    assert settings.llm_api_key is None
    assert settings.llm_base_url == "https://api.openai.com/v1"
    assert settings.llm_model == "gpt-4o-mini"
    assert settings.catchup_default_lookback_hours == 72

    monkeypatch.setenv("LLM_API_KEY", "sk-super-secret-llm-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1/")
    configured = Settings(_env_file=None)
    assert configured.llm_api_key is not None
    assert configured.llm_base_url == "https://example.com/v1"
    assert "sk-super-secret-llm-key" not in repr(configured)

    monkeypatch.setenv("LLM_BASE_URL", "ftp://invalid.local")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
