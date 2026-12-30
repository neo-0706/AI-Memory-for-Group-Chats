"""Command handlers for NeoRecall MVP."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import Router
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import BotCommand
from aiogram.types import Message as TelegramMessage

from neorecall.ai import LLMConfigurationError, LLMProviderError
from neorecall.bot.extractors import extract_display_name
from neorecall.bot.formatting import render_catchup_messages
from neorecall.services import (
    CatchupService,
    IncomingGroup,
    IncomingSender,
    MessageIngestionService,
)

logger = logging.getLogger(__name__)

_GROUP_TYPES = frozenset({ChatType.GROUP, ChatType.SUPERGROUP})

# Single source of truth for both Telegram's command menu and /help output.
BOT_COMMANDS: tuple[BotCommand, ...] = (
    BotCommand(command="start", description="Start NeoRecall and learn how to use it"),
    BotCommand(command="help", description="Show available commands and usage info"),
    BotCommand(command="status", description="Show bot status and collection coverage"),
    BotCommand(command="catchup", description="Summarize missed group messages"),
)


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
        "3. Use /catchup for a summary, /status for coverage, and /help for commands.\n\n"
        "Note: NeoRecall only stores eligible messages received after it joins and "
        "cannot access earlier chat history."
    )


async def handle_help(message: TelegramMessage) -> None:
    lines = ["Available NeoRecall commands:"]
    lines.extend(f"/{item.command} — {item.description}" for item in BOT_COMMANDS)
    await message.answer("\n".join(lines))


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


async def _safe_update_notice(
    progress_msg: TelegramMessage | None, fallback_msg: TelegramMessage, text: str
) -> None:
    if progress_msg is not None:
        try:
            await progress_msg.edit_text(text)
            return
        except TelegramAPIError:
            pass
    try:
        await fallback_msg.answer(text)
    except TelegramAPIError:
        logger.warning(
            "Failed to deliver catch-up notice to Telegram",
            extra={"chat_id": fallback_msg.chat.id},
        )


async def handle_catchup(
    message: TelegramMessage,
    catchup_service: CatchupService,
) -> None:
    """Generate and deliver a catch-up summary, advancing progress only after delivery."""
    if message.chat.type not in _GROUP_TYPES:
        await message.answer("Run /catchup inside a Telegram group to summarize missed messages.")
        return

    if message.from_user is None:
        await message.answer(
            "NeoRecall cannot track personal catch-up progress for anonymous or channel senders."
        )
        return

    chat_id = message.chat.id
    user = message.from_user
    if not catchup_service.try_acquire(chat_id, user.id):
        await message.answer(
            "A catch-up summary for you is already being prepared. Please wait a moment."
        )
        return

    progress_msg: TelegramMessage | None = None
    requester_name = extract_display_name(user)
    try:
        try:
            progress_msg = await message.answer("Preparing your catch-up summary...")
        except TelegramAPIError:
            logger.warning("Failed to send catch-up progress notice", extra={"chat_id": chat_id})

        report = await catchup_service.prepare_catchup(
            group=IncomingGroup(telegram_chat_id=chat_id, title=message.chat.title),
            requester=IncomingSender(
                telegram_user_id=user.id,
                display_name=requester_name,
                username=user.username,
            ),
        )
        chunks = render_catchup_messages(report, requester_name=requester_name)

        # Deliver every chunk before advancing last_catchup_at.
        if progress_msg is not None:
            await progress_msg.edit_text(chunks[0], parse_mode=ParseMode.HTML)
            for chunk in chunks[1:]:
                await message.answer(chunk, parse_mode=ParseMode.HTML)
        else:
            for chunk in chunks:
                await message.answer(chunk, parse_mode=ParseMode.HTML)

        if report.outcome == "ready":
            await catchup_service.mark_catchup_delivered(report)

        logger.info(
            "Completed catch-up request",
            extra={
                "chat_id": chat_id,
                "user_id": user.id,
                "outcome": report.outcome,
                "message_count": report.message_count,
                "chunk_count": report.chunk_count,
            },
        )
    except LLMConfigurationError:
        logger.warning("Catch-up requested while LLM is not configured", extra={"chat_id": chat_id})
        await _safe_update_notice(
            progress_msg,
            message,
            "AI summarization is not configured yet. Please set LLM_API_KEY and try again. "
            "Your catch-up progress was not changed.",
        )
    except LLMProviderError:
        logger.exception("LLM provider failed during catch-up", extra={"chat_id": chat_id})
        await _safe_update_notice(
            progress_msg,
            message,
            "The AI summary provider is temporarily unavailable. Please try again later. "
            "Your catch-up progress was not changed.",
        )
    except TelegramAPIError:
        logger.exception("Telegram delivery failed during catch-up", extra={"chat_id": chat_id})
        await _safe_update_notice(
            progress_msg,
            message,
            "NeoRecall could not deliver your full catch-up summary. "
            "Your catch-up progress was not changed.",
        )
    except Exception:
        logger.exception("Unexpected error during catch-up", extra={"chat_id": chat_id})
        await _safe_update_notice(
            progress_msg,
            message,
            "NeoRecall could not generate your catch-up summary right now. Please try again later. "
            "Your catch-up progress was not changed.",
        )
    finally:
        catchup_service.release(chat_id, user.id)


def build_commands_router() -> Router:
    """Create a fresh Router for MVP bot commands (no global router state)."""
    router = Router(name="commands")
    router.message.register(handle_start, Command("start"))
    router.message.register(handle_help, Command("help"))
    router.message.register(handle_status, Command("status"))
    router.message.register(handle_catchup, Command("catchup"))
    return router
