"""Command handlers for NeoRecall MVP."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import Message as TelegramMessage

from neorecall.services import MessageIngestionService

logger = logging.getLogger(__name__)

_GROUP_TYPES = frozenset({ChatType.GROUP, ChatType.SUPERGROUP})


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


async def handle_start(message: TelegramMessage) -> None:
    await message.answer(
        "Welcome to NeoRecall!\n\n"
        "NeoRecall helps members of general-purpose Telegram groups catch up on "
        "messages they missed while away.\n\n"
        "Basic setup for groups:\n"
        "1. Add NeoRecall to your group.\n"
        "2. Disable Bot Privacy Mode in @BotFather (or grant admin message access) "
        "so it can receive regular group messages.\n"
        "3. Use /status to check collection coverage and /help to list commands.\n\n"
        "Note: NeoRecall only stores eligible messages received after it joins and "
        "cannot access earlier chat history."
    )


async def handle_help(message: TelegramMessage) -> None:
    await message.answer(
        "Available NeoRecall commands:\n"
        "/start — Overview and group setup instructions\n"
        "/help — List available commands\n"
        "/status — Show bot health and message collection coverage\n"
        "/catchup — Catch-up report (placeholder; AI summaries are not yet implemented)"
    )


async def handle_status(
    message: TelegramMessage,
    ingestion_service: MessageIngestionService,
) -> None:
    if message.chat.type not in _GROUP_TYPES:
        await message.answer(
            "NeoRecall is running normally.\n"
            "Run /status inside a group to see that group's message collection coverage."
        )
        return

    try:
        status = await ingestion_service.get_group_status(message.chat.id)
    except Exception:
        logger.exception(
            "Failed to retrieve group collection status",
            extra={"chat_id": message.chat.id},
        )
        await message.answer(
            "NeoRecall could not read collection status right now. Please try again later."
        )
        return

    if not status.group_known or status.message_count == 0:
        await message.answer(
            "NeoRecall is running normally.\n"
            "Collected messages in this group: 0\n"
            "No eligible messages have been stored yet. Make sure Privacy Mode is disabled "
            "(or appropriate admin permissions are granted) so regular messages are delivered."
        )
        return

    coverage_lines = [
        "NeoRecall is running normally.",
        f"Collected messages in this group: {status.message_count}",
    ]
    if status.oldest_sent_at is not None:
        coverage_lines.append(f"Earliest stored message: {_format_utc(status.oldest_sent_at)}")
    if status.newest_sent_at is not None:
        coverage_lines.append(f"Latest stored message: {_format_utc(status.newest_sent_at)}")
    coverage_lines.append(
        "Only messages received after collection began are stored (no pre-join history)."
    )
    await message.answer("\n".join(coverage_lines))


async def handle_catchup(message: TelegramMessage) -> None:
    await message.answer(
        "Message collection is active for eligible messages, "
        "but catch-up summaries are not yet implemented in this MVP milestone.\n\n"
        "No summary has been generated, and NeoRecall cannot access messages sent "
        "before collection began."
    )


def build_commands_router() -> Router:
    """Create a fresh Router for MVP bot commands (no global router state)."""
    router = Router(name="commands")
    router.message.register(handle_start, Command("start"))
    router.message.register(handle_help, Command("help"))
    router.message.register(handle_status, Command("status"))
    router.message.register(handle_catchup, Command("catchup"))
    return router
