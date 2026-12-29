"""Repository for Telegram user persistence."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from neorecall.models.user import User


class UserRepository:
    """Async data-access helpers for `User` records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_telegram_id(self, telegram_user_id: int) -> User | None:
        stmt = select(User).where(User.telegram_user_id == telegram_user_id)
        return await self._session.scalar(stmt)

    async def upsert(
        self,
        telegram_user_id: int,
        *,
        display_name: str,
        username: str | None = None,
    ) -> User:
        """Create a user or update profile fields atomically."""
        stmt = pg_insert(User).values(
            telegram_user_id=telegram_user_id,
            display_name=display_name,
            username=username,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["telegram_user_id"],
            set_={
                "display_name": stmt.excluded.display_name,
                "username": stmt.excluded.username,
                "updated_at": func.now(),
            },
        ).returning(User)
        # populate_existing ensures an already-loaded User in the session identity
        # map is refreshed with the values written by ON CONFLICT DO UPDATE.
        result = await self._session.execute(stmt, execution_options={"populate_existing": True})
        user = result.scalar_one()
        await self._session.flush()
        return user
