"""Centralized, environment-driven application configuration."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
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

    # LLM provider settings (OpenAI-compatible Chat Completions API).
    # Optional at startup so message collection still runs before an API key is configured.
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = Field(default=45.0, gt=0, le=300)
    llm_max_chunk_chars: int = Field(default=12000, ge=1000, le=100000)
    llm_max_output_tokens: int = Field(default=1500, ge=256, le=8192)

    # Catch-up engine settings.
    catchup_default_lookback_hours: int = Field(default=72, ge=1, le=720)
    catchup_max_messages: int = Field(default=1000, ge=1, le=5000)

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

    @field_validator("llm_api_key", mode="after")
    @classmethod
    def _validate_llm_api_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        return SecretStr(raw) if raw else None

    @field_validator("llm_base_url", mode="after")
    @classmethod
    def _validate_llm_base_url(cls, value: str) -> str:
        raw = value.strip().rstrip("/")
        parsed = urlparse(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("LLM_BASE_URL must be a valid http:// or https:// URL.")
        return raw

    @field_validator("llm_model", mode="after")
    @classmethod
    def _validate_llm_model(cls, value: str) -> str:
        raw = value.strip()
        if not raw:
            raise ValueError("LLM_MODEL must not be empty.")
        return raw


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached `Settings` instance loaded from the environment."""
    return Settings()
