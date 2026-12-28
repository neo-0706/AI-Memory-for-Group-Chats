"""Centralized, environment-driven application configuration."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_SUPPORTED_DB_SCHEME = "postgresql+asyncpg"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        str_strip_whitespace=True,
    )

    app_env: AppEnv = "development"
    log_level: LogLevel = "INFO"

    # Prepared for Phase 1 (Telegram Bot API integration).
    telegram_bot_token: SecretStr

    # Prepared for Task 0.5 (async SQLAlchemy + asyncpg).
    database_url: SecretStr

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("telegram_bot_token", mode="after")
    @classmethod
    def _validate_telegram_bot_token(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("TELEGRAM_BOT_TOKEN must not be empty.")
        if any(char.isspace() for char in raw):
            raise ValueError("TELEGRAM_BOT_TOKEN must not contain whitespace.")
        return SecretStr(raw)

    @field_validator("database_url", mode="after")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("DATABASE_URL must not be empty.")

        parsed = urlparse(raw)
        if parsed.scheme != _SUPPORTED_DB_SCHEME:
            raise ValueError(f"DATABASE_URL must use the '{_SUPPORTED_DB_SCHEME}' scheme.")
        if not parsed.hostname:
            raise ValueError("DATABASE_URL must include a hostname.")
        if not parsed.path or parsed.path == "/":
            raise ValueError("DATABASE_URL must include a database name.")

        return SecretStr(raw)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached `Settings` instance loaded from the environment."""
    return Settings()
