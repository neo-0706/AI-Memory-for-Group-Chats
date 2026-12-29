"""Repository for collected Telegram messages."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from neorecall.models.message import Message

EditOutcome = Literal["updated", "stale", "not_found"]


@dataclass(frozen=True)
class GroupCollectionStats:
    """Aggregate collection statistics for a single group."""

    message_count: int
    oldest_sent_at: datetime | None
    newest_sent_at: datetime | None


class MessageRepository:
    """Async data-access helpers for `Message` records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_telegram_id(
        self,
        group_id: int,
        telegram_message_id: int,
    ) -> Message | None:
        stmt = select(Message).where(
            Message.group_id == group_id,
            Message.telegram_message_id == telegram_message_id,
        )
        return await self._session.scalar(stmt)

    async def exists(self, group_id: int, telegram_message_id: int) -> bool:
        stmt = select(Message.id).where(
            Message.group_id == group_id,
            Message.telegram_message_id == telegram_message_id,
        )
        return await self._session.scalar(stmt) is not None

    async def create_if_absent(
        self,
        *,
        group_id: int,
        telegram_message_id: int,
        sent_at: datetime,
        sender_id: int | None = None,
        text: str | None = None,
        edited_at: datetime | None = None,
        reply_to_message_id: int | None = None,
        telegram_thread_id: int | None = None,
        entities: list[dict[str, Any]] | None = None,
    ) -> tuple[Message, bool]:
        """Insert a message atomically if not already stored for this group.

        Returns `(message, created)`. Using PostgreSQL `ON CONFLICT DO NOTHING`
        avoids aborting the surrounding transaction on duplicate deliveries.
        """
        stmt = (
            pg_insert(Message)
            .values(
                group_id=group_id,
                telegram_message_id=telegram_message_id,
                sender_id=sender_id,
                text=text,
                sent_at=sent_at,
                edited_at=edited_at,
                reply_to_message_id=reply_to_message_id,
                telegram_thread_id=telegram_thread_id,
                entities=entities,
            )
            .on_conflict_do_nothing(index_elements=["group_id", "telegram_message_id"])
            .returning(Message)
        )
        result = await self._session.execute(stmt)
        created_message = result.scalar_one_or_none()
        if created_message is not None:
            await self._session.flush()
            return created_message, True

        existing = await self.get_by_telegram_id(group_id, telegram_message_id)
        if existing is None:  # pragma: no cover - defensive guard against concurrent delete
            raise RuntimeError(
                f"Message conflict occurred for group_id={group_id}, "
                f"telegram_message_id={telegram_message_id}, but no row was found."
            )
        return existing, False

    async def update_edited_message(
        self,
        *,
        group_id: int,
        telegram_message_id: int,
        text: str | None,
        edited_at: datetime,
        reply_to_message_id: int | None = None,
        entities: list[dict[str, Any]] | None = None,
    ) -> tuple[Message | None, EditOutcome]:
        """Update an existing stored message from a Telegram `edited_message` update.

        Preserves original identity (`id`), `sent_at`, `created_at`, and `sender_id`.
        Returns `(message, outcome)` where outcome is `"updated"`, `"stale"`, or `"not_found"`.
        """
        existing = await self.get_by_telegram_id(group_id, telegram_message_id)
        if existing is None:
            return None, "not_found"

        if existing.edited_at is not None and edited_at < existing.edited_at:
            return existing, "stale"

        existing.text = text
        existing.edited_at = edited_at
        existing.entities = entities
        if reply_to_message_id is not None:
            existing.reply_to_message_id = reply_to_message_id

        await self._session.flush()
        return existing, "updated"

    async def list_by_group_and_time_range(
        self,
        group_id: int,
        *,
        after: datetime | None = None,
        before: datetime | None = None,
        start_inclusive: bool = False,
        end_inclusive: bool = True,
        limit: int | None = None,
        include_sender: bool = False,
    ) -> list[Message]:
        """Return messages for a group within the given interval, ordered chronologically.

        By default, uses `(after, before]` semantics matching catch-up intervals:
        messages strictly after the user's last recorded activity and up to request time.
        """
        stmt = select(Message).where(Message.group_id == group_id)
        if include_sender:
            stmt = stmt.options(selectinload(Message.sender))

        if after is not None:
            stmt = stmt.where(
                Message.sent_at >= after if start_inclusive else Message.sent_at > after
            )
        if before is not None:
            stmt = stmt.where(
                Message.sent_at <= before if end_inclusive else Message.sent_at < before
            )

        stmt = stmt.order_by(Message.sent_at.asc(), Message.telegram_message_id.asc())
        if limit is not None:
            stmt = stmt.limit(limit)

        result = await self._session.scalars(stmt)
        return list(result.all())

    async def get_latest_message_timestamp_for_user(
        self,
        group_id: int,
        user_id: int,
    ) -> datetime | None:
        stmt = select(func.max(Message.sent_at)).where(
            Message.group_id == group_id,
            Message.sender_id == user_id,
        )
        return await self._session.scalar(stmt)

    async def get_group_collection_stats(self, group_id: int) -> GroupCollectionStats:
        """Return message count and time coverage for a single group."""
        stmt = select(
            func.count(Message.id),
            func.min(Message.sent_at),
            func.max(Message.sent_at),
        ).where(Message.group_id == group_id)
        row = (await self._session.execute(stmt)).one()
        return GroupCollectionStats(
            message_count=int(row[0] or 0),
            oldest_sent_at=row[1],
            newest_sent_at=row[2],
        )
