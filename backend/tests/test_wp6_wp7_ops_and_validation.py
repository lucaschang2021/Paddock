"""WP-6 & WP-7 Ops Infrastructure, Continuous Validation KPI & 100x Benchmark Tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from scripts.benchmark_100x_throughput import run_100x_benchmark
from scripts.continuous_validator import (
    KPIThresholds,
    build_kpi_scorecard,
    evaluate_offline_replay_kpis,
)
from scripts.run_staging import validate_staging_secrets

WORKTREE_ROOT = Path(__file__).resolve().parents[2]
INFRA_DIR = WORKTREE_ROOT / "infra"


def test_vps_https_infra_configs_and_zero_secrets() -> None:
    """Verify Caddyfile, Compose VPS HTTPS stack, systemd unit, and backup/restore scripts."""
    caddyfile = (INFRA_DIR / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy paddock-api:8010" in caddyfile
    assert "health_uri /health/ready" in caddyfile
    assert "Strict-Transport-Security" in caddyfile

    compose_doc: dict[str, Any] = yaml.safe_load(
        (INFRA_DIR / "compose.vps-https.yaml").read_text(encoding="utf-8")
    )
    services = compose_doc["services"]
    assert set(services.keys()) == {"postgres", "paddock-api", "paddock-scheduler", "caddy"}

    # PostgreSQL MUST have ZERO public port bindings
    assert "ports" not in services["postgres"]
    assert "ports" not in services["paddock-api"]
    assert "ports" not in services["paddock-scheduler"]
    assert services["caddy"]["ports"] == ["80:80", "443:443", "443:443/udp"]

    assert services["paddock-api"]["environment"]["PADDOCK_BROWSER_DYNAMIC_ENABLED"] == "false"
    assert (
        services["paddock-scheduler"]["environment"]["PADDOCK_BROWSER_DYNAMIC_ENABLED"] == "false"
    )
    assert services["paddock-scheduler"]["entrypoint"] == ["python", "scripts/run_scheduler.py"]

    env_example = (INFRA_DIR / ".env.vps.example").read_text(encoding="utf-8")
    assert "REPLACE_WITH_CSPRNG_HEX_SECRET_MIN_32_CHARS" in env_example
    assert "PADDOCK_BROWSER_DYNAMIC_ENABLED=false" in env_example
    assert "0002_sprint003_continuous_intel" in env_example

    systemd_unit = (INFRA_DIR / "systemd" / "paddock-stack.service").read_text(encoding="utf-8")
    assert "compose.vps-https.yaml" in systemd_unit
    assert "Restart=on-failure" in systemd_unit

    for script_name in ("backup_postgres.sh", "restore_postgres.sh", "deploy_vps.sh"):
        script_path = INFRA_DIR / "scripts" / script_name
        assert script_path.exists(), f"Missing {script_path}"
        content = script_path.read_text(encoding="utf-8")
        assert "set -euo pipefail" in content

    # Secret validator rejects placeholder/weak DB passwords
    with pytest.raises(RuntimeError, match="placeholder"):
        validate_staging_secrets(
            Settings(
                database_url=(
                    "postgresql+asyncpg://paddock:REPLACE_WITH_CSPRNG_HEX_SECRET@127.0.0.1:5432/db"
                )
            )
        )


@pytest.mark.asyncio
async def test_wp7_offline_replay_kpis_meet_thresholds() -> None:
    """Verify WP-7 multimodal ground-truth replay achieves >=90% recall, >=95% precision."""
    report = await evaluate_offline_replay_kpis()
    assert report.measurement_mode == "OFFLINE_REPLAY"
    assert report.total_cases == 10
    assert report.recall >= 0.90
    assert report.precision >= 0.95
    assert report.conflict_preservation_ok is True
    assert report.unknown_preservation_ok is True

    scorecard = build_kpi_scorecard(
        p95_discovery_latency_ms=1500,
        p95_latency_mode="LIVE_ONLINE",
        recall=report.recall,
        recall_mode=report.measurement_mode,
        precision=report.precision,
        precision_mode=report.measurement_mode,
        duplicate_rate=0.0,
        duplicate_mode="LIVE_ONLINE",
        uptime_rate=1.0,
        uptime_mode="LIVE_ONLINE",
        thresholds=KPIThresholds(),
    )
    assert scorecard.all_passed is True
    assert all(scorecard.thresholds_passed.values())


@pytest.mark.asyncio
async def test_wp7_100x_loopback_scheduler_benchmark_on_real_pg16(
    migrated_database_url: str,
    db_manager: DatabaseManager,
) -> None:
    """Execute real PG16 100x scheduler concurrency + Conditional GET 304 benchmark."""
    _ = db_manager  # ensures clean migrated PG16 DB
    settings = Settings(
        database_url=migrated_database_url,
        environment="test",
        log_level="WARNING",
        db_pool_size=20,
        db_max_overflow=20,
    )
    bench = await run_100x_benchmark(
        settings=settings,
        source_count=30,
        simulated_io_delay_ms=250,
    )
    assert bench["measurement_mode"] == "LOCAL_LOOPBACK_BENCHMARK"
    assert bench["concurrent_scheduler"]["speedup_factor"] >= 3.0
    assert bench["concurrent_scheduler"]["new_events_ingested"] >= 20
    assert bench["conditional_get_304_pass"]["hit_rate"] == 1.0
    assert bench["conditional_get_304_pass"]["not_modified_304_hits"] == 30
