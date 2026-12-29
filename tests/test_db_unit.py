from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import BigInteger, DateTime

import neorecall.models  # noqa: F401
from neorecall.core.config import Settings
from neorecall.db import Base, Database
from neorecall.db.cli import main as db_cli_main

TEST_DB_URL = "postgresql+asyncpg://neorecall:secret@localhost:5432/neorecall"


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        log_level="INFO",
        telegram_bot_token="123456:test-token",
        database_url=TEST_DB_URL,
    )


async def test_database_from_settings_creates_async_engine_without_connecting() -> None:
    db = Database.from_settings(_make_settings())
    try:
        assert db.engine.dialect.name == "postgresql"
        assert db.engine.dialect.driver == "asyncpg"
        assert db.session_factory.kw.get("expire_on_commit") is False
    finally:
        await db.dispose()


async def test_database_session_commits_on_success_and_rolls_back_on_error() -> None:
    db = Database(TEST_DB_URL)
    fake_session = AsyncMock()

    @asynccontextmanager
    async def _fake_factory() -> AsyncIterator[AsyncMock]:
        yield fake_session

    db._session_factory = _fake_factory  # type: ignore[assignment]
    try:
        async with db.session() as session:
            assert session is fake_session
        fake_session.commit.assert_awaited_once()
        fake_session.rollback.assert_not_awaited()

        fake_session.reset_mock()
        with pytest.raises(RuntimeError, match="boom"):
            async with db.session():
                raise RuntimeError("boom")
        fake_session.commit.assert_not_awaited()
        fake_session.rollback.assert_awaited_once()
    finally:
        await db.dispose()


def test_metadata_registers_all_expected_tables() -> None:
    assert set(Base.metadata.tables.keys()) == {
        "users",
        "groups",
        "group_memberships",
        "messages",
    }


def test_telegram_ids_use_bigint_and_timestamps_are_timezone_aware() -> None:
    tables = Base.metadata.tables

    assert isinstance(tables["users"].c.telegram_user_id.type, BigInteger)
    assert isinstance(tables["groups"].c.telegram_chat_id.type, BigInteger)
    assert isinstance(tables["messages"].c.telegram_message_id.type, BigInteger)
    assert isinstance(tables["messages"].c.reply_to_message_id.type, BigInteger)
    assert isinstance(tables["messages"].c.telegram_thread_id.type, BigInteger)
    assert "entities" in tables["messages"].c

    timestamp_columns = [
        tables["users"].c.created_at,
        tables["users"].c.updated_at,
        tables["groups"].c.created_at,
        tables["groups"].c.updated_at,
        tables["group_memberships"].c.joined_at,
        tables["group_memberships"].c.last_activity_at,
        tables["group_memberships"].c.last_catchup_at,
        tables["group_memberships"].c.created_at,
        tables["group_memberships"].c.updated_at,
        tables["messages"].c.sent_at,
        tables["messages"].c.edited_at,
        tables["messages"].c.created_at,
    ]
    for column in timestamp_columns:
        assert isinstance(column.type, DateTime)
        assert column.type.timezone is True


def test_constraints_and_indexes_match_schema_design() -> None:
    tables = Base.metadata.tables

    membership_uqs = {c.name for c in tables["group_memberships"].constraints if c.name}
    assert "uq_group_memberships_group_user" in membership_uqs
    membership_indexes = {idx.name for idx in tables["group_memberships"].indexes}
    assert "ix_group_memberships_user_id" in membership_indexes

    message_uqs = {c.name for c in tables["messages"].constraints if c.name}
    assert "uq_messages_group_telegram_message" in message_uqs
    message_indexes = {idx.name for idx in tables["messages"].indexes}
    assert {"ix_messages_group_sent_at_id", "ix_messages_group_sender_sent_at"} <= message_indexes

    assert tables["messages"].c.sender_id.nullable is True
    sender_fk = next(iter(tables["messages"].c.sender_id.foreign_keys))
    assert sender_fk.ondelete == "SET NULL"

    group_fk = next(iter(tables["messages"].c.group_id.foreign_keys))
    assert group_fk.ondelete == "CASCADE"


def test_db_cli_rejects_unknown_command() -> None:
    assert db_cli_main(["unknown"]) == 2
