"""Pure helpers converting aiogram `Message` objects into service DTOs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from aiogram.enums import ChatType
from aiogram.types import Message as TelegramMessage
from aiogram.types import MessageEntity
from aiogram.types import User as TelegramUser

from neorecall.services.ingestion import (
    IncomingEditedMessageData,
    IncomingGroup,
    IncomingMessageData,
    IncomingSender,
)

GROUP_CHAT_TYPES = frozenset({ChatType.GROUP, ChatType.SUPERGROUP})


def _to_utc(value: datetime | int) -> datetime:
    if isinstance(value, int):
        return datetime.fromtimestamp(value, tz=UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_group_chat(message: TelegramMessage) -> bool:
    return message.chat.type in GROUP_CHAT_TYPES


def is_bot_command(message: TelegramMessage) -> bool:
    """Return True when the message starts with a Telegram `bot_command` entity."""
    entities = message.entities or ()
    return any(entity.type == "bot_command" and entity.offset == 0 for entity in entities)


def extract_display_name(user: TelegramUser) -> str:
    parts = [part.strip() for part in (user.first_name, user.last_name or "") if part.strip()]
    if parts:
        return " ".join(parts)
    if user.username:
        return user.username
    return f"User {user.id}"


def _serialize_entities(entities: list[MessageEntity] | None) -> list[dict[str, Any]] | None:
    if not entities:
        return None
    return [entity.model_dump(mode="json", exclude_none=True) for entity in entities]


def _extract_text_and_entities(
    message: TelegramMessage,
) -> tuple[str | None, list[dict[str, Any]] | None]:
    if message.text is not None:
        return message.text, _serialize_entities(message.entities)
    if message.caption is not None:
        return message.caption, _serialize_entities(message.caption_entities)
    return None, None


def _extract_sender(user: TelegramUser | None) -> IncomingSender | None:
    if user is None:
        return None
    return IncomingSender(
        telegram_user_id=user.id,
        display_name=extract_display_name(user),
        username=user.username,
    )


def extract_incoming_message(message: TelegramMessage) -> IncomingMessageData | None:
    """Convert an eligible group message to `IncomingMessageData`, or `None` to skip."""
    if not is_group_chat(message):
        return None
    if message.from_user is not None and message.from_user.is_bot:
        return None
    if is_bot_command(message):
        return None

    text, entities = _extract_text_and_entities(message)
    if text is None:
        return None

    reply_to_id = message.reply_to_message.message_id if message.reply_to_message else None
    edited_at = _to_utc(message.edit_date) if message.edit_date is not None else None

    return IncomingMessageData(
        group=IncomingGroup(
            telegram_chat_id=message.chat.id,
            title=message.chat.title,
        ),
        sender=_extract_sender(message.from_user),
        telegram_message_id=message.message_id,
        text=text,
        sent_at=_to_utc(message.date),
        edited_at=edited_at,
        reply_to_message_id=reply_to_id,
        telegram_thread_id=message.message_thread_id,
        entities=entities,
    )


def extract_edited_message(message: TelegramMessage) -> IncomingEditedMessageData | None:
    """Convert an eligible edited group message, or `None` to skip."""
    if not is_group_chat(message):
        return None
    if message.from_user is not None and message.from_user.is_bot:
        return None
    if is_bot_command(message):
        return None

    text, entities = _extract_text_and_entities(message)
    if text is None:
        return None

    edit_timestamp = message.edit_date if message.edit_date is not None else message.date
    reply_to_id = message.reply_to_message.message_id if message.reply_to_message else None

    return IncomingEditedMessageData(
        group=IncomingGroup(
            telegram_chat_id=message.chat.id,
            title=message.chat.title,
        ),
        telegram_message_id=message.message_id,
        text=text,
        edited_at=_to_utc(edit_timestamp),
        reply_to_message_id=reply_to_id,
        entities=entities,
    )
