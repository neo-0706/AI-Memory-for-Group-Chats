"""OpenAI-compatible Chat Completions HTTP provider using aiohttp."""

from __future__ import annotations

import aiohttp

from neorecall.ai.base import LLMConfigurationError, LLMProviderError
from neorecall.core.config import Settings


class OpenAICompatibleProvider:
    """Calls any OpenAI-compatible `/chat/completions` endpoint asynchronously."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str,
        model: str,
        timeout_seconds: float = 45.0,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else None
        self._endpoint = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self._external_session = session is not None
        self._session = session

    @classmethod
    def from_settings(cls, settings: Settings) -> OpenAICompatibleProvider:
        api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
        return cls(
            api_key=api_key,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)
            self._external_session = False
        return self._session

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
    ) -> str:
        if not self._api_key:
            raise LLMConfigurationError("LLM_API_KEY is not configured.")

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        session = self._get_session()
        try:
            async with session.post(self._endpoint, headers=headers, json=payload) as response:
                if response.status >= 400:
                    raise LLMProviderError(f"LLM provider returned HTTP status {response.status}.")
                body = await response.json()
        except LLMProviderError:
            raise
        except TimeoutError as exc:
            raise LLMProviderError("LLM provider request timed out.") from exc
        except (aiohttp.ClientError, ValueError) as exc:
            raise LLMProviderError(
                f"LLM provider communication failed: {type(exc).__name__}."
            ) from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                "LLM provider returned an unexpected response structure."
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError("LLM provider returned an empty response.")

        return content.strip()

    async def close(self) -> None:
        if self._session is not None and not self._external_session and not self._session.closed:
            await self._session.close()
