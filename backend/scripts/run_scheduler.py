"""CLI & autonomous continuous loop entrypoint for WP-1 Paddock Scheduler (v2 live-wired).

Wires `DefaultHttpSourceHandler` with:
  1. SSRF-safe `resolve_source_target_url()` (checkpoint -> verified source catalog -> allowed_hosts)
  2. Live `parse_live_http_response()` (RSS/Atom/iCal/HTML JSON-LD via WebEventParser
     + 2-stage NonRacePrecisionFilter) so `run_scheduler.py --once` actually parses and
     ingests genuine non-race F1 events instead of failing with `parser_not_configured`.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import signal
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import structlog  # noqa: E402

from acquirers.discovery.growth_engine import (  # noqa: E402
    SourcePolicyError,
    validate_ssrf_url,
)
from acquirers.discovery.non_race_filter import NonRacePrecisionFilter  # noqa: E402
from acquirers.multimodal.web_event_parser import WebEventParser  # noqa: E402
from paddock_service.config import Settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.intelligence import (  # noqa: E402
    ActivityCategory,
    EventKind,
    EventLifecycle,
)
from paddock_service.logging_config import configure_logging  # noqa: E402
from paddock_service.models import SourceModel, SourceScheduleStateModel  # noqa: E402
from paddock_service.scheduler import (  # noqa: E402
    ContinuousScheduler,
    DefaultHttpSourceHandler,
)
from paddock_service.schemas import BookingStatus, FactsIn, ObservationIn  # noqa: E402

logger = structlog.get_logger("paddock_service.scheduler_cli")

LIVE_EXTRACTOR_VERSION = "live-web-v2"
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_VERIFIED_SOURCES_PATH = REPO_ROOT / "docs" / "backend" / "sources" / "verified-active-sources.json"


def _load_seed_urls_by_source_id(
    verified_path: Path = _VERIFIED_SOURCES_PATH,
) -> dict[str, str]:
    """Load verified seed/final URLs keyed by source_id when the artifact exists."""
    if not verified_path.is_file():
        return {}
    try:
        data = json.loads(verified_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    mapping: dict[str, str] = {}
    for entry in data.get("sources") or ():
        if not isinstance(entry, dict):
            continue
        sid = str(entry.get("source_id") or "").strip()
        url = str(entry.get("final_url") or entry.get("seed_url") or "").strip()
        if sid and url.startswith("https://"):
            mapping[sid] = url
    return mapping


def _slugify(value: str, *, max_len: int = 48) -> str:
    slug = _SLUG_RE.sub("-", value.lower()).strip("-")
    return slug[:max_len] or "event"


def _build_live_external_key(source_id: str, title: str, item_url: str, start_year: int | None) -> str:
    yr = str(start_year) if start_year is not None else "undated"
    slug = _slugify(title, max_len=48)
    digest = hashlib.sha256(f"{source_id}:{item_url}:{title.lower()}".encode()).hexdigest()[:10]
    return f"{source_id[:24]}-{yr}-{slug}-{digest}"[:256]


def build_ssrf_url_resolver(
    seed_urls: dict[str, str] | None = None,
):
    """Build a fail-closed HTTPS/SSRF-validated URL resolver for DefaultHttpSourceHandler."""
    catalog = seed_urls if seed_urls is not None else _load_seed_urls_by_source_id()

    def _resolve(source: SourceModel, schedule_state: SourceScheduleStateModel) -> str | None:
        cp = dict(schedule_state.checkpoint or {})
        candidates: list[str] = []
        for key in ("target_url", "seed_url"):
            val = cp.get(key)
            if isinstance(val, str) and val.strip():
                candidates.append(val.strip())
        if source.id in catalog:
            candidates.append(catalog[source.id])
        allowed = {h.lower() for h in (source.allowed_hosts or ())}
        for raw in candidates:
            try:
                norm = validate_ssrf_url(raw, require_https=True)
            except SourcePolicyError:
                continue
            host = (urlsplit(norm).hostname or "").lower()
            if not allowed or host in allowed:
                return norm
        if source.allowed_hosts:
            fallback = f"https://{source.allowed_hosts[0]}/"
            try:
                return validate_ssrf_url(fallback, require_https=True)
            except SourcePolicyError:
                return None
        return None

    return _resolve


def build_live_response_parser(
    *,
    web_parser: WebEventParser | None = None,
    precision_filter: NonRacePrecisionFilter | None = None,
    enable_llm: bool = False,
    max_observations_per_response: int = 15,
):
    """Build an async parser turning live RSS/iCal/HTML responses into ObservationIn items."""
    parser = web_parser or WebEventParser()
    flt = precision_filter or NonRacePrecisionFilter()

    async def _parse(
        source: SourceModel,
        _schedule_state: SourceScheduleStateModel,
        resp: httpx.Response,
    ) -> Sequence[ObservationIn]:
        resp_url = str(resp.url)
        ctype = resp.headers.get("content-type", "")
        try:
            parsed_items = parser.parse(resp.text, resp_url, content_type=ctype)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "live_parser_parse_error",
                source_id=source.id,
                url=resp_url,
                error=type(exc).__name__,
            )
            return ()

        now_utc = datetime.now(UTC)
        allowed_hosts = {h.lower() for h in (source.allowed_hosts or ())}
        body_sha = hashlib.sha256(resp.content).hexdigest()
        observations: list[ObservationIn] = []
        seen_keys: set[str] = set()

        for item in parsed_items:
            if len(observations) >= max_observations_per_response:
                break
            title = (item.title or "").strip()
            if not title:
                continue

            item_url = item.official_announcement_url or item.source_url or resp_url
            res = await flt.evaluate(
                title,
                item.summary or "",
                url=item_url,
                organizer=item.organizer or source.publisher,
                enable_llm=enable_llm,
            )
            if not res.accepted:
                continue

            start_d = item.start_date or res.start_date
            end_d = item.end_date or res.end_date
            if end_d is not None and start_d is not None and end_d < start_d:
                end_d = start_d

            ext_key = _build_live_external_key(
                source.id,
                title,
                item_url,
                start_d.year if start_d else None,
            )
            if ext_key in seen_keys:
                continue
            seen_keys.add(ext_key)

            # Ensure source_url stays within source.allowed_hosts for PaddockService policy
            item_host = (urlsplit(item_url).hostname or "").lower()
            obs_source_url = (
                item_url
                if item_url.startswith("https://") and (not allowed_hosts or item_host in allowed_hosts)
                else resp_url
            )
            ann_url = item_url if item_url.startswith("https://") else obs_source_url
            booking_url = item.booking_url or res.booking_url
            if booking_url and not booking_url.startswith("https://"):
                booking_url = None

            try:
                ev_kind = EventKind(res.event_kind)
            except ValueError:
                ev_kind = item.kind if item.kind is not EventKind.RACE_WEEKEND else EventKind.POPUP
            try:
                act_cat = ActivityCategory(res.activity_category)
            except ValueError:
                act_cat = (
                    item.activity_category
                    if item.activity_category is not ActivityCategory.RACE_WEEKEND
                    else ActivityCategory.OTHER
                )
            try:
                b_status = BookingStatus(item.booking_status.value)
            except ValueError:
                b_status = BookingStatus.UNKNOWN

            location_val = item.location or (
                f"{item.venue}, {res.city}"
                if item.venue and res.city and res.city.lower() not in item.venue.lower()
                else (item.venue or res.city or item.region)
            )
            item_sha = hashlib.sha256(
                f"{body_sha}:{ext_key}:{title}:{start_d}:{location_val}:{booking_url}".encode()
            ).hexdigest()

            facts = FactsIn(
                kind=ev_kind,
                activity_category=act_cat,
                title=title[:300],
                organizer=(item.organizer or source.publisher or "")[:300] or None,
                location=location_val[:400] if location_val else None,
                region=(res.city or item.region or "")[:200] or None,
                venue=item.venue[:300] if item.venue else None,
                start_date=start_d,
                end_date=end_d if start_d is not None else None,
                starts_at=item.starts_at,
                ends_at=item.ends_at if item.starts_at is not None else None,
                time_zone=item.time_zone,
                booking_channel=item.booking_channel[:200] if item.booking_channel else None,
                booking_url=booking_url,
                booking_status=b_status,
                drivers=list(item.drivers),
                official_announcement_url=ann_url,
                announced_at=item.announced_at,
                poster_url=item.poster_url if item.poster_url and item.poster_url.startswith("https://") else None,
                summary=item.summary[:1000] if item.summary else None,
                lifecycle=item.lifecycle or EventLifecycle.SCHEDULED,
            )
            observations.append(
                ObservationIn(
                    source_id=source.id,
                    external_key=ext_key,
                    source_url=obs_source_url,
                    observed_at=now_utc,
                    body_sha256=item_sha,
                    extractor_version=LIVE_EXTRACTOR_VERSION,
                    quality_score=Decimal(str(round(res.confidence, 4))),
                    facts=facts,
                )
            )

        return observations

    return _parse


def build_default_live_handler(*, enable_llm: bool = False) -> DefaultHttpSourceHandler:
    """Create a live DefaultHttpSourceHandler wired with URL resolver + precision parser."""
    return DefaultHttpSourceHandler(
        url_resolver=build_ssrf_url_resolver(),
        parser=build_live_response_parser(enable_llm=enable_llm),
    )


async def run_scheduler_loop(
    *,
    settings: Settings,
    once: bool = False,
    tick_seconds: int = 30,
    batch_size: int = 32,
    enable_llm: bool = False,
) -> int:
    """Execute one or continuous autonomous scheduler ticks until shutdown."""
    db_manager = DatabaseManager.from_settings(settings)
    handler = build_default_live_handler(enable_llm=enable_llm)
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
    parser = argparse.ArgumentParser(description="Run Paddock WP-1 Continuous Scheduler (live-wired).")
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
    parser.add_argument(
        "--enable-llm",
        action="store_true",
        default=os.environ.get("PADDOCK_ENABLE_LLM_FILTER", "").strip().lower() in {"1", "true"},
        help="Enable optional Stage 2 LLM filter when OPENAI_COMPAT_API_KEY or GEMINI_API_KEY is set.",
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
            enable_llm=args.enable_llm,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
