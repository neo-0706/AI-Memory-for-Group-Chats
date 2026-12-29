"""Async SQLAlchemy engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from neorecall.core.config import Settings, get_settings


class Database:
    """Manages an async SQLAlchemy engine and session factory without global state."""

    def __init__(
        self,
        database_url: str,
        *,
        echo: bool = False,
        pool_pre_ping: bool = True,
    ) -> None:
        self._engine: AsyncEngine = create_async_engine(
            database_url,
            echo=echo,
            pool_pre_ping=pool_pre_ping,
        )
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            # Keep attributes readable after commit without implicit lazy-load I/O.
            expire_on_commit=False,
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None, *, echo: bool = False) -> Database:
        """Create a `Database` instance from application settings."""
        active_settings = settings if settings is not None else get_settings()
        return cls(active_settings.database_url.get_secret_value(), echo=echo)

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield a transactional `AsyncSession`; commit on success, rollback on error."""
        async with self._session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def check_connection(self) -> None:
        """Verify that PostgreSQL accepts connections and executes a simple query."""
        async with self._engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        """Close all pooled database connections gracefully."""
        await self._engine.dispose()
