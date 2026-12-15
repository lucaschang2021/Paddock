"""Idempotent CLI to bootstrap Paddock default sources (all 5 Muse Cloud feeds + official web/RSS).

Usage:
    python scripts/bootstrap_sources.py --dry-run
    python scripts/bootstrap_sources.py --json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from paddock_service.config import Settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.service import DEFAULT_BOOTSTRAP_SOURCES, PaddockService  # noqa: E402


async def _run(*, database_url: str, update_existing_hosts: bool) -> dict[str, object]:
    mgr = DatabaseManager(database_url, pool_size=2, max_overflow=2)
    try:
        async with mgr.session_factory() as session:
            svc = PaddockService(session)
            result = await svc.bootstrap_default_sources(
                update_existing_hosts=update_existing_hosts
            )
            return {
                "created": list(result.created),
                "updated": list(result.updated),
                "existing": list(result.existing),
                "total_defined": len(DEFAULT_BOOTSTRAP_SOURCES),
            }
    finally:
        await mgr.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently register Paddock default Muse Cloud & official web/RSS sources."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the default sources that would be registered without touching the database.",
    )
    parser.add_argument(
        "--no-update-hosts",
        action="store_true",
        help="Do not union allowed_hosts on already-registered sources.",
    )
    parser.add_argument(
        "--database-url-env",
        default="PADDOCK_DATABASE_URL",
        help="Environment variable holding PostgreSQL DSN (falls back to DATABASE_URL).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON summary.",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        summary = {
            "dry_run": True,
            "sources": [
                {
                    "source_id": s.source_id,
                    "publisher": s.publisher,
                    "tier": s.tier,
                    "source_type": s.source_type,
                    "enabled": s.enabled,
                    "allowed_hosts_count": len(s.allowed_hosts),
                }
                for s in DEFAULT_BOOTSTRAP_SOURCES
            ],
            "total_defined": len(DEFAULT_BOOTSTRAP_SOURCES),
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    raw_dsn = (
        os.environ.get(args.database_url_env, "").strip()
        or os.environ.get("DATABASE_URL", "").strip()
    )
    settings = Settings(database_url=raw_dsn)
    db_url = settings.require_database_url()
    result = asyncio.run(
        _run(database_url=db_url, update_existing_hosts=not args.no_update_hosts)
    )
    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            f"Bootstrap complete: created={len(result['created'])} "
            f"updated={len(result['updated'])} existing={len(result['existing'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
