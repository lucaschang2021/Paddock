"""WP-3 Real PostgreSQL 16 migration, constraint, and immutability trigger verification."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from alembic import command
from paddock_service.db import DatabaseManager
from tests.conftest import get_test_database_url, make_alembic_config


def test_database_tests_never_fall_back_to_service_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PADDOCK_TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("PADDOCK_DATABASE_URL", "postgresql://localhost/live")
    with pytest.raises(RuntimeError):
        get_test_database_url()
    for name in ["live", "paddock_test?database=live", "postgres"]:
        monkeypatch.setenv("PADDOCK_TEST_DATABASE_URL", f"postgresql://localhost/{name}")
        with pytest.raises(RuntimeError):
            get_test_database_url()


@pytest.mark.asyncio
async def test_alembic_upgrade_downgrade_upgrade_roundtrip() -> None:
    """Prove upgrade (0003) -> downgrade (0002 -> 0001) -> upgrade (0003) in paddock schema."""
    url = get_test_database_url()
    cfg = make_alembic_config(url)

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0002_sprint003_continuous_intel")

    mgr = DatabaseManager(url, pool_size=2, max_overflow=2)
    try:
        async with mgr.session_factory() as session:
            head_0002 = (
                await session.execute(text("SELECT version_num FROM paddock.alembic_version"))
            ).scalar_one()
            assert head_0002 == "0002_sprint003_continuous_intel"
            tables_0002 = set(
                (
                    await session.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'paddock'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert "producer_token" not in tables_0002

        command.downgrade(cfg, "0001_paddock_v1_1")

        async with mgr.session_factory() as session:
            head_0001 = (
                await session.execute(text("SELECT version_num FROM paddock.alembic_version"))
            ).scalar_one()
            assert head_0001 == "0001_paddock_v1_1"
            tables_0001 = set(
                (
                    await session.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'paddock'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert "event_notification" not in tables_0001
            assert "source_schedule_state" not in tables_0001

        command.upgrade(cfg, "head")

        async with mgr.session_factory() as session:
            tables = set(
                (
                    await session.execute(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'paddock'"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert {
                "source",
                "event",
                "observation",
                "event_alias",
                "event_revision",
                "supporting_observation",
                "resolution_review_task",
                "source_fetch_failure",
                "source_schedule_state",
                "scheduler_run_log",
                "source_candidate",
                "event_notification",
                "producer_token",
            }.issubset(tables)

            head = (
                await session.execute(text("SELECT version_num FROM paddock.alembic_version"))
            ).scalar_one()
            assert head == "0003_producer_tokens"
    finally:
        await mgr.dispose()


@pytest.mark.asyncio
async def test_postgres_triggers_and_deferred_constraints(db_manager: DatabaseManager) -> None:
    """Verify append-only event_revision, immutable observation, and deferred FK on PG 16."""
    event_id = uuid.uuid4()
    obs_id = uuid.uuid4()
    now_utc = datetime.now(UTC)

    async with db_manager.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO paddock.source "
                "(id, publisher, tier, source_type, allowed_hosts, enabled) "
                "VALUES ('fia-f1-calendar', 'FIA', 1, 'url', '[\"www.fia.com\"]'::jsonb, true)"
            )
        )
        await session.execute(
            text("INSERT INTO paddock.event (id, current_revision) VALUES (:eid, 1)"),
            {"eid": event_id},
        )
        await session.execute(
            text(
                "INSERT INTO paddock.observation ("
                "id, source_id, external_key, idempotency_key, request_sha256, source_url, "
                "observed_at, body_sha256, facts, state, event_id, "
                "decided_by, decided_at, decision_note"
                ") VALUES ("
                ":oid, 'fia-f1-calendar', 'f1-2026-abu-dhabi', 'idem-1', :rhash, "
                "'https://www.fia.com/news/2026', :obs_at, :bhash, "
                '\'{"kind":"race_weekend","title":"Abu Dhabi GP"}\'::jsonb, '
                "'applied', :eid, 'test', :obs_at, 'initial'"
                ")"
            ),
            {
                "oid": obs_id,
                "rhash": "a" * 64,
                "bhash": "b" * 64,
                "obs_at": now_utc,
                "eid": event_id,
            },
        )
        await session.execute(
            text(
                "INSERT INTO paddock.event_revision ("
                "event_id, revision, kind, activity_category, lifecycle, title, "
                "primary_observation_id, decided_by, reason"
                ") VALUES ("
                ":eid, 1, 'race_weekend', 'race_weekend', 'scheduled', 'Abu Dhabi GP', "
                ":oid, 'test', 'initial'"
                ")"
            ),
            {"eid": event_id, "oid": obs_id},
        )
        await session.commit()

    # 1. Immutable observation evidence columns cannot be updated (SQLSTATE 55000)
    async with db_manager.session_factory() as session:
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                text("UPDATE paddock.observation SET body_sha256 = :h WHERE id = :oid"),
                {"h": "c" * 64, "oid": obs_id},
            )
        assert getattr(exc_info.value.orig, "sqlstate", None) == "55000"
        await session.rollback()

    # 2. Observation rows cannot be deleted (SQLSTATE 55000)
    async with db_manager.session_factory() as session:
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                text("DELETE FROM paddock.observation WHERE id = :oid"),
                {"oid": obs_id},
            )
        assert getattr(exc_info.value.orig, "sqlstate", None) == "55000"
        await session.rollback()

    # 3. Append-only event_revision cannot be updated or deleted (SQLSTATE 55000)
    async with db_manager.session_factory() as session:
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(
                text(
                    "UPDATE paddock.event_revision SET title = 'Mutated' "
                    "WHERE event_id = :eid AND revision = 1"
                ),
                {"eid": event_id},
            )
        assert getattr(exc_info.value.orig, "sqlstate", None) == "55000"
        await session.rollback()

    # 4. Deferred FK rejects dangling event.current_revision on commit
    async with db_manager.session_factory() as session:
        with pytest.raises(IntegrityError):
            await session.execute(
                text("UPDATE paddock.event SET current_revision = 99 WHERE id = :eid"),
                {"eid": event_id},
            )
            await session.commit()
        await session.rollback()
