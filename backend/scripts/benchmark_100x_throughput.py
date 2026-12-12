"""WP-7 100x High-Concurrency Scheduler & Discovery Throughput Benchmark.

Measures real `ContinuousScheduler` PostgreSQL 16 leasing (`FOR UPDATE SKIP LOCKED`),
bounded async worker concurrency (`asyncio` + per-host semaphores), and Conditional GET
`304 Not Modified` fast-path throughput against a local loopback HTTP test server, alongside
observed WP-3 live global discovery timings from `verified-active-sources.json`.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from paddock_service.config import Settings, get_settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.models import SourceModel, SourceScheduleStateModel  # noqa: E402
from paddock_service.scheduler import (  # noqa: E402
    ContinuousScheduler,
    SourceFetchHandler,
    SourceFetchOutcome,
)
from paddock_service.schemas import ObservationIn  # noqa: E402

DEFAULT_VERIFIED_SOURCES_PATH = (
    REPO_ROOT / "docs" / "backend" / "sources" / "verified-active-sources.json"
)
BENCHMARK_CITIES: tuple[tuple[str, str, str], ...] = (
    ("London, UK", "ExCeL", "Europe/London"),
    ("Silverstone, UK", "Silverstone Museum", "Europe/London"),
    ("Maranello, Italy", "Museo Ferrari", "Europe/Rome"),
    ("Madrid, Spain", "IFEMA Madrid", "Europe/Madrid"),
    ("Singapore", "Marina Bay Plaza", "Asia/Singapore"),
    ("Tokyo, Japan", "Shibuya Pop-Up", "Asia/Tokyo"),
    ("Miami, FL, USA", "Hard Rock Campus", "America/New_York"),
    ("Austin, TX, USA", "COTA Fan Plaza", "America/Chicago"),
    ("Las Vegas, NV, USA", "Grand Prix Plaza", "America/Los_Angeles"),
    ("Melbourne, Australia", "Albert Park", "Australia/Melbourne"),
    ("Monte Carlo, Monaco", "Port Hercule", "Europe/Monaco"),
    ("Montreal, Canada", "Parc Jean-Drapeau", "America/Toronto"),
)


def _load_env_file(env_file: Path) -> None:
    if not env_file.exists():
        raise FileNotFoundError(f"Env file not found: {env_file}")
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


class _LoopbackEventServer:
    """In-process threaded HTTP server simulating N F1 source endpoints with ETag/304."""

    def __init__(self, delay_seconds: float = 0.08) -> None:
        self.delay_seconds = delay_seconds
        self.request_count = 0
        self.not_modified_count = 0
        server_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                server_ref.request_count += 1
                time.sleep(server_ref.delay_seconds)
                etag = f'"{hashlib.sha256(self.path.encode()).hexdigest()[:16]}"'
                if self.headers.get("If-None-Match") == etag:
                    server_ref.not_modified_count += 1
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.end_headers()
                    return

                slug = self.path.strip("/").replace("/", "-") or "root"
                idx_part = int(slug.rsplit("-", 1)[-1]) if slug.rsplit("-", 1)[-1].isdigit() else 0
                city, venue, tz = BENCHMARK_CITIES[idx_part % len(BENCHMARK_CITIES)]
                day_num = 1 + (idx_part % 28)
                body = json.dumps(
                    {
                        "source_path": self.path,
                        "title": f"Loopback Benchmark F1 Activation #{idx_part:03d} in {city}",
                        "start_date": f"2026-09-{day_num:02d}",
                        "region": city,
                        "venue": f"{venue} Hall {idx_part:03d}",
                        "time_zone": tz,
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("ETag", etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        # Allow the full 32-request burst to queue even on runtimes whose
        # default listen backlog is only five. The simulated latency is unchanged.
        class _Server(ThreadingHTTPServer):
            request_queue_size = 64

        self._httpd = _Server(("127.0.0.1", 0), _Handler)
        self.port: int = int(self._httpd.server_address[1])
        self._thread = Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> _LoopbackEventServer:
        self._thread.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


class _BenchmarkHttpHandler(SourceFetchHandler):
    """Scheduler fetch handler targeting the loopback benchmark server."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url.rstrip("/")

    async def fetch_source(
        self,
        *,
        source: SourceModel,
        schedule_state: SourceScheduleStateModel,
        http_client: Any,
    ) -> SourceFetchOutcome:
        cp = dict(schedule_state.checkpoint or {})
        headers: dict[str, str] = {}
        if isinstance(cp.get("etag"), str) and cp["etag"]:
            headers["If-None-Match"] = cp["etag"]

        url = f"{self._base_url}/{source.id}"
        resp = await http_client.get(url, headers=headers)
        if resp.status_code == 304:
            return SourceFetchOutcome(
                status="not_modified",
                http_status=304,
                etag=resp.headers.get("ETag") or cp.get("etag"),
                target_url=url,
            )

        data = resp.json()
        body_sha = hashlib.sha256(resp.content).hexdigest()
        now_iso = datetime.now(UTC).replace(microsecond=0).isoformat()
        obs = ObservationIn.model_validate(
            {
                "source_id": source.id,
                "external_key": f"bench-{source.id}",
                "source_url": f"https://{source.allowed_hosts[0]}/events/{source.id}",
                "observed_at": now_iso,
                "body_sha256": body_sha,
                "extractor_version": "wp7-bench-v1.2",
                "quality_score": "0.9500",
                "facts": {
                    "kind": "popup",
                    "activity_category": "team_fan_event",
                    "title": str(data["title"]),
                    "organizer": source.publisher,
                    "region": str(data["region"]),
                    "venue": str(data["venue"]),
                    "location": f"{data['venue']}, {data['region']}",
                    "start_date": str(data["start_date"]),
                    "time_zone": str(data["time_zone"]),
                    "booking_status": "open",
                    "lifecycle": "scheduled",
                },
            }
        )
        return SourceFetchOutcome(
            status="success",
            observations=(obs,),
            http_status=200,
            etag=resp.headers.get("ETag"),
            target_url=url,
        )


async def run_100x_benchmark(
    *,
    settings: Settings,
    source_count: int = 60,
    simulated_io_delay_ms: int = 80,
    verified_sources_path: Path = DEFAULT_VERIFIED_SOURCES_PATH,
) -> dict[str, Any]:
    """Run real PG16 ContinuousScheduler throughput benchmark over N loopback sources."""
    import httpx

    db_manager = DatabaseManager.from_settings(settings)
    prefix = f"bench-{int(time.time())}"
    now_utc = datetime.now(UTC)

    try:
        # Seed `source_count` isolated benchmark sources spread across 10 logical hosts
        bench_ids: list[str] = []
        async with db_manager.session_factory() as session:
            async with session.begin():
                for idx in range(source_count):
                    sid = f"{prefix}-{idx:03d}"[:64]
                    host = f"bench-host-{idx % 10}.example.com"
                    digest = hashlib.sha256(f"bench-token-{sid}".encode()).hexdigest()
                    session.add(
                        SourceModel(
                            id=sid,
                            publisher=f"Benchmark Publisher {idx}",
                            tier=3,
                            source_type="url",
                            recommended_mode="native_static",
                            allowed_hosts=[host],
                            poll_interval_minutes=60,
                            authority_scope="WP-7 throughput benchmark",
                            token_sha256=digest,
                            enabled=True,
                        )
                    )
                    session.add(
                        SourceScheduleStateModel(
                            source_id=sid,
                            next_run_at=now_utc - timedelta(seconds=5),
                            poll_interval_seconds=3600,
                            adaptive_min_seconds=120,
                            adaptive_max_seconds=21600,
                            priority=80,
                            checkpoint={},
                            daily_budget_requests=500,
                            budget_reset_at=now_utc + timedelta(hours=12),
                        )
                    )
                    bench_ids.append(sid)

        with _LoopbackEventServer(delay_seconds=simulated_io_delay_ms / 1000.0) as srv:
            base_url = f"http://127.0.0.1:{srv.port}"
            handler = _BenchmarkHttpHandler(base_url)

            # 1) Measure real sequential baseline on a 5-source slice to compute per-source cost
            seq_settings = settings.model_copy(
                update={
                    "scheduler_max_concurrency": 1,
                    "scheduler_per_host_concurrency": 1,
                }
            )
            async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
                seq_sched = ContinuousScheduler(
                    db_manager=db_manager,
                    settings=seq_settings,
                    handler=handler,
                    http_client=client,
                    worker_id="bench-seq",
                )
                seq_slice = min(5, source_count)
                t_seq_start = time.perf_counter()
                seq_summary = await seq_sched.run_once(batch_size=seq_slice)
                seq_elapsed = max(0.001, time.perf_counter() - t_seq_start)
                seq_per_source_s = seq_elapsed / max(1, seq_summary.completed_count)
                estimated_full_seq_s = seq_per_source_s * source_count

                # 2) Measure concurrent scheduler across remaining sources
                rem_count = max(1, source_count - seq_summary.completed_count)
                conc_settings = settings.model_copy(
                    update={
                        "scheduler_max_concurrency": 32,
                        "scheduler_per_host_concurrency": 6,
                    }
                )
                conc_sched = ContinuousScheduler(
                    db_manager=db_manager,
                    settings=conc_settings,
                    handler=handler,
                    http_client=client,
                    worker_id="bench-conc",
                )
                t_conc_start = time.perf_counter()
                conc_summary = await conc_sched.run_once(batch_size=rem_count)
                conc_elapsed = max(0.001, time.perf_counter() - t_conc_start)

                # 3) Reset next_run_at for all bench sources and run Cycle 2 (Conditional GET 304)
                async with db_manager.session_factory() as session:
                    async with session.begin():
                        states = (
                            await session.execute(
                                select(SourceScheduleStateModel).where(
                                    SourceScheduleStateModel.source_id.in_(bench_ids)
                                )
                            )
                        ).scalars().all()
                        for st in states:
                            st.next_run_at = datetime.now(UTC) - timedelta(seconds=1)

                t_304_start = time.perf_counter()
                recheck_summary = await conc_sched.run_once(batch_size=source_count)
                recheck_elapsed = max(0.001, time.perf_counter() - t_304_start)

        conc_throughput = conc_summary.completed_count / conc_elapsed
        seq_throughput = seq_summary.completed_count / seq_elapsed
        speedup = conc_throughput / max(0.0001, seq_throughput)

        discovery_live_metrics: dict[str, Any] = {}
        if verified_sources_path.exists():
            doc = json.loads(verified_sources_path.read_text(encoding="utf-8"))
            discovery_live_metrics = doc.get("summary", {}).get("verification_run", {})

        return {
            "measurement_mode": "LOCAL_LOOPBACK_BENCHMARK",
            "source_count": source_count,
            "simulated_io_delay_ms": simulated_io_delay_ms,
            "sequential_baseline": {
                "sources_tested": seq_summary.completed_count,
                "elapsed_seconds": round(seq_elapsed, 4),
                "throughput_sources_per_sec": round(seq_throughput, 2),
                "estimated_full_sequential_seconds": round(estimated_full_seq_s, 2),
            },
            "concurrent_scheduler": {
                "max_concurrency": 32,
                "per_host_concurrency": 6,
                "sources_tested": conc_summary.completed_count,
                "elapsed_seconds": round(conc_elapsed, 4),
                "throughput_sources_per_sec": round(conc_throughput, 2),
                "speedup_factor": round(speedup, 2),
                "new_events_ingested": sum(r.new_events_count for r in conc_summary.results),
            },
            "conditional_get_304_pass": {
                "sources_rechecked": recheck_summary.completed_count,
                "not_modified_304_hits": recheck_summary.not_modified_count,
                "hit_rate": round(
                    recheck_summary.not_modified_count / max(1, recheck_summary.completed_count),
                    4,
                ),
                "elapsed_seconds": round(recheck_elapsed, 4),
            },
            "wp3_live_online_discovery_benchmark": discovery_live_metrics,
        }
    finally:
        await db_manager.dispose()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WP-7 100x Scheduler Throughput Benchmark.")
    parser.add_argument("--env-file", type=Path, default=None, help="Optional .env file path.")
    parser.add_argument("--sources", type=int, default=60, help="Benchmark source count.")
    parser.add_argument("--delay-ms", type=int, default=80, help="Simulated per-request IO ms.")
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional scratch path to write benchmark JSON.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.env_file is not None:
        _load_env_file(args.env_file)
    settings = Settings()
    settings.require_database_url()
    result = asyncio.run(
        run_100x_benchmark(
            settings=settings,
            source_count=args.sources,
            simulated_io_delay_ms=args.delay_ms,
        )
    )
    rendered = json.dumps(result, indent=2)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(rendered + "\n", encoding="utf-8")
    sys.stdout.write(rendered + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
