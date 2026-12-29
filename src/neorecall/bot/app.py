"""aiogram bot initialization, dispatcher wiring, and polling lifecycle."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from neorecall.bot.handlers import build_commands_router, build_messages_router
from neorecall.core import Settings, configure_logging, get_settings
from neorecall.db import Database
from neorecall.services import MessageIngestionService

logger = logging.getLogger(__name__)


def create_bot(settings: Settings) -> Bot:
    """Create an aiogram `Bot` instance from validated settings."""
    return Bot(token=settings.telegram_bot_token.get_secret_value())


def create_dispatcher(ingestion_service: MessageIngestionService) -> Dispatcher:
    """Create a `Dispatcher` with commands registered before message ingestion."""
    dispatcher = Dispatcher()
    dispatcher["ingestion_service"] = ingestion_service
    # Commands must be included first so /catchup and other commands are not
    # persisted as regular conversation messages or update last_activity_at.
    dispatcher.include_router(build_commands_router())
    dispatcher.include_router(build_messages_router())
    return dispatcher


async def run_bot(settings: Settings | None = None) -> None:
    """Initialize logging, DB, and bot polling with graceful resource shutdown."""
    active_settings = settings if settings is not None else get_settings()
    configure_logging(active_settings)

    db = Database.from_settings(active_settings)
    bot: Bot | None = None
    try:
        await db.check_connection()
        logger.info("Database connection verified")

        bot = create_bot(active_settings)
        ingestion_service = MessageIngestionService(db)
        dispatcher = create_dispatcher(ingestion_service)

        logger.info(
            "Starting NeoRecall Telegram bot polling",
            extra={"app_env": active_settings.app_env},
        )
        await dispatcher.start_polling(
            bot,
            allowed_updates=dispatcher.resolve_used_update_types(),
        )
    finally:
        if bot is not None:
            await bot.session.close()
        await db.dispose()
        logger.info("NeoRecall shutdown complete")


def main() -> int:
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        logger.info("NeoRecall interrupted by user")
    except Exception:
        logger.exception("NeoRecall terminated due to an unhandled error")
        return 1
    return 0
