"""Async SQLAlchemy 2.0 engine and session lifecycle management (Neon TLS + PG16 compatible)."""

from __future__ import annotations

import ssl
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from paddock_service.config import Settings

_TLS_SSLMODES: frozenset[str] = frozenset({"require", "verify-ca", "verify-full"})
_STRIPPED_ASYNCPG_PARAMS: frozenset[str] = frozenset({"sslmode", "channel_binding"})


def prepare_asyncpg_engine_args(database_url: str) -> tuple[str, dict[str, Any]]:
    """Translate libpq-style query params (Neon/Supabase) into asyncpg-safe URL + connect_args."""
    normalized = (
        "postgresql+asyncpg://" + database_url[len("postgresql://") :]
        if database_url.startswith("postgresql://")
        else database_url
    )
    parsed = urlsplit(normalized)
    if not parsed.query:
        return normalized, {}

    raw_params = parse_qsl(parsed.query, keep_blank_values=True)
    sslmode_value: str | None = None
    stripped_any = False
    kept_params: list[tuple[str, str]] = []
    for key, value in raw_params:
        lowered = key.lower()
        if lowered == "sslmode":
            candidate = value.strip().lower()
            if sslmode_value is not None and sslmode_value != candidate:
                raise ValueError("Conflicting DATABASE_URL sslmode parameters")
            sslmode_value = candidate
            stripped_any = True
        elif lowered in _STRIPPED_ASYNCPG_PARAMS:
            stripped_any = True
        else:
            kept_params.append((key, value))

    if not stripped_any:
        return normalized, {}

    connect_args: dict[str, Any] = {}
    if sslmode_value is not None:
        if sslmode_value in _TLS_SSLMODES:
            connect_args["ssl"] = ssl.create_default_context()
        elif sslmode_value != "disable":
            raise ValueError("Unsupported DATABASE_URL sslmode parameter")

    cleaned_query = urlencode(kept_params, doseq=True)
    cleaned_url = urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, cleaned_query, parsed.fragment)
    )
    return cleaned_url, connect_args


class DatabaseManager:
    """Owns the SQLAlchemy AsyncEngine and AsyncSession factory for an app instance."""

    def __init__(self, database_url: str, *, pool_size: int = 10, max_overflow: int = 10) -> None:
        cleaned_url, connect_args = prepare_asyncpg_engine_args(database_url)
        self._database_url = cleaned_url
        self.engine: AsyncEngine = create_async_engine(
            cleaned_url,
            pool_pre_ping=True,
            pool_size=pool_size,
            max_overflow=max_overflow,
            connect_args=connect_args,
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
