from __future__ import annotations

import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat, MessageEntity
from aiogram.types import Message as TelegramMessage
from aiogram.types import User as TelegramUser

from neorecall.ai import CatchupSummary, LLMConfigurationError, LLMProviderError
from neorecall.bot import create_dispatcher, register_bot_commands, run_bot
from neorecall.bot.extractors import (
    extract_display_name,
    extract_edited_message,
    extract_incoming_message,
)
from neorecall.bot.handlers.commands import (
    BOT_COMMANDS,
    handle_catchup,
    handle_help,
    handle_start,
    handle_status,
)
from neorecall.bot.handlers.messages import (
    handle_edited_group_message,
    handle_group_message,
)
from neorecall.core.config import Settings
from neorecall.services import CatchupReport, EditResult, GroupCollectionStatus, IngestionResult

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)


def _make_tg_user(
    user_id: int = 111,
    *,
    first_name: str = "Ali",
    last_name: str | None = "Rezaei",
    username: str | None = "alirezaei",
    is_bot: bool = False,
) -> TelegramUser:
    return TelegramUser(
        id=user_id,
        is_bot=is_bot,
        first_name=first_name,
        last_name=last_name,
        username=username,
    )


def _make_tg_message(
    *,
    message_id: int = 10,
    chat_id: int = -1001234567890,
    chat_type: ChatType = ChatType.SUPERGROUP,
    chat_title: str | None = "Project Team",
    from_user: TelegramUser | None = None,
    text: str | None = "Hello @bob!",
    caption: str | None = None,
    entities: list[MessageEntity] | None = None,
    caption_entities: list[MessageEntity] | None = None,
    reply_to_message_id: int | None = None,
    message_thread_id: int | None = None,
    edit_date: int | None = None,
) -> TelegramMessage:
    reply_to = None
    if reply_to_message_id is not None:
        reply_to = TelegramMessage(
            message_id=reply_to_message_id,
            date=NOW,
            chat=Chat(id=chat_id, type=chat_type, title=chat_title),
            text="original",
        )
    return TelegramMessage(
        message_id=message_id,
        date=NOW,
        edit_date=edit_date,
        chat=Chat(id=chat_id, type=chat_type, title=chat_title),
        from_user=from_user,
        text=text,
        caption=caption,
        entities=entities,
        caption_entities=caption_entities,
        reply_to_message=reply_to,
        message_thread_id=message_thread_id,
    )


def _make_answerable_message(
    *,
    chat_type: ChatType = ChatType.SUPERGROUP,
    chat_id: int = -1001234567890,
    message_id: int = 1,
    text: str | None = "hi",
    from_user: TelegramUser | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        chat=SimpleNamespace(id=chat_id, type=chat_type, title="Team"),
        from_user=from_user,
        message_id=message_id,
        text=text,
        caption=None,
        entities=None,
        caption_entities=None,
        reply_to_message=None,
        message_thread_id=None,
        date=NOW,
        edit_date=None,
        answer=AsyncMock(),
    )


def test_extract_display_name_fallbacks() -> None:
    assert extract_display_name(_make_tg_user(first_name="Sara", last_name="K")) == "Sara K"
    assert extract_display_name(_make_tg_user(first_name="Sara", last_name=None)) == "Sara"
    assert (
        extract_display_name(_make_tg_user(first_name=" ", last_name=None, username="sara"))
        == "sara"
    )
    assert (
        extract_display_name(
            _make_tg_user(user_id=99, first_name=" ", last_name=None, username=None)
        )
        == "User 99"
    )


def test_extract_incoming_message_preserves_metadata_and_mention_entities() -> None:
    mentioned_user = _make_tg_user(user_id=222, first_name="Bob", last_name=None, username="bob")
    entities = [
        MessageEntity(type="mention", offset=0, length=4),
        MessageEntity(type="text_mention", offset=5, length=3, user=mentioned_user),
    ]
    msg = _make_tg_message(
        message_id=77,
        from_user=_make_tg_user(),
        text="@bob Bob please check",
        entities=entities,
        reply_to_message_id=50,
        message_thread_id=12,
    )

    data = extract_incoming_message(msg)

    assert data is not None
    assert data.group.telegram_chat_id == -1001234567890
    assert data.group.title == "Project Team"
    assert data.sender is not None
    assert data.sender.telegram_user_id == 111
    assert data.sender.display_name == "Ali Rezaei"
    assert data.sender.username == "alirezaei"
    assert data.telegram_message_id == 77
    assert data.reply_to_message_id == 50
    assert data.telegram_thread_id == 12
    assert data.sent_at == NOW
    assert data.entities is not None
    assert data.entities[0]["type"] == "mention"
    assert data.entities[1]["type"] == "text_mention"
    assert data.entities[1]["user"]["id"] == 222


def test_extract_incoming_message_supports_captions_and_anonymous_senders() -> None:
    msg = _make_tg_message(
        text=None,
        caption="Photo caption @ali",
        caption_entities=[MessageEntity(type="mention", offset=14, length=4)],
        from_user=None,
    )
    data = extract_incoming_message(msg)
    assert data is not None
    assert data.sender is None
    assert data.text == "Photo caption @ali"
    assert data.entities == [{"type": "mention", "offset": 14, "length": 4}]


def test_extract_incoming_message_skips_private_bot_commands_and_non_text() -> None:
    assert extract_incoming_message(_make_tg_message(chat_type=ChatType.PRIVATE)) is None
    assert extract_incoming_message(_make_tg_message(chat_type=ChatType.CHANNEL)) is None
    assert extract_incoming_message(_make_tg_message(from_user=_make_tg_user(is_bot=True))) is None
    assert (
        extract_incoming_message(
            _make_tg_message(
                text="/catchup",
                entities=[MessageEntity(type="bot_command", offset=0, length=8)],
            )
        )
        is None
    )
    assert extract_incoming_message(_make_tg_message(text=None, caption=None)) is None

    # Regular text starting with "/" (not marked as a bot_command entity) is kept.
    path_msg = _make_tg_message(text="/etc/nginx/nginx.conf", entities=None)
    assert extract_incoming_message(path_msg) is not None


def test_extract_edited_message() -> None:
    edit_ts = datetime(2026, 12, 29, 10, 5, tzinfo=UTC)
    msg = _make_tg_message(
        text="Updated text",
        edit_date=int(edit_ts.timestamp()),
        from_user=_make_tg_user(),
        reply_to_message_id=9,
    )
    data = extract_edited_message(msg)
    assert data is not None
    assert data.text == "Updated text"
    assert data.edited_at == edit_ts
    assert data.reply_to_message_id == 9


async def test_command_handlers_responses() -> None:
    msg = _make_answerable_message()

    await handle_start(msg)  # type: ignore[arg-type]
    start_text = msg.answer.call_args.args[0]
    assert "NeoRecall" in start_text
    assert "Privacy Mode" in start_text

    msg.answer.reset_mock()
    await handle_help(msg)  # type: ignore[arg-type]
    help_text = msg.answer.call_args.args[0]
    for cmd in ("/start", "/help", "/status", "/catchup"):
        assert cmd in help_text


async def test_catchup_handler_delivery_progress_and_error_paths() -> None:
    def _make_catchup_service() -> AsyncMock:
        svc = AsyncMock()
        svc.try_acquire = lambda chat_id, user_id: True
        svc.release = lambda chat_id, user_id: None
        return svc

    # Private chat rejected.
    private_msg = _make_answerable_message(chat_type=ChatType.PRIVATE, chat_id=55)
    private_svc = _make_catchup_service()
    await handle_catchup(private_msg, private_svc)  # type: ignore[arg-type]
    assert "inside a Telegram group" in private_msg.answer.call_args.args[0]
    private_svc.prepare_catchup.assert_not_awaited()

    # Concurrent in-flight request rejected without duplicate LLM work.
    user = _make_tg_user()
    msg = _make_answerable_message(from_user=user)
    busy_svc = _make_catchup_service()
    busy_svc.try_acquire = lambda chat_id, user_id: False
    await handle_catchup(msg, busy_svc)  # type: ignore[arg-type]
    assert "already being prepared" in msg.answer.call_args.args[0]
    busy_svc.prepare_catchup.assert_not_awaited()

    # Successful delivery edits progress message AND calls mark_catchup_delivered.
    progress = SimpleNamespace(edit_text=AsyncMock())
    msg = _make_answerable_message(from_user=user)
    msg.answer.return_value = progress
    ok_svc = _make_catchup_service()
    ready_report = CatchupReport(
        outcome="ready",
        group_db_id=1,
        user_db_id=2,
        window_start=NOW,
        window_end=NOW,
        is_first_catchup=True,
        message_count=3,
        chunk_count=1,
        summary=CatchupSummary(overview="Team aligned on launch."),
    )
    ok_svc.prepare_catchup.return_value = ready_report
    await handle_catchup(msg, ok_svc)  # type: ignore[arg-type]
    assert "Team aligned on launch." in progress.edit_text.call_args.args[0]
    assert progress.edit_text.call_args.kwargs.get("parse_mode") == ParseMode.HTML
    ok_svc.mark_catchup_delivered.assert_awaited_once_with(ready_report)

    # LLM failure does NOT advance progress.
    progress.edit_text.reset_mock()
    err_svc = _make_catchup_service()
    err_svc.prepare_catchup.side_effect = LLMProviderError("provider 500 secret")
    await handle_catchup(msg, err_svc)  # type: ignore[arg-type]
    assert "temporarily unavailable" in progress.edit_text.call_args.args[0]
    assert "secret" not in progress.edit_text.call_args.args[0]
    err_svc.mark_catchup_delivered.assert_not_awaited()

    # Missing LLM configuration gives clear message and does NOT advance progress.
    progress.edit_text.reset_mock()
    cfg_svc = _make_catchup_service()
    cfg_svc.prepare_catchup.side_effect = LLMConfigurationError("LLM_API_KEY missing")
    await handle_catchup(msg, cfg_svc)  # type: ignore[arg-type]
    assert "LLM_API_KEY" in progress.edit_text.call_args.args[0]
    cfg_svc.mark_catchup_delivered.assert_not_awaited()

    # Telegram delivery failure does NOT advance progress.
    deliv_svc = _make_catchup_service()
    deliv_svc.prepare_catchup.return_value = ready_report
    progress.edit_text.side_effect = [
        TelegramAPIError(method=AsyncMock(), message="network error"),
        None,
    ]
    await handle_catchup(msg, deliv_svc)  # type: ignore[arg-type]
    deliv_svc.mark_catchup_delivered.assert_not_awaited()


async def test_status_command_private_group_and_error_paths() -> None:
    service = AsyncMock()

    private_msg = _make_answerable_message(chat_type=ChatType.PRIVATE, chat_id=123)
    await handle_status(private_msg, service)  # type: ignore[arg-type]
    assert "running normally" in private_msg.answer.call_args.args[0]
    service.get_group_status.assert_not_awaited()

    group_msg = _make_answerable_message()
    service.get_group_status.return_value = GroupCollectionStatus(
        group_known=False,
        message_count=0,
        oldest_sent_at=None,
        newest_sent_at=None,
    )
    await handle_status(group_msg, service)  # type: ignore[arg-type]
    assert "Collected messages in this group: 0" in group_msg.answer.call_args.args[0]

    group_msg.answer.reset_mock()
    service.get_group_status.return_value = GroupCollectionStatus(
        group_known=True,
        message_count=12,
        oldest_sent_at=NOW,
        newest_sent_at=NOW,
    )
    await handle_status(group_msg, service)  # type: ignore[arg-type]
    status_text = group_msg.answer.call_args.args[0]
    assert "12" in status_text
    assert "2026-12-29 10:00 UTC" in status_text

    group_msg.answer.reset_mock()
    service.get_group_status.side_effect = RuntimeError("db offline")
    await handle_status(group_msg, service)  # type: ignore[arg-type]
    error_text = group_msg.answer.call_args.args[0]
    assert "could not read collection status" in error_text
    assert "db offline" not in error_text


async def test_message_handlers_handle_db_errors_without_logging_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_text = "private salary discussion"
    service = AsyncMock()
    service.ingest_message.side_effect = RuntimeError("db timeout")
    service.apply_message_edit.return_value = EditResult(outcome="updated", message_id=1)

    tg_msg = _make_tg_message(text=secret_text, from_user=_make_tg_user())
    with caplog.at_level(logging.INFO):
        await handle_group_message(tg_msg, service)

    assert "Failed to persist group message" in caplog.text
    assert secret_text not in caplog.text

    caplog.clear()
    service.ingest_message.side_effect = None
    service.ingest_message.return_value = IngestionResult(group_id=1, message_id=2, created=True)
    with caplog.at_level(logging.INFO):
        await handle_group_message(tg_msg, service)
    assert "Processed group message" in caplog.text
    assert secret_text not in caplog.text

    edited_msg = _make_tg_message(
        text="edited private text",
        edit_date=int(NOW.timestamp()),
        from_user=_make_tg_user(),
    )
    await handle_edited_group_message(edited_msg, service)
    service.apply_message_edit.assert_awaited_once()


def test_dispatcher_orders_commands_before_messages_and_resolves_update_types() -> None:
    dp = create_dispatcher(AsyncMock(), AsyncMock())
    assert [router.name for router in dp.sub_routers] == ["commands", "messages"]
    used = set(dp.resolve_used_update_types())
    assert {"message", "edited_message"} <= used


async def test_run_bot_initializes_and_disposes_resources_cleanly() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="INFO",
        telegram_bot_token="123456:test-token",
        database_url="postgresql+asyncpg://neorecall:secret@localhost:5432/neorecall",
    )
    fake_db = AsyncMock()
    fake_llm = AsyncMock()
    fake_bot = AsyncMock()
    fake_bot.session = AsyncMock()
    fake_bot.set_my_commands = AsyncMock()
    fake_dp = AsyncMock()
    fake_dp.resolve_used_update_types = lambda: ["message", "edited_message"]
    fake_dp.start_polling.side_effect = RuntimeError("polling interrupted")

    with (
        patch("neorecall.bot.app.Database.from_settings", return_value=fake_db),
        patch("neorecall.bot.app.OpenAICompatibleProvider.from_settings", return_value=fake_llm),
        patch("neorecall.bot.app.create_bot", return_value=fake_bot),
        patch("neorecall.bot.app.create_dispatcher", return_value=fake_dp),
        pytest.raises(RuntimeError, match="polling interrupted"),
    ):
        await run_bot(settings)

    fake_db.check_connection.assert_awaited_once()
    fake_bot.set_my_commands.assert_awaited_once_with(list(BOT_COMMANDS))
    fake_dp.start_polling.assert_awaited_once()
    fake_llm.close.assert_awaited_once()
    fake_bot.session.close.assert_awaited_once()
    fake_db.dispose.assert_awaited_once()


async def test_bot_commands_definition_and_registration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected = {"start", "help", "status", "catchup"}
    assert {item.command for item in BOT_COMMANDS} == expected
    assert len(BOT_COMMANDS) == len(expected)
    for item in BOT_COMMANDS:
        assert not item.command.startswith("/")
        assert item.command == item.command.lower()
        assert 1 <= len(item.description) <= 256

    bot = AsyncMock()
    with caplog.at_level(logging.INFO):
        assert await register_bot_commands(bot) is True
    bot.set_my_commands.assert_awaited_once_with(list(BOT_COMMANDS))
    assert "Registered Telegram bot commands" in caplog.text

    caplog.clear()
    failing_bot = AsyncMock()
    failing_bot.set_my_commands.side_effect = TelegramAPIError(
        method=AsyncMock(),
        message="rate limited",
    )
    with caplog.at_level(logging.ERROR):
        assert await register_bot_commands(failing_bot) is False
    assert "Failed to register Telegram bot commands" in caplog.text
