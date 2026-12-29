"""Repository for collected Telegram messages."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from neorecall.models.message import Message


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
        telegram_thread_id: int | None = None,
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
                telegram_thread_id=telegram_thread_id,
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

    async def list_by_group_and_time_range(
        self,
        group_id: int,
        *,
        after: datetime | None = None,
        before: datetime | None = None,
        start_inclusive: bool = False,
        end_inclusive: bool = True,
        limit: int | None = None,
    ) -> list[Message]:
        """Return messages for a group within the given interval, ordered chronologically.

        By default, uses `(after, before]` semantics matching catch-up intervals:
        messages strictly after the user's last recorded activity and up to request time.
        """
        stmt = select(Message).where(Message.group_id == group_id)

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
