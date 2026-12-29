"""Deterministic explicit Telegram mention extraction helpers."""

from __future__ import annotations

from typing import Any


def _slice_utf16(text: str, offset: int, length: int) -> str:
    """Slice Python text using Telegram UTF-16 code-unit offsets."""
    if offset < 0 or length <= 0:
        return ""
    encoded = text.encode("utf-16-le")
    start_byte = offset * 2
    end_byte = (offset + length) * 2
    if start_byte >= len(encoded):
        return ""
    return encoded[start_byte:end_byte].decode("utf-16-le", errors="ignore")


def is_explicit_mention_of_user(
    *,
    text: str | None,
    entities: list[dict[str, Any]] | None,
    telegram_user_id: int,
    username: str | None,
) -> bool:
    """Return True only when Telegram entities explicitly mention this user.

    Checks:
    - `text_mention`: matches immutable Telegram `user.id`.
    - `mention`: matches `@username` case-insensitively using UTF-16 offsets.

    Replies and plain-text name occurrences are deliberately NOT treated as
    explicit Telegram mentions.
    """
    if not entities:
        return False

    normalized_username = username.lstrip("@").lower() if username else None

    for entity in entities:
        entity_type = entity.get("type")

        if entity_type == "text_mention":
            user_obj = entity.get("user")
            if isinstance(user_obj, dict) and user_obj.get("id") == telegram_user_id:
                return True

        elif entity_type == "mention" and text and normalized_username:
            offset = entity.get("offset")
            length = entity.get("length")
            if isinstance(offset, int) and isinstance(length, int):
                raw_mention = _slice_utf16(text, offset, length).strip()
                if raw_mention.startswith("@") and raw_mention[1:].lower() == normalized_username:
                    return True

    return False
