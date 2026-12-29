"""Replaceable LLM provider interface and error hierarchy."""

from __future__ import annotations

from typing import Protocol


class LLMError(Exception):
    """Base exception for AI/LLM summarization failures."""


class LLMConfigurationError(LLMError):
    """Raised when the LLM provider is missing required configuration."""


class LLMProviderError(LLMError):
    """Raised when the LLM provider request fails or returns unusable output."""


class LLMProvider(Protocol):
    """Minimal provider contract so the LLM backend can be swapped cleanly."""

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
    ) -> str:
        """Return a raw JSON object string generated from the prompts."""
        ...

    async def close(self) -> None:
        """Release any underlying HTTP/network resources."""
        ...
