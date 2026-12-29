"""Message formatting and bounded chunking for LLM context limits."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class PreparedMessage:
    """Minimal, relevant representation of a stored message for AI summarization."""

    telegram_message_id: int
    sent_at: datetime
    sender_label: str
    text: str
    reply_to_message_id: int | None = None
    is_explicit_mention: bool = False
    is_edited: bool = False


def format_message_line(message: PreparedMessage) -> str:
    """Format one message compactly with timestamp, sender, reply, and mention tags."""
    ts = message.sent_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    meta_parts = [ts, f"msg#{message.telegram_message_id}", message.sender_label]
    if message.reply_to_message_id is not None:
        meta_parts.append(f"reply_to#{message.reply_to_message_id}")
    if message.is_edited:
        meta_parts.append("edited")

    prefix = f"[{' | '.join(meta_parts)}]"
    if message.is_explicit_mention:
        prefix = f"{prefix} [EXPLICIT_MENTION]"

    clean_text = message.text.strip()
    return f"{prefix} {clean_text}"


def chunk_messages(
    messages: list[PreparedMessage],
    *,
    max_chunk_chars: int,
) -> list[str]:
    """Group formatted messages into bounded chronological chunks without dropping messages.

    If an individual message exceeds `max_chunk_chars`, it is truncated with an explicit
    marker so it still appears in the summary input rather than being silently omitted.
    """
    if max_chunk_chars < 1:
        raise ValueError("max_chunk_chars must be positive.")

    chunks: list[str] = []
    current_lines: list[str] = []
    current_len = 0

    for msg in messages:
        line = format_message_line(msg)
        if len(line) > max_chunk_chars:
            marker = " ...[message truncated for context limit]"
            keep = max(0, max_chunk_chars - len(marker))
            line = f"{line[:keep]}{marker}"

        added_len = len(line) if not current_lines else len(line) + 1
        if current_lines and current_len + added_len > max_chunk_chars:
            chunks.append("\n".join(current_lines))
            current_lines = [line]
            current_len = len(line)
        else:
            current_lines.append(line)
            current_len += added_len

    if current_lines:
        chunks.append("\n".join(current_lines))

    return chunks
