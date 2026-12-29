"""Repository for Telegram group persistence."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from neorecall.models.group import Group


class GroupRepository:
    """Async data-access helpers for `Group` records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_telegram_chat_id(self, telegram_chat_id: int) -> Group | None:
        stmt = select(Group).where(Group.telegram_chat_id == telegram_chat_id)
        return await self._session.scalar(stmt)

    async def upsert(
        self,
        telegram_chat_id: int,
        *,
        title: str | None = None,
    ) -> Group:
        """Create a group or update its title atomically (preserving title if omitted)."""
        stmt = pg_insert(Group).values(
            telegram_chat_id=telegram_chat_id,
            title=title,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["telegram_chat_id"],
            set_={
                "title": func.coalesce(stmt.excluded.title, Group.title),
                "updated_at": func.now(),
            },
        ).returning(Group)
        # populate_existing refreshes any cached Group instance in the identity map.
        result = await self._session.execute(stmt, execution_options={"populate_existing": True})
        group = result.scalar_one()
        await self._session.flush()
        return group
