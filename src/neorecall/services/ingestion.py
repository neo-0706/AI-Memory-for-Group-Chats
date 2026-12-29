"""Application services orchestrating persistence independent of Telegram/aiogram."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from neorecall.db import Database
from neorecall.repositories import (
    EditOutcome,
    GroupMembershipRepository,
    GroupRepository,
    MessageRepository,
    UserRepository,
)


@dataclass(frozen=True)
class IncomingSender:
    """Sender metadata extracted from an incoming Telegram update."""

    telegram_user_id: int
    display_name: str
    username: str | None = None


@dataclass(frozen=True)
class IncomingGroup:
    """Group metadata extracted from an incoming Telegram update."""

    telegram_chat_id: int
    title: str | None = None


@dataclass(frozen=True)
class IncomingMessageData:
    """Framework-agnostic representation of a group message to persist."""

    group: IncomingGroup
    sender: IncomingSender | None
    telegram_message_id: int
    text: str | None
    sent_at: datetime
    edited_at: datetime | None = None
    reply_to_message_id: int | None = None
    telegram_thread_id: int | None = None
    entities: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class IncomingEditedMessageData:
    """Framework-agnostic representation of an edited group message."""

    group: IncomingGroup
    telegram_message_id: int
    text: str | None
    edited_at: datetime
    reply_to_message_id: int | None = None
    entities: list[dict[str, Any]] | None = None


@dataclass(frozen=True)
class IngestionResult:
    """Outcome of persisting an incoming group message."""

    group_id: int
    message_id: int
    created: bool


@dataclass(frozen=True)
class EditResult:
    """Outcome of applying an `edited_message` update."""

    outcome: EditOutcome
    message_id: int | None


@dataclass(frozen=True)
class GroupCollectionStatus:
    """Non-sensitive collection coverage snapshot for a single group."""

    group_known: bool
    message_count: int
    oldest_sent_at: datetime | None
    newest_sent_at: datetime | None


class MessageIngestionService:
    """Coordinates group, user, membership, and message persistence atomically."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def ingest_message(self, data: IncomingMessageData) -> IngestionResult:
        """Persist a group message, sender, group, and activity in one transaction."""
        async with self._db.session() as session:
            groups = GroupRepository(session)
            users = UserRepository(session)
            memberships = GroupMembershipRepository(session)
            messages = MessageRepository(session)

            group = await groups.upsert(
                data.group.telegram_chat_id,
                title=data.group.title,
            )

            sender_id: int | None = None
            if data.sender is not None:
                user = await users.upsert(
                    data.sender.telegram_user_id,
                    display_name=data.sender.display_name,
                    username=data.sender.username,
                )
                sender_id = user.id
                await memberships.update_last_activity(group.id, user.id, data.sent_at)

            message, created = await messages.create_if_absent(
                group_id=group.id,
                telegram_message_id=data.telegram_message_id,
                sender_id=sender_id,
                text=data.text,
                sent_at=data.sent_at,
                edited_at=data.edited_at,
                reply_to_message_id=data.reply_to_message_id,
                telegram_thread_id=data.telegram_thread_id,
                entities=data.entities,
            )

            return IngestionResult(
                group_id=group.id,
                message_id=message.id,
                created=created,
            )

    async def apply_message_edit(self, data: IncomingEditedMessageData) -> EditResult:
        """Apply an edit to a previously stored message without creating duplicates."""
        async with self._db.session() as session:
            groups = GroupRepository(session)
            messages = MessageRepository(session)

            group = await groups.get_by_telegram_chat_id(data.group.telegram_chat_id)
            if group is None:
                return EditResult(outcome="not_found", message_id=None)

            message, outcome = await messages.update_edited_message(
                group_id=group.id,
                telegram_message_id=data.telegram_message_id,
                text=data.text,
                edited_at=data.edited_at,
                reply_to_message_id=data.reply_to_message_id,
                entities=data.entities,
            )
            return EditResult(
                outcome=outcome,
                message_id=message.id if message is not None else None,
            )

    async def get_group_status(self, telegram_chat_id: int) -> GroupCollectionStatus:
        """Return collection coverage statistics for a single Telegram group."""
        async with self._db.session() as session:
            groups = GroupRepository(session)
            messages = MessageRepository(session)

            group = await groups.get_by_telegram_chat_id(telegram_chat_id)
            if group is None:
                return GroupCollectionStatus(
                    group_known=False,
                    message_count=0,
                    oldest_sent_at=None,
                    newest_sent_at=None,
                )

            stats = await messages.get_group_collection_stats(group.id)
            return GroupCollectionStatus(
                group_known=True,
                message_count=stats.message_count,
                oldest_sent_at=stats.oldest_sent_at,
                newest_sent_at=stats.newest_sent_at,
            )
