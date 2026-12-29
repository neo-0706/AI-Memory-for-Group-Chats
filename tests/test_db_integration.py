from __future__ import annotations

import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.types import Chat, MessageEntity, Update
from aiogram.types import Message as TelegramMessage
from aiogram.types import User as TelegramUser
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from neorecall.bot import create_dispatcher
from neorecall.core.config import get_settings
from neorecall.db import Database
from neorecall.models import Group, GroupMembership, Message, User
from neorecall.repositories import (
    GroupMembershipRepository,
    GroupRepository,
    MessageRepository,
    UserRepository,
)
from neorecall.services import (
    IncomingEditedMessageData,
    IncomingGroup,
    IncomingMessageData,
    IncomingSender,
    MessageIngestionService,
)

pytestmark = pytest.mark.integration

BIG_TG_USER_ID = 7_500_000_123
BIG_TG_CHAT_ID = -100_234_567_890


@pytest.fixture
async def db() -> AsyncIterator[Database]:
    instance = Database.from_settings(get_settings())
    try:
        yield instance
    finally:
        await instance.dispose()


@pytest.fixture
async def db_session(db: Database) -> AsyncIterator[AsyncSession]:
    """Provide an isolated real-PostgreSQL session that always rolls back."""
    async with db.engine.connect() as conn:
        outer_tx = await conn.begin()
        session = AsyncSession(
            bind=conn,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await outer_tx.rollback()


async def test_postgres_connection(db: Database) -> None:
    await db.check_connection()


def test_db_cli_check_succeeds() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "neorecall.db.cli", "check"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


async def test_user_and_group_upsert_with_64bit_telegram_ids(db_session: AsyncSession) -> None:
    users = UserRepository(db_session)
    groups = GroupRepository(db_session)

    user = await users.upsert(BIG_TG_USER_ID, display_name="Alice", username="alice")
    assert user.id > 0
    assert user.telegram_user_id == BIG_TG_USER_ID
    assert user.username == "alice"
    assert user.created_at.tzinfo is not None

    updated_user = await users.upsert(
        BIG_TG_USER_ID,
        display_name="Alice Updated",
        username="alice_new",
    )
    assert updated_user.id == user.id
    assert updated_user.display_name == "Alice Updated"
    assert updated_user.username == "alice_new"
    assert (await users.get_by_telegram_id(BIG_TG_USER_ID)) is not None

    group = await groups.upsert(BIG_TG_CHAT_ID, title="Engineering")
    assert group.telegram_chat_id == BIG_TG_CHAT_ID
    assert group.title == "Engineering"

    # Passing title=None preserves the previously recorded title.
    preserved_group = await groups.upsert(BIG_TG_CHAT_ID, title=None)
    assert preserved_group.id == group.id
    assert preserved_group.title == "Engineering"

    renamed_group = await groups.upsert(BIG_TG_CHAT_ID, title="Core Team")
    assert renamed_group.title == "Core Team"
    assert (await groups.get_by_telegram_chat_id(BIG_TG_CHAT_ID)) is not None


async def test_membership_relationships_and_monotonic_activity(db_session: AsyncSession) -> None:
    users = UserRepository(db_session)
    groups = GroupRepository(db_session)
    memberships = GroupMembershipRepository(db_session)

    user = await users.upsert(BIG_TG_USER_ID + 1, display_name="Bob")
    group = await groups.upsert(BIG_TG_CHAT_ID - 1, title="Friends")

    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = t1 + timedelta(hours=2)
    t_earlier = t1 - timedelta(hours=1)

    membership = await memberships.upsert(group.id, user.id)
    assert membership.last_activity_at is None

    membership = await memberships.update_last_activity(group.id, user.id, t1)
    assert membership.last_activity_at == t1

    # Earlier activity and None must never move last_activity_at backward or clear it.
    membership = await memberships.update_last_activity(group.id, user.id, t_earlier)
    assert membership.last_activity_at == t1
    membership = await memberships.upsert(group.id, user.id, last_activity_at=None)
    assert membership.last_activity_at == t1

    membership = await memberships.update_last_activity(group.id, user.id, t2)
    assert await memberships.get_last_activity(group.id, user.id) == t2

    # Verify ORM relationships load cleanly.
    loaded_membership = await db_session.scalar(
        select(GroupMembership).where(GroupMembership.id == membership.id)
    )
    assert loaded_membership is not None
    loaded_user = await db_session.scalar(select(User).where(User.id == user.id))
    loaded_group = await db_session.scalar(select(Group).where(Group.id == group.id))
    assert loaded_user is not None and loaded_group is not None
    assert loaded_membership.user_id == loaded_user.id
    assert loaded_membership.group_id == loaded_group.id


async def test_duplicate_message_handling_and_group_isolation(db_session: AsyncSession) -> None:
    users = UserRepository(db_session)
    groups = GroupRepository(db_session)
    messages = MessageRepository(db_session)

    user = await users.upsert(BIG_TG_USER_ID + 2, display_name="Carol")
    group_a = await groups.upsert(BIG_TG_CHAT_ID - 2, title="Group A")
    group_b = await groups.upsert(BIG_TG_CHAT_ID - 3, title="Group B")
    sent_at = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

    msg_a, created = await messages.create_if_absent(
        group_id=group_a.id,
        telegram_message_id=101,
        sender_id=user.id,
        text="hello A",
        sent_at=sent_at,
        telegram_thread_id=55,
    )
    assert created is True
    assert await messages.exists(group_a.id, 101) is True
    assert await messages.exists(group_b.id, 101) is False

    # Re-delivering the same message in the same group returns existing row safely.
    dup_msg, dup_created = await messages.create_if_absent(
        group_id=group_a.id,
        telegram_message_id=101,
        sender_id=user.id,
        text="duplicate payload",
        sent_at=sent_at,
    )
    assert dup_created is False
    assert dup_msg.id == msg_a.id
    assert dup_msg.text == "hello A"

    # Surrounding transaction remains usable after duplicate conflict.
    msg_b, created_b = await messages.create_if_absent(
        group_id=group_b.id,
        telegram_message_id=101,
        sender_id=None,  # Anonymous admin / channel sender
        text="hello B",
        sent_at=sent_at,
    )
    assert created_b is True
    assert msg_b.sender_id is None
    assert msg_b.id != msg_a.id


async def test_time_range_retrieval_and_latest_user_message(db_session: AsyncSession) -> None:
    users = UserRepository(db_session)
    groups = GroupRepository(db_session)
    messages = MessageRepository(db_session)

    alice = await users.upsert(BIG_TG_USER_ID + 3, display_name="Alice")
    bob = await users.upsert(BIG_TG_USER_ID + 4, display_name="Bob")
    group_a = await groups.upsert(BIG_TG_CHAT_ID - 4, title="Alpha")
    group_b = await groups.upsert(BIG_TG_CHAT_ID - 5, title="Beta")

    t0 = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=10)
    t2 = t0 + timedelta(minutes=20)
    t3 = t0 + timedelta(minutes=30)

    await messages.create_if_absent(
        group_id=group_a.id, telegram_message_id=1, sender_id=alice.id, text="m1", sent_at=t0
    )
    # Two messages sharing timestamp t1 should order by telegram_message_id ASC.
    await messages.create_if_absent(
        group_id=group_a.id, telegram_message_id=3, sender_id=bob.id, text="m3", sent_at=t1
    )
    await messages.create_if_absent(
        group_id=group_a.id, telegram_message_id=2, sender_id=bob.id, text="m2", sent_at=t1
    )
    await messages.create_if_absent(
        group_id=group_a.id, telegram_message_id=4, sender_id=alice.id, text="m4", sent_at=t2
    )
    await messages.create_if_absent(
        group_id=group_a.id, telegram_message_id=5, sender_id=bob.id, text="m5", sent_at=t3
    )
    await messages.create_if_absent(
        group_id=group_b.id, telegram_message_id=1, sender_id=alice.id, text="other", sent_at=t3
    )

    # Default catch-up interval is (after, before].
    missed = await messages.list_by_group_and_time_range(group_a.id, after=t0, before=t2)
    assert [m.telegram_message_id for m in missed] == [2, 3, 4]

    inclusive = await messages.list_by_group_and_time_range(
        group_a.id,
        after=t0,
        before=t2,
        start_inclusive=True,
        end_inclusive=False,
    )
    assert [m.telegram_message_id for m in inclusive] == [1, 2, 3]

    limited = await messages.list_by_group_and_time_range(group_a.id, after=t0, limit=2)
    assert [m.telegram_message_id for m in limited] == [2, 3]

    assert await messages.get_latest_message_timestamp_for_user(group_a.id, alice.id) == t2
    assert await messages.get_latest_message_timestamp_for_user(group_a.id, bob.id) == t3
    assert await messages.get_latest_message_timestamp_for_user(group_b.id, bob.id) is None


async def test_foreign_key_and_unique_constraints_enforced(db_session: AsyncSession) -> None:
    user = User(telegram_user_id=BIG_TG_USER_ID + 10, display_name="Dana")
    group = Group(telegram_chat_id=BIG_TG_CHAT_ID - 10, title="Constraints")
    db_session.add_all([user, group])
    await db_session.flush()

    msg = Message(
        group_id=group.id,
        sender_id=user.id,
        telegram_message_id=999,
        text="first",
        sent_at=datetime(2026, 12, 4, 10, 0, tzinfo=UTC),
    )
    db_session.add(msg)
    await db_session.flush()

    # Duplicate (group_id, telegram_message_id) raises IntegrityError.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Message(
                    group_id=group.id,
                    sender_id=user.id,
                    telegram_message_id=999,
                    text="duplicate",
                    sent_at=datetime(2026, 12, 4, 10, 1, tzinfo=UTC),
                )
            )
            await db_session.flush()

    # Missing group foreign key raises IntegrityError.
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Message(
                    group_id=999_999_999,
                    sender_id=user.id,
                    telegram_message_id=1000,
                    text="orphan",
                    sent_at=datetime(2026, 12, 4, 10, 2, tzinfo=UTC),
                )
            )
            await db_session.flush()

    # Deleting user sets Message.sender_id to NULL rather than deleting the message.
    await db_session.delete(user)
    await db_session.flush()
    await db_session.refresh(msg)
    assert msg.sender_id is None

    # Deleting group cascades to its messages.
    await db_session.delete(group)
    await db_session.flush()
    assert await db_session.scalar(select(Message).where(Message.id == msg.id)) is None


async def test_database_session_rolls_back_real_transaction_on_error(db: Database) -> None:
    test_tg_user_id = 8_999_000_001
    with pytest.raises(RuntimeError, match="abort"):
        async with db.session() as session:
            users = UserRepository(session)
            await users.upsert(test_tg_user_id, display_name="ShouldRollback")
            raise RuntimeError("abort")

    async with db.session() as session:
        users = UserRepository(session)
        assert await users.get_by_telegram_id(test_tg_user_id) is None


async def test_alembic_downgrade_and_upgrade_round_trip(db: Database) -> None:
    def _run_alembic(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stderr}"

    _run_alembic("downgrade", "base")
    try:
        async with db.engine.connect() as conn:
            tables_after_down = set(await conn.run_sync(lambda sc: inspect(sc).get_table_names()))
        assert {"users", "groups", "group_memberships", "messages"}.isdisjoint(tables_after_down)
    finally:
        _run_alembic("upgrade", "head")

    async with db.engine.connect() as conn:
        tables_after_up = set(await conn.run_sync(lambda sc: inspect(sc).get_table_names()))
    assert {"users", "groups", "group_memberships", "messages"} <= tables_after_up


async def test_ingestion_service_and_aiogram_pipeline_round_trip(db: Database) -> None:
    """Test real aiogram Update -> handler -> service -> PostgreSQL flow."""
    service = MessageIngestionService(db)
    dp = create_dispatcher(service)
    fake_bot = AsyncMock(spec=Bot)

    tg_chat_id = -100_777_666_555
    tg_user_id = 7_777_666_555
    sent_at = datetime(2026, 12, 29, 11, 0, tzinfo=UTC)
    edited_at = sent_at + timedelta(minutes=3)

    # 1. Clean up any leftover data before and after so DB remains tidy.
    async def _cleanup() -> None:
        async with db.session() as session:
            group = await GroupRepository(session).get_by_telegram_chat_id(tg_chat_id)
            if group is not None:
                await session.delete(group)
            user = await UserRepository(session).get_by_telegram_id(tg_user_id)
            if user is not None:
                await session.delete(user)

    await _cleanup()
    try:
        # Feed a real aiogram Update with reply_to, forum thread, and mention entities.
        chat = Chat(id=tg_chat_id, type=ChatType.SUPERGROUP, title="Integration Group")
        sender = TelegramUser(
            id=tg_user_id,
            is_bot=False,
            first_name="Nima",
            last_name="Dev",
            username="nimadev",
        )
        reply_target = TelegramMessage(message_id=10, date=sent_at, chat=chat, text="earlier")
        incoming = TelegramMessage(
            message_id=11,
            date=sent_at,
            chat=chat,
            from_user=sender,
            text="@alice please review",
            entities=[MessageEntity(type="mention", offset=0, length=6)],
            reply_to_message=reply_target,
            message_thread_id=42,
        )
        await dp.feed_update(fake_bot, Update(update_id=1, message=incoming))

        # Re-delivering the exact same update must be idempotent (no duplicate row).
        await dp.feed_update(fake_bot, Update(update_id=2, message=incoming))

        status = await service.get_group_status(tg_chat_id)
        assert status.group_known is True
        assert status.message_count == 1
        assert status.oldest_sent_at == sent_at
        assert status.newest_sent_at == sent_at

        # Feed an edited_message update for message 11.
        edited = TelegramMessage(
            message_id=11,
            date=sent_at,
            edit_date=int(edited_at.timestamp()),
            chat=chat,
            from_user=sender,
            text="@alice please review urgently",
            entities=[MessageEntity(type="mention", offset=0, length=6)],
            reply_to_message=reply_target,
            message_thread_id=42,
        )
        await dp.feed_update(fake_bot, Update(update_id=3, edited_message=edited))

        async with db.session() as session:
            group = await GroupRepository(session).get_by_telegram_chat_id(tg_chat_id)
            assert group is not None
            stored = await MessageRepository(session).get_by_telegram_id(group.id, 11)
            assert stored is not None
            assert stored.text == "@alice please review urgently"
            assert stored.sent_at == sent_at
            assert stored.edited_at == edited_at
            assert stored.reply_to_message_id == 10
            assert stored.telegram_thread_id == 42
            assert stored.entities == [{"type": "mention", "offset": 0, "length": 6}]

        # Stale out-of-order edit must not overwrite newer edit.
        stale = await service.apply_message_edit(
            IncomingEditedMessageData(
                group=IncomingGroup(telegram_chat_id=tg_chat_id, title="Integration Group"),
                telegram_message_id=11,
                text="stale text",
                edited_at=sent_at + timedelta(minutes=1),
            )
        )
        assert stale.outcome == "stale"

        # Editing an unknown message returns not_found and creates no row.
        missing = await service.apply_message_edit(
            IncomingEditedMessageData(
                group=IncomingGroup(telegram_chat_id=tg_chat_id, title="Integration Group"),
                telegram_message_id=999,
                text="ghost edit",
                edited_at=edited_at,
            )
        )
        assert missing.outcome == "not_found"
        assert (await service.get_group_status(tg_chat_id)).message_count == 1

        # Sending /catchup command must NOT create a message or overwrite last_activity_at.
        catchup_msg = TelegramMessage(
            message_id=12,
            date=sent_at + timedelta(hours=1),
            chat=chat,
            from_user=sender,
            text="/catchup",
            entities=[MessageEntity(type="bot_command", offset=0, length=8)],
        )
        await dp.feed_update(fake_bot, Update(update_id=4, message=catchup_msg))
        assert (await service.get_group_status(tg_chat_id)).message_count == 1

        async with db.session() as session:
            group = await GroupRepository(session).get_by_telegram_chat_id(tg_chat_id)
            user = await UserRepository(session).get_by_telegram_id(tg_user_id)
            assert group is not None and user is not None
            last_act = await GroupMembershipRepository(session).get_last_activity(group.id, user.id)
            assert last_act == sent_at

        # Direct service ingest with anonymous sender works cleanly too.
        anon = await service.ingest_message(
            IncomingMessageData(
                group=IncomingGroup(telegram_chat_id=tg_chat_id, title="Integration Group"),
                sender=None,
                telegram_message_id=13,
                text="Anonymous announcement",
                sent_at=sent_at + timedelta(minutes=5),
            )
        )
        assert anon.created is True
        assert (await service.get_group_status(tg_chat_id)).message_count == 2

        # Unused dataclass check via explicit sender path:
        dup = await service.ingest_message(
            IncomingMessageData(
                group=IncomingGroup(telegram_chat_id=tg_chat_id, title="Integration Group"),
                sender=IncomingSender(
                    telegram_user_id=tg_user_id,
                    display_name="Nima Dev",
                    username="nimadev",
                ),
                telegram_message_id=11,
                text="duplicate ignored",
                sent_at=sent_at,
            )
        )
        assert dup.created is False
    finally:
        await _cleanup()
