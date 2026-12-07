"""Thin $0 Vercel Hobby ASGI entrypoint for Paddock Event Radar.

Reuses `paddock_service.main:create_app` without duplicating backend logic:
- Normalizes Vercel/Neon `DATABASE_URL` / `DATABASE_URL_UNPOOLED` (`postgres://` ->
  `postgresql+asyncpg://`) and translates libpq TLS query params (`sslmode`,
  `channel_binding`) for `asyncpg` with `CERT_REQUIRED`.
- Runs an advisory-locked, cold-start-retried `alembic upgrade head` once when
  `PADDOCK_AUTO_MIGRATE=true` (skipping `/health/live` so liveness stays instant).
- Enforces `PADDOCK_BROWSER_DYNAMIC_ENABLED=false` (fail-closed WP-3 gate).
"""

from __future__ import annotations

import asyncio
import os
import ssl
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg
import structlog
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI, Request, Response

from alembic import command as alembic_command
from paddock_service.config import Settings, get_settings
from paddock_service.main import create_app

logger = structlog.get_logger("paddock_service.vercel_entry")

_PADDOCK_MIGRATION_LOCK_KEY = 728_194_021_991
_TLS_SSLMODES: frozenset[str] = frozenset({"require", "verify-ca", "verify-full"})
_STRIPPED_ASYNCPG_PARAMS: frozenset[str] = frozenset({"sslmode", "channel_binding"})

_MIGRATION_DONE = False
_MIGRATION_LOCK = asyncio.Lock()


def normalize_asyncpg_scheme(raw_url: str) -> str:
    """Normalize `postgres://` or `postgresql://` into `postgresql+asyncpg://`."""
    cleaned = raw_url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+asyncpg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    return cleaned


def prepare_asyncpg_engine_args(database_url: str) -> tuple[str, dict[str, Any]]:
    """Translate libpq-style Neon/Supabase params into asyncpg-safe URL + connect_args."""
    normalized = normalize_asyncpg_scheme(database_url)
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
            raise ValueError(f"Unsupported DATABASE_URL sslmode parameter: {sslmode_value}")

    cleaned_query = urlencode(kept_params, doseq=True)
    cleaned_url = urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, cleaned_query, parsed.fragment)
    )
    return cleaned_url, connect_args


def normalize_vercel_env(env: dict[str, str] | None = None) -> dict[str, str]:
    """Normalize Vercel/Neon environment variables without side-effecting external I/O."""
    target = os.environ if env is None else env
    raw_db = (
        target.get("PADDOCK_DATABASE_URL")
        or target.get("DATABASE_URL")
        or target.get("DATABASE_URL_UNPOOLED")
        or ""
    ).strip()
    if raw_db:
        target["PADDOCK_DATABASE_URL"] = normalize_asyncpg_scheme(raw_db)

    defaults = {
        "PADDOCK_ENVIRONMENT": "production",
        "PADDOCK_LOG_LEVEL": "INFO",
        "PADDOCK_AUTO_MIGRATE": "true",
        "PADDOCK_DB_POOL_SIZE": "5",
        "PADDOCK_DB_MAX_OVERFLOW": "5",
        "PADDOCK_BROWSER_DYNAMIC_ENABLED": "false",
    }
    for key, value in defaults.items():
        target.setdefault(key, value)
    return dict(target)


def resolve_migration_database_url(env: Mapping[str, str] | None = None) -> str:
    """Prefer `DATABASE_URL_UNPOOLED` for DDL migrations on Neon, falling back to runtime URL."""
    source = os.environ if env is None else env
    raw = (
        source.get("DATABASE_URL_UNPOOLED")
        or source.get("PADDOCK_DATABASE_URL")
        or source.get("DATABASE_URL")
        or ""
    ).strip()
    if not raw:
        raise RuntimeError(
            "DATABASE_URL_UNPOOLED, PADDOCK_DATABASE_URL, or DATABASE_URL is required"
        )
    return normalize_asyncpg_scheme(raw)


def _auto_migrate_enabled(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    raw = source.get("PADDOCK_AUTO_MIGRATE", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _run_alembic_upgrade_sync(database_url: str) -> None:
    backend_dir = Path(__file__).resolve().parent
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    alembic_command.upgrade(cfg, "head")


async def _read_paddock_alembic_head(conn: asyncpg.Connection) -> str | None:
    try:
        row = await conn.fetchrow("SELECT version_num FROM paddock.alembic_version LIMIT 1")
        if row is not None and row["version_num"]:
            return str(row["version_num"])
    except asyncpg.PostgresError:
        pass
    try:
        row = await conn.fetchrow("SELECT version_num FROM alembic_version LIMIT 1")
        if row is not None and row["version_num"]:
            return str(row["version_num"])
    except asyncpg.PostgresError:
        return None
    return None


async def ensure_database_migrated(
    *,
    expected_head: str | None = None,
    migration_runner: Callable[[str], None] = _run_alembic_upgrade_sync,
) -> bool:
    """Run guarded one-time `alembic upgrade head` with Neon cold-start retry & advisory lock."""
    global _MIGRATION_DONE
    if _MIGRATION_DONE or not _auto_migrate_enabled():
        _MIGRATION_DONE = True
        return False

    async with _MIGRATION_LOCK:
        if _MIGRATION_DONE:
            return False

        target_head = expected_head or get_settings().expected_migration_head
        migration_url = resolve_migration_database_url()
        cleaned_url, connect_args = prepare_asyncpg_engine_args(migration_url)
        asyncpg_dsn = cleaned_url.replace("postgresql+asyncpg://", "postgresql://", 1)

        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                conn = await asyncpg.connect(asyncpg_dsn, **connect_args)
                try:
                    current_head = await _read_paddock_alembic_head(conn)
                    if current_head == target_head:
                        _MIGRATION_DONE = True
                        return False

                    await conn.execute("SELECT pg_advisory_lock($1)", _PADDOCK_MIGRATION_LOCK_KEY)
                    try:
                        current_head = await _read_paddock_alembic_head(conn)
                        if current_head == target_head:
                            _MIGRATION_DONE = True
                            return False
                        await asyncio.to_thread(migration_runner, migration_url)
                        _MIGRATION_DONE = True
                        logger.info("vercel_auto_migrate_complete", target_head=target_head)
                        return True
                    finally:
                        await conn.execute(
                            "SELECT pg_advisory_unlock($1)", _PADDOCK_MIGRATION_LOCK_KEY
                        )
                finally:
                    await conn.close()
            except (OSError, asyncpg.PostgresError) as exc:
                last_exc = exc
                logger.warning(
                    "vercel_auto_migrate_retry",
                    attempt=attempt + 1,
                    error=type(exc).__name__,
                )
                if attempt < 2:
                    await asyncio.sleep(float(attempt + 1))

        assert last_exc is not None
        raise last_exc


def create_vercel_app(settings: Settings | None = None) -> FastAPI:
    """Build the Vercel ASGI FastAPI app wrapping `paddock_service.main:create_app`."""
    normalize_vercel_env()
    get_settings.cache_clear()
    resolved_settings = settings or get_settings()
    asgi_app = create_app(settings=resolved_settings)

    @asgi_app.middleware("http")
    async def _vercel_auto_migrate_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if not _MIGRATION_DONE and request.url.path != "/health/live":
            await ensure_database_migrated(
                expected_head=resolved_settings.expected_migration_head
            )
        return await call_next(request)

    return asgi_app


app: FastAPI = create_vercel_app()
