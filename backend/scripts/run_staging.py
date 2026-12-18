"""Staging entrypoint for Paddock Event Radar v1.1 API (`http://127.0.0.1:8010`).

Performs preflight secret & WP-3 safety validation, applies `alembic upgrade head`,
verifies PostgreSQL 16 schema readiness, configures `structlog` JSON logging, and
starts Uvicorn serving the FastAPI application.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import structlog  # noqa: E402
import uvicorn  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402

from alembic import command  # noqa: E402
from paddock_service.config import Settings, get_settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.logging_config import configure_logging  # noqa: E402
from paddock_service.main import create_app  # noqa: E402
from paddock_service.service import PaddockService  # noqa: E402

FORBIDDEN_PLACEHOLDERS = (
    "replace_with_",
    "changeme",
    "example",
    "your_password",
    "<password>",
)


def _load_env_file(env_file: Path) -> None:
    if not env_file.exists():
        raise FileNotFoundError(f"Staging env file not found: {env_file}")
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = value.strip().strip('"').strip("'")
        if clean_key:
            os.environ[clean_key] = clean_val
    get_settings.cache_clear()


def _attach_optional_file_sink(log_file: Path | None, level: str) -> None:
    if log_file is None:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    root_logger.addHandler(file_handler)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )


def validate_staging_secrets(settings: Settings) -> dict[str, str | int | bool]:
    """Validate database credentials & WP-3 fail-closed invariants without logging secrets."""
    db_url = settings.require_database_url()
    parsed = urlsplit(db_url)
    password = parsed.password or ""
    lowered_pw = password.casefold()
    if len(password) < 16 or any(tok in lowered_pw for tok in FORBIDDEN_PLACEHOLDERS):
        raise RuntimeError(
            "Refusing to start Staging API with weak, missing, or placeholder database password"
        )
    if settings.browser_dynamic_enabled:
        raise RuntimeError("PADDOCK_BROWSER_DYNAMIC_ENABLED must be False in staging")
    return {
        "db_host": parsed.hostname or "unknown",
        "db_port": parsed.port or 5432,
        "db_name": parsed.path.lstrip("/"),
        "db_user": parsed.username or "unknown",
        "browser_dynamic_enabled": settings.browser_dynamic_enabled,
    }


def run_alembic_upgrade_head(database_url: str) -> None:
    alembic_ini = BACKEND_DIR / "alembic.ini"
    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(cfg, "head")


async def verify_database_ready(settings: Settings) -> tuple[str, str | None]:
    db = DatabaseManager.from_settings(settings)
    try:
        async with db.session_factory() as session:
            svc = PaddockService(session)
            is_ready, db_state, head = await svc.check_readiness(settings.expected_migration_head)
            if not is_ready:
                raise RuntimeError(
                    f"Database readiness check failed: state={db_state}, head={head}, "
                    f"expected={settings.expected_migration_head}"
                )
            return db_state, head
    finally:
        await db.dispose()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Paddock Staging API server.")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional untracked .env file path.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.environ.get("PADDOCK_STAGING_BIND_HOST", "127.0.0.1"),
        help="Bind host (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PADDOCK_STAGING_PORT", "8010")),
        help="Bind port (default: 8010).",
    )
    parser.add_argument(
        "--skip-migrations",
        action="store_true",
        help="Skip `alembic upgrade head` on startup.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run secret validation, migrations, and DB readiness check, then exit 0.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=None,
        help="Optional untracked JSON log file path (in addition to stdout).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.env_file is not None:
        _load_env_file(args.env_file)

    settings = Settings()
    configure_logging(settings.log_level)
    _attach_optional_file_sink(args.log_file, settings.log_level)
    log = structlog.get_logger("paddock_service.staging")

    audit = validate_staging_secrets(settings)
    log.info(
        "staging_preflight_validated",
        environment=settings.environment,
        version=settings.api_version,
        **audit,
    )

    if not args.skip_migrations:
        run_alembic_upgrade_head(settings.require_database_url())
        log.info("staging_migrations_applied", target_revision="head")

    db_state, migration_head = asyncio.run(verify_database_ready(settings))
    log.info(
        "staging_database_ready",
        database=db_state,
        migration_head=migration_head,
        bind_host=args.host,
        bind_port=args.port,
    )

    if args.check_only:
        return 0

    app = create_app(settings=settings)
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        access_log=False,
        log_level=settings.log_level.lower(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
