"""Async SQLAlchemy 2.0 engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from paddock_service.config import Settings


class DatabaseManager:
    """Owns the SQLAlchemy AsyncEngine and AsyncSession factory for an app instance."""

    def __init__(self, database_url: str, *, pool_size: int = 10, max_overflow: int = 10) -> None:
        normalized = (
            "postgresql+asyncpg://" + database_url[len("postgresql://") :]
            if database_url.startswith("postgresql://")
            else database_url
        )
        self._database_url = normalized
        self.engine: AsyncEngine = create_async_engine(
            normalized,
            pool_pre_ping=True,
            pool_size=pool_size,
            max_overflow=max_overflow,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
            autoflush=False,
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> DatabaseManager:
        return cls(
            settings.require_database_url(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session

    async def dispose(self) -> None:
        await self.engine.dispose()
