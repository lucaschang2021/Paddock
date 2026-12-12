"""Alembic async environment configuration for Paddock Event Radar (`paddock` schema)."""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from paddock_service.config import Settings
from paddock_service.db import prepare_asyncpg_engine_args
from paddock_service.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
PADDOCK_SCHEMA = "paddock"


def _resolve_database_url() -> str:
    configured = config.get_main_option("sqlalchemy.url")
    if configured:
        return configured
    settings = Settings()
    return settings.require_database_url()


def run_migrations_offline() -> None:
    """Run migrations in offline mode."""
    cleaned_url, _ = prepare_asyncpg_engine_args(_resolve_database_url())
    context.configure(
        url=cleaned_url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=True,
        version_table_schema=PADDOCK_SCHEMA,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _bootstrap_paddock_version_table(connection: Connection) -> None:
    """Ensure `paddock` schema exists and migrate legacy `public.alembic_version` if needed."""
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {PADDOCK_SCHEMA}"))
    has_paddock_ver = (
        connection.execute(text(f"SELECT to_regclass('{PADDOCK_SCHEMA}.alembic_version')"))
        .scalar_one_or_none()
        is not None
    )
    if has_paddock_ver:
        return
    # Only carry over public.alembic_version if Paddock tables already exist in this database
    # (prevents colliding with FlowTracer's own public.alembic_version on a shared Neon DB).
    has_paddock_source = (
        connection.execute(text(f"SELECT to_regclass('{PADDOCK_SCHEMA}.source')"))
        .scalar_one_or_none()
        is not None
    )
    has_public_ver = (
        connection.execute(text("SELECT to_regclass('public.alembic_version')"))
        .scalar_one_or_none()
        is not None
    )
    if has_paddock_source and has_public_ver:
        connection.execute(
            text(
                f"CREATE TABLE {PADDOCK_SCHEMA}.alembic_version AS "
                "SELECT version_num FROM public.alembic_version"
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {PADDOCK_SCHEMA}.alembic_version "
                "ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
            )
        )


def do_run_migrations(connection: Connection) -> None:
    _bootstrap_paddock_version_table(connection)
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=True,
        version_table_schema=PADDOCK_SCHEMA,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    cleaned_url, connect_args = prepare_asyncpg_engine_args(_resolve_database_url())
    connectable = create_async_engine(
        cleaned_url,
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
        await connection.commit()
    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online async mode."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and loop.is_running():
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(asyncio.run, run_async_migrations()).result()
    else:
        asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
