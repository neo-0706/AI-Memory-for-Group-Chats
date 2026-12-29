"""Multi-stage conversation summarizer with strict JSON schema validation."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from neorecall.ai.base import LLMProvider, LLMProviderError
from neorecall.ai.chunking import PreparedMessage, chunk_messages
from neorecall.ai.prompts import (
    MERGE_SYSTEM_PROMPT,
    SUMMARIZE_SYSTEM_PROMPT,
    build_chunk_user_prompt,
    build_merge_user_prompt,
)
from neorecall.ai.schemas import CatchupSummary

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _parse_summary_json(raw_output: str) -> CatchupSummary:
    cleaned = _FENCE_RE.sub("", raw_output.strip()).strip()
    try:
        data = json.loads(cleaned)
        return CatchupSummary.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise LLMProviderError(
            f"LLM provider returned invalid summary JSON: {type(exc).__name__}."
        ) from exc


class ConversationSummarizer:
    """Summarizes prepared messages using a replaceable `LLMProvider`."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        max_chunk_chars: int = 12000,
        max_output_tokens: int = 1500,
    ) -> None:
        self._provider = provider
        self._max_chunk_chars = max_chunk_chars
        self._max_output_tokens = max_output_tokens

    async def summarize(
        self,
        *,
        group_title: str,
        requester_name: str,
        messages: list[PreparedMessage],
    ) -> tuple[CatchupSummary, int]:
        """Return `(summary, chunk_count)` for a non-empty list of messages."""
        chunks = chunk_messages(messages, max_chunk_chars=self._max_chunk_chars)
        total_chunks = len(chunks)

        partials: list[CatchupSummary] = []
        for idx, chunk_text in enumerate(chunks, start=1):
            raw = await self._provider.generate_json(
                system_prompt=SUMMARIZE_SYSTEM_PROMPT,
                user_prompt=build_chunk_user_prompt(
                    group_title=group_title,
                    requester_name=requester_name,
                    chunk_text=chunk_text,
                    chunk_index=idx,
                    total_chunks=total_chunks,
                ),
                max_tokens=self._max_output_tokens,
            )
            partials.append(_parse_summary_json(raw))

        if len(partials) == 1:
            return partials[0], 1

        merged_raw = await self._provider.generate_json(
            system_prompt=MERGE_SYSTEM_PROMPT,
            user_prompt=build_merge_user_prompt(
                group_title=group_title,
                requester_name=requester_name,
                partials=partials,
            ),
            max_tokens=self._max_output_tokens,
        )
        return _parse_summary_json(merged_raw), total_chunks
