"""Tests for Sprint 003.1 $0 Vercel Hobby ASGI shim & Neon PostgreSQL compatibility."""

from __future__ import annotations

import json
import ssl
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import vercel_entry
from paddock_service.config import Settings

WORKTREE_ROOT = Path(__file__).resolve().parents[2]


def test_vercel_json_and_minimal_requirements_contract() -> None:
    vercel_cfg: dict[str, Any] = json.loads(
        (WORKTREE_ROOT / "vercel.json").read_text(encoding="utf-8")
    )
    backend_svc = vercel_cfg["services"]["backend"]
    assert backend_svc["root"] == "backend"
    assert backend_svc["framework"] == "fastapi"
    assert backend_svc["entrypoint"] == "vercel_entry:app"
    assert vercel_cfg["rewrites"] == [{"source": "/(.*)", "destination": {"service": "backend"}}]

    reqs_raw = (WORKTREE_ROOT / "backend" / "requirements-vercel.txt").read_text(encoding="utf-8")
    req_lines = [
        line.strip().lower()
        for line in reqs_raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    req_blob = "\n".join(req_lines)
    for heavy_pkg in ("scrapling", "celery", "pgvector", "playwright", "patchright", "redis"):
        assert heavy_pkg not in req_blob
    for required_pkg in ("fastapi", "sqlalchemy", "asyncpg", "alembic", "pydantic-settings"):
        assert required_pkg in req_blob


def test_neon_tls_and_scheme_normalization() -> None:
    neon_url = (
        "postgres://neondb_owner:secret@ep-demo-pooler.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require&application_name=paddock"
    )
    cleaned_url, connect_args = vercel_entry.prepare_asyncpg_engine_args(neon_url)
    assert cleaned_url == (
        "postgresql+asyncpg://neondb_owner:secret@ep-demo-pooler.us-east-2.aws.neon.tech/neondb"
        "?application_name=paddock"
    )
    assert isinstance(connect_args.get("ssl"), ssl.SSLContext)

    # Conflicting sslmode parameters must fail closed
    with pytest.raises(ValueError, match="Conflicting"):
        vercel_entry.prepare_asyncpg_engine_args(
            "postgresql://u:p@host/db?sslmode=require&sslmode=disable"
        )

    # Unsupported sslmode parameter must fail closed
    with pytest.raises(ValueError, match="Unsupported"):
        vercel_entry.prepare_asyncpg_engine_args(
            "postgresql://u:p@host/db?sslmode=allow"
        )


def test_normalize_vercel_env_and_fail_closed_browser_gate() -> None:
    env: dict[str, str] = {
        "DATABASE_URL": "postgres://user:pw@ep-pooler.neon.tech/paddock?sslmode=require",
        "DATABASE_URL_UNPOOLED": "postgres://user:pw@ep-direct.neon.tech/paddock?sslmode=require",
    }
    out = vercel_entry.normalize_vercel_env(env)
    assert out["PADDOCK_DATABASE_URL"].startswith("postgresql+asyncpg://")
    assert out["PADDOCK_BROWSER_DYNAMIC_ENABLED"] == "false"
    assert out["PADDOCK_ENVIRONMENT"] == "production"
    assert vercel_entry.resolve_migration_database_url(out).startswith(
        "postgresql+asyncpg://user:pw@ep-direct.neon.tech/paddock"
    )

    # Attempting to enable dynamic browser in Settings still fails closed
    with pytest.raises(ValueError, match="BROWSER_DYNAMIC_ENABLED"):
        Settings(
            database_url="postgresql+asyncpg://u:p@127.0.0.1:55432/paddock_test",
            browser_dynamic_enabled=True,
        )


def test_vercel_app_liveness_bypasses_auto_migrate_and_exposes_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    async def _fake_migrate(**_kwargs: Any) -> bool:
        nonlocal called
        called = True
        return True

    monkeypatch.setattr(vercel_entry, "_MIGRATION_DONE", False)
    monkeypatch.setattr(vercel_entry, "ensure_database_migrated", _fake_migrate)

    test_app = vercel_entry.create_vercel_app(
        Settings(
            database_url="postgresql+asyncpg://u:p@127.0.0.1:55432/paddock_test",
            environment="production",
            log_level="WARNING",
        )
    )
    route_paths = set(test_app.openapi()["paths"].keys())
    assert "/health/live" in route_paths
    assert "/health/ready" in route_paths
    assert "/v1/observations" in route_paths
    assert "/v1/events" in route_paths
    assert "/v1/ios/drop-events" in route_paths

    with TestClient(test_app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200
        assert live.json()["status"] == "ok"
        assert called is False
