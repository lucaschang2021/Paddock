"""CLI & autonomous continuous loop entrypoint for WP-1 Paddock Scheduler."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import structlog  # noqa: E402

from paddock_service.config import Settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.logging_config import configure_logging  # noqa: E402
from paddock_service.scheduler import ContinuousScheduler, DefaultHttpSourceHandler  # noqa: E402

logger = structlog.get_logger("paddock_service.scheduler_cli")


async def run_scheduler_loop(
    *,
    settings: Settings,
    once: bool = False,
    tick_seconds: int = 30,
    batch_size: int = 32,
) -> int:
    """Execute one or continuous autonomous scheduler ticks until shutdown."""
    db_manager = DatabaseManager.from_settings(settings)
    handler = DefaultHttpSourceHandler()
    scheduler = ContinuousScheduler(
        db_manager=db_manager,
        settings=settings,
        handler=handler,
    )
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                pass

    try:
        while not stop_event.is_set():
            summary = await scheduler.run_once(batch_size=batch_size)
            logger.info(
                "scheduler_cycle_complete",
                worker_id=summary.worker_id,
                leased=summary.leased_count,
                completed=summary.completed_count,
                success=summary.success_count,
                not_modified=summary.not_modified_count,
                failed=summary.failed_count,
                budget_exhausted=summary.budget_exhausted_count,
                stale_recovered=summary.stale_leases_recovered,
            )
            if once:
                print(
                    json.dumps(
                        {
                            "worker_id": summary.worker_id,
                            "leased_count": summary.leased_count,
                            "completed_count": summary.completed_count,
                            "success_count": summary.success_count,
                            "not_modified_count": summary.not_modified_count,
                            "failed_count": summary.failed_count,
                            "budget_exhausted_count": summary.budget_exhausted_count,
                            "stale_leases_recovered": summary.stale_leases_recovered,
                        },
                        indent=2,
                    )
                )
                return 0
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=float(tick_seconds))
            except TimeoutError:
                continue
    finally:
        await db_manager.dispose()
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Paddock WP-1 Continuous Scheduler.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single scheduler cycle and exit.",
    )
    parser.add_argument(
        "--tick-seconds",
        type=int,
        default=int(os.environ.get("PADDOCK_SCHEDULER_TICK_SECONDS", "30")),
        help="Sleep seconds between due-source polling sweeps (default: 30).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=int(os.environ.get("PADDOCK_SCHEDULER_BATCH_SIZE", "32")),
        help="Max sources leased per cycle (default: 32).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = Settings()
    settings.require_database_url()
    configure_logging(settings.log_level)
    return asyncio.run(
        run_scheduler_loop(
            settings=settings,
            once=args.once,
            tick_seconds=args.tick_seconds,
            batch_size=args.batch_size,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
