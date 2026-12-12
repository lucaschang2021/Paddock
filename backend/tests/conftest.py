"""Shared real PostgreSQL 16 test fixtures (zero SQLite mocks, zero hardcoded secrets)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import hash_producer_token
from paddock_service.main import create_app
from paddock_service.models import SourceModel

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def get_test_database_url() -> str:
    """Resolve real PostgreSQL 16 test DSN from environment variables."""
    # DB tests TRUNCATE with CASCADE and run migration downgrades. Never inherit
    # the API's DSN, including when invoked from a deployment shell.
    value = os.environ.get("PADDOCK_TEST_DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("Set PADDOCK_TEST_DATABASE_URL for a disposable *_test database")
    url = make_url(value)
    if (url.drivername not in {"postgresql", "postgresql+asyncpg"}
            or not (url.database or "").endswith("_test") or url.query):
        raise RuntimeError("Require a dedicated PostgreSQL *_test database without DSN overrides")
    return url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)


def make_alembic_config(database_url: str) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    url = get_test_database_url()
    cfg = make_alembic_config(url)
    command.upgrade(cfg, "head")
    return url


@pytest_asyncio.fixture
async def db_manager(migrated_database_url: str) -> AsyncIterator[DatabaseManager]:
    mgr = DatabaseManager(migrated_database_url, pool_size=5, max_overflow=10)
    async with mgr.session_factory() as session:
        ver = (await session.execute(text("SHOW server_version"))).scalar_one()
        assert str(ver).startswith("16."), f"Expected PostgreSQL 16, got {ver}"
        await session.execute(
            text(
                "TRUNCATE TABLE "
                "paddock.supporting_observation, "
                "paddock.resolution_review_task, "
                "paddock.event_alias, "
                "paddock.event_revision, "
                "paddock.observation, "
                "paddock.event, "
                "paddock.source_fetch_failure, "
                "paddock.source "
                "RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()
    try:
        yield mgr
    finally:
        await mgr.dispose()


@pytest_asyncio.fixture
async def db_session(db_manager: DatabaseManager) -> AsyncIterator[AsyncSession]:
    async with db_manager.session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def api_client(
    migrated_database_url: str,
    db_manager: DatabaseManager,
) -> AsyncIterator[AsyncClient]:
    settings = Settings(
        database_url=migrated_database_url,
        environment="test",
        log_level="WARNING",
    )
    app = create_app(settings=settings, db_manager=db_manager)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


SeedSourceFn = Callable[..., Coroutine[Any, Any, tuple[SourceModel, str]]]


@pytest.fixture
def seed_source(db_manager: DatabaseManager) -> SeedSourceFn:
    async def _seed(
        *,
        source_id: str = "f1-exhibition-official",
        publisher: str = "Formula 1 Exhibition",
        tier: int = 2,
        source_type: str = "url",
        allowed_hosts: list[str] | None = None,
        enabled: bool = True,
        raw_token: str | None = None,
    ) -> tuple[SourceModel, str]:
        token = raw_token or f"test-token-{source_id}"
        row = SourceModel(
            id=source_id,
            publisher=publisher,
            tier=tier,
            source_type=source_type,
            recommended_mode="native_static",
            allowed_hosts=allowed_hosts or ["f1exhibition.com", "www.f1exhibition.com"],
            poll_interval_minutes=60,
            authority_scope="Official non-race exhibition",
            token_sha256=hash_producer_token(token),
            enabled=enabled,
        )
        async with db_manager.session_factory() as session:
            session.add(row)
            await session.commit()
        return row, token

    return _seed
