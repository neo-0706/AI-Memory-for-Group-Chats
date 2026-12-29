"""Repository for group membership and user activity timestamps."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from neorecall.models.membership import GroupMembership


class GroupMembershipRepository:
    """Async data-access helpers for `GroupMembership` records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, group_id: int, user_id: int) -> GroupMembership | None:
        stmt = select(GroupMembership).where(
            GroupMembership.group_id == group_id,
            GroupMembership.user_id == user_id,
        )
        return await self._session.scalar(stmt)

    async def upsert(
        self,
        group_id: int,
        user_id: int,
        *,
        last_activity_at: datetime | None = None,
    ) -> GroupMembership:
        """Ensure membership exists and advance `last_activity_at` monotonically."""
        stmt = pg_insert(GroupMembership).values(
            group_id=group_id,
            user_id=user_id,
            last_activity_at=last_activity_at,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["group_id", "user_id"],
            set_={
                # PostgreSQL GREATEST ignores NULL, preventing regression or accidental clearing.
                "last_activity_at": func.greatest(
                    GroupMembership.last_activity_at,
                    stmt.excluded.last_activity_at,
                ),
                "updated_at": func.now(),
            },
        ).returning(GroupMembership)
        # populate_existing refreshes any cached GroupMembership in the identity map.
        result = await self._session.execute(stmt, execution_options={"populate_existing": True})
        membership = result.scalar_one()
        await self._session.flush()
        return membership

    async def get_last_activity(self, group_id: int, user_id: int) -> datetime | None:
        stmt = select(GroupMembership.last_activity_at).where(
            GroupMembership.group_id == group_id,
            GroupMembership.user_id == user_id,
        )
        return await self._session.scalar(stmt)

    async def update_last_activity(
        self,
        group_id: int,
        user_id: int,
        activity_at: datetime,
    ) -> GroupMembership:
        """Record user activity timestamp without moving an existing timestamp backward."""
        return await self.upsert(group_id, user_id, last_activity_at=activity_at)

    async def get_last_catchup(self, group_id: int, user_id: int) -> datetime | None:
        stmt = select(GroupMembership.last_catchup_at).where(
            GroupMembership.group_id == group_id,
            GroupMembership.user_id == user_id,
        )
        return await self._session.scalar(stmt)

    async def update_last_catchup(
        self,
        group_id: int,
        user_id: int,
        catchup_at: datetime,
    ) -> GroupMembership:
        """Advance `last_catchup_at` monotonically without affecting `last_activity_at`."""
        stmt = pg_insert(GroupMembership).values(
            group_id=group_id,
            user_id=user_id,
            last_catchup_at=catchup_at,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["group_id", "user_id"],
            set_={
                "last_catchup_at": func.greatest(
                    GroupMembership.last_catchup_at,
                    stmt.excluded.last_catchup_at,
                ),
                "updated_at": func.now(),
            },
        ).returning(GroupMembership)
        result = await self._session.execute(stmt, execution_options={"populate_existing": True})
        membership = result.scalar_one()
        await self._session.flush()
        return membership
