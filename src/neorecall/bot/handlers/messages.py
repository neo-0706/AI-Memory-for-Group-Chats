"""Group message ingestion and edit handlers."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import Message as TelegramMessage

from neorecall.bot.extractors import extract_edited_message, extract_incoming_message
from neorecall.services import MessageIngestionService

logger = logging.getLogger(__name__)

_GROUP_FILTER = F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP})


async def handle_group_message(
    message: TelegramMessage,
    ingestion_service: MessageIngestionService,
) -> None:
    """Persist eligible incoming group messages without logging full message content."""
    data = extract_incoming_message(message)
    if data is None:
        logger.debug(
            "Skipped non-eligible group update",
            extra={"chat_id": message.chat.id, "telegram_message_id": message.message_id},
        )
        return

    try:
        result = await ingestion_service.ingest_message(data)
    except Exception:
        logger.exception(
            "Failed to persist group message",
            extra={
                "chat_id": data.group.telegram_chat_id,
                "telegram_message_id": data.telegram_message_id,
            },
        )
        return

    logger.info(
        "Processed group message",
        extra={
            "chat_id": data.group.telegram_chat_id,
            "telegram_message_id": data.telegram_message_id,
            "is_new": result.created,
            "is_reply": data.reply_to_message_id is not None,
            "has_entities": bool(data.entities),
        },
    )


async def handle_edited_group_message(
    message: TelegramMessage,
    ingestion_service: MessageIngestionService,
) -> None:
    """Update previously stored group messages when Telegram sends `edited_message`."""
    data = extract_edited_message(message)
    if data is None:
        logger.debug(
            "Skipped non-eligible edited group update",
            extra={"chat_id": message.chat.id, "telegram_message_id": message.message_id},
        )
        return

    try:
        result = await ingestion_service.apply_message_edit(data)
    except Exception:
        logger.exception(
            "Failed to apply edited group message",
            extra={
                "chat_id": data.group.telegram_chat_id,
                "telegram_message_id": data.telegram_message_id,
            },
        )
        return

    logger.info(
        "Processed edited group message",
        extra={
            "chat_id": data.group.telegram_chat_id,
            "telegram_message_id": data.telegram_message_id,
            "outcome": result.outcome,
        },
    )


def build_messages_router() -> Router:
    """Create a fresh Router for group message ingestion and edits."""
    router = Router(name="messages")
    router.message.register(handle_group_message, _GROUP_FILTER)
    router.edited_message.register(handle_edited_group_message, _GROUP_FILTER)
    return router
