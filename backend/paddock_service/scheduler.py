"""WP-1 100x High-Concurrency Continuous Scheduler Engine.

Features:
- PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` due-source leasing + stale-lease recovery.
- `asyncio` bounded worker pool + per-host politeness semaphores + `httpx.AsyncClient` pooling.
- HTTP Conditional GET (`If-None-Match` / `If-Modified-Since` -> `304 Not Modified` fast-path).
- Adaptive polling cadence, priority ordering (`priority DESC, next_run_at ASC`).
- Per-source daily request budgets with UTC midnight resets.
- Jittered exponential backoff, circuit breaker, and SSRF-guarded failure webhook hook.
- Idempotent run ledger (`paddock.scheduler_run_log`) and upstream failure isolation.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import random
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
import structlog
from sqlalchemy import and_, or_, select, update

from paddock_service.auth import AuthenticatedProducer
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import (
    REVIEWED_FEEDS,
    PaddockDomainError,
    compute_request_sha256,
    format_rfc3339,
)
from paddock_service.models import (
    EventRevisionModel,
    ObservationModel,
    SchedulerRunLogModel,
    SourceModel,
    SourceScheduleStateModel,
)
from paddock_service.schemas import ObservationIn
from paddock_service.service import PaddockService, ServiceError

logger = structlog.get_logger(__name__)

DEFAULT_USER_AGENT = "PaddockEventRadar/1.2 (+https://paddock.example/bot; polite-scheduler)"
CIRCUIT_OPEN_THRESHOLD = 5
CIRCUIT_OPEN_DURATION = timedelta(minutes=30)


def next_utc_midnight(now: datetime) -> datetime:
    """Return the next UTC midnight instant strictly after `now`."""
    utc_now = now.astimezone(UTC)
    return datetime(utc_now.year, utc_now.month, utc_now.day, tzinfo=UTC) + timedelta(days=1)


def is_safe_public_https_url(url: str) -> bool:
    """Verify URL uses https:// and does not point to private/loopback/link-local hosts."""
    if not url or len(url) > 2048 or any(ord(ch) <= 32 for ch in url):
        return False
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False
    except ValueError:
        pass
    return True


def compute_backoff_seconds(
    consecutive_failures: int,
    *,
    base_seconds: int = 30,
    max_seconds: int = 3600,
    jitter_ratio: float = 0.15,
    rng: random.Random | None = None,
) -> int:
    """Compute jittered exponential backoff duration in seconds."""
    exponent = max(0, min(consecutive_failures - 1, 10))
    raw = min(max_seconds, base_seconds * (2**exponent))
    generator = rng or random.Random()
    jitter = generator.uniform(-jitter_ratio, jitter_ratio) * raw
    return max(10, int(round(raw + jitter)))


def adapt_poll_interval(
    *,
    current_interval: int,
    min_interval: int,
    max_interval: int,
    discovered_changes: int,
    consecutive_unchanged: int,
    imminent_booking: bool = False,
) -> int:
    """Adjust polling interval toward min on activity/imminence, or max on repeated unchanged."""
    if discovered_changes > 0 or imminent_booking:
        return max(min_interval, min(max_interval, current_interval // 2))
    if consecutive_unchanged >= 2:
        grown = int(round(current_interval * 1.5))
        return max(min_interval, min(max_interval, max(current_interval + 1, grown)))
    return max(min_interval, min(max_interval, current_interval))


@dataclass(frozen=True, slots=True)
class SourceFetchOutcome:
    """Result returned by a source fetch handler for one scheduled cycle."""

    status: str  # "success" | "not_modified" | "failed"
    observations: tuple[ObservationIn, ...] = ()
    raw_observations: tuple[dict[str, Any], ...] = ()
    http_status: int | None = None
    etag: str | None = None
    last_modified: str | None = None
    checkpoint_updates: dict[str, Any] = field(default_factory=dict)
    imminent_booking: bool = False
    error_code: str | None = None
    error_detail: str | None = None
    target_url: str | None = None
    retry_after: int = 0


def retry_after_seconds(value: str) -> int:
    if not value:
        return 0
    try:
        seconds = (
            int(value)
            if value.isdigit()
            else int(parsedate_to_datetime(value).timestamp() - time.time()) + 1
        )
    except (ValueError, TypeError, OverflowError):
        return 0
    return max(0, min(seconds, 30 * 86400))


class SourceFetchHandler(Protocol):
    """Protocol for fetching and extracting observations for one scheduled source."""

    async def fetch_source(
        self,
        *,
        source: SourceModel,
        schedule_state: SourceScheduleStateModel,
        http_client: httpx.AsyncClient,
    ) -> SourceFetchOutcome:
        """Fetch source content (respecting conditional GET) and return parsed observations."""
        ...


class DefaultHttpSourceHandler:
    """Conditional-GET HTTP fetcher invoking a user-supplied parser callback."""

    def __init__(
        self,
        *,
        url_resolver: Callable[[SourceModel, SourceScheduleStateModel], str | None] | None = None,
        parser: (
            Callable[
                [SourceModel, SourceScheduleStateModel, httpx.Response],
                Awaitable[Sequence[ObservationIn]],
            ]
            | None
        ) = None,
    ) -> None:
        self._url_resolver = url_resolver
        self._parser = parser

    async def fetch_source(
        self,
        *,
        source: SourceModel,
        schedule_state: SourceScheduleStateModel,
        http_client: httpx.AsyncClient,
    ) -> SourceFetchOutcome:
        checkpoint = dict(schedule_state.checkpoint or {})
        target_url = (
            self._url_resolver(source, schedule_state)
            if self._url_resolver is not None
            else checkpoint.get("target_url")
        )
        if not target_url:
            host = source.allowed_hosts[0] if source.allowed_hosts else ""
            if not host:
                return SourceFetchOutcome(
                    status="failed",
                    error_code="missing_target_url",
                    error_detail="Source has no target_url or allowed_hosts",
                )
            target_url = f"https://{host}/"

        # The worker reads only registered origins. Redirects need explicit review.
        try:
            target = httpx.URL(target_url)
            if (
                not is_safe_public_https_url(str(target))
                or target.port not in (None, 443)
                or target.host.lower() not in {h.lower() for h in source.allowed_hosts}
            ):
                raise ValueError
        except (httpx.InvalidURL, TypeError, ValueError):
            return SourceFetchOutcome(status="failed", error_code="unregistered_target")

        headers: dict[str, str] = {"User-Agent": DEFAULT_USER_AGENT}
        if isinstance(checkpoint.get("etag"), str) and checkpoint["etag"]:
            headers["If-None-Match"] = checkpoint["etag"]
        if isinstance(checkpoint.get("last_modified"), str) and checkpoint["last_modified"]:
            headers["If-Modified-Since"] = checkpoint["last_modified"]

        try:
            resp = await http_client.get(target, headers=headers, follow_redirects=False)
        except httpx.TimeoutException as exc:
            return SourceFetchOutcome(
                status="failed",
                error_code="timeout",
                error_detail=str(exc),
                target_url=target_url,
            )
        except httpx.HTTPError as exc:
            return SourceFetchOutcome(
                status="failed",
                error_code="tls_error",
                error_detail=str(exc),
                target_url=target_url,
            )

        if resp.status_code < 300 and self._parser is None:
            return SourceFetchOutcome(status="failed", error_code="parser_not_configured")
        if resp.status_code == 304:
            if self._parser is None or not (
                "If-None-Match" in headers or "If-Modified-Since" in headers
            ):
                return SourceFetchOutcome(status="failed", error_code="unverified_304")
            return SourceFetchOutcome(
                status="not_modified",
                http_status=304,
                etag=resp.headers.get("ETag") or checkpoint.get("etag"),
                last_modified=resp.headers.get("Last-Modified") or checkpoint.get("last_modified"),
                target_url=target_url,
            )

        if resp.status_code >= 300:
            code = (
                f"http_{resp.status_code}"
                if resp.status_code in (403, 404, 429)
                else ("http_5xx" if resp.status_code >= 500 else f"http_{resp.status_code}")
            )
            return SourceFetchOutcome(
                status="failed",
                http_status=resp.status_code,
                error_code=code,
                retry_after=retry_after_seconds(resp.headers.get("Retry-After", "")),
                error_detail=f"HTTP {resp.status_code} from {target_url}",
                target_url=target_url,
            )

        parsed_obs: tuple[ObservationIn, ...] = ()
        if self._parser is not None:
            parsed_obs = tuple(await self._parser(source, schedule_state, resp))

        body_sha = hashlib.sha256(resp.content).hexdigest()
        return SourceFetchOutcome(
            status="success",
            observations=parsed_obs,
            http_status=resp.status_code,
            etag=resp.headers.get("ETag"),
            last_modified=resp.headers.get("Last-Modified"),
            checkpoint_updates={"content_sha256": body_sha, "target_url": str(resp.url)},
            target_url=str(resp.url),
        )


@dataclass(frozen=True, slots=True)
class SourceCycleResult:
    source_id: str
    status: str
    http_304_hit: bool
    fetched_count: int
    new_events_count: int
    updated_events_count: int
    unchanged_count: int
    duration_ms: int
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class SchedulerCycleSummary:
    worker_id: str
    leased_count: int
    completed_count: int
    success_count: int
    not_modified_count: int
    failed_count: int
    budget_exhausted_count: int
    stale_leases_recovered: int
    results: tuple[SourceCycleResult, ...]


class HostPolitenessPool:
    """Coordinates global concurrency and per-host politeness semaphores."""

    def __init__(self, *, max_concurrency: int, per_host_concurrency: int) -> None:
        self._global_sem = asyncio.Semaphore(max_concurrency)
        self._per_host_concurrency = per_host_concurrency
        self._host_sems: dict[str, asyncio.Semaphore] = {}

    def semaphore_for_host(self, host: str) -> asyncio.Semaphore:
        key = host.strip().lower() or "_default"
        sem = self._host_sems.get(key)
        if sem is None:
            sem = asyncio.Semaphore(self._per_host_concurrency)
            self._host_sems[key] = sem
        return sem

    @property
    def global_semaphore(self) -> asyncio.Semaphore:
        return self._global_sem


class ContinuousScheduler:
    """Async multi-worker continuous intelligence scheduler backed by PostgreSQL 16."""

    def __init__(
        self,
        *,
        db_manager: DatabaseManager,
        settings: Settings,
        handler: SourceFetchHandler,
        http_client: httpx.AsyncClient | None = None,
        worker_id: str | None = None,
        alert_sender: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self.db_manager = db_manager
        self.settings = settings
        self.handler = handler
        self._external_http_client = http_client
        self.worker_id = worker_id or f"sched-{uuid.uuid4().hex[:10]}"
        self._alert_sender = alert_sender
        self.politeness = HostPolitenessPool(
            max_concurrency=settings.scheduler_max_concurrency,
            per_host_concurrency=settings.scheduler_per_host_concurrency,
        )

    async def ensure_schedule_states(self, now: datetime | None = None) -> int:
        """Ensure every enabled SourceModel has an initialized SourceScheduleStateModel row."""
        now_utc = (now or datetime.now(UTC)).astimezone(UTC)
        created = 0
        async with self.db_manager.session_factory() as session:
            sources = list(
                (await session.execute(select(SourceModel).where(SourceModel.enabled.is_(True))))
                .scalars()
                .all()
            )
            existing_ids = set(
                (await session.execute(select(SourceScheduleStateModel.source_id))).scalars().all()
            )
            for src in sources:
                if src.id in existing_ids:
                    continue
                base_interval = max(120, min(21600, (src.poll_interval_minutes or 60) * 60))
                priority = max(10, min(100, 100 - (src.tier - 1) * 15))
                session.add(
                    SourceScheduleStateModel(
                        source_id=src.id,
                        next_run_at=now_utc,
                        poll_interval_seconds=base_interval,
                        adaptive_min_seconds=120,
                        adaptive_max_seconds=21600,
                        priority=priority,
                        daily_budget_requests=self.settings.scheduler_default_daily_budget,
                        budget_reset_at=next_utc_midnight(now_utc),
                    )
                )
                created += 1
            if created:
                await session.commit()
        return created

    async def recover_stale_leases(self, now: datetime | None = None) -> int:
        """Release expired worker leases after crashes/restarts."""
        now_utc = (now or datetime.now(UTC)).astimezone(UTC)
        async with self.db_manager.session_factory() as session:
            res = await session.execute(
                update(SourceScheduleStateModel)
                .where(
                    and_(
                        SourceScheduleStateModel.lease_owner.is_not(None),
                        SourceScheduleStateModel.lease_expires_at.is_not(None),
                        SourceScheduleStateModel.lease_expires_at < now_utc,
                    )
                )
                .values(lease_owner=None, lease_expires_at=None, updated_at=now_utc)
                .returning(SourceScheduleStateModel.source_id)
            )
            recovered_ids = list(res.scalars().all())
            await session.commit()
            return len(recovered_ids)

    async def lease_due_sources(
        self,
        *,
        batch_size: int = 32,
        now: datetime | None = None,
    ) -> list[tuple[SourceModel, SourceScheduleStateModel]]:
        """Atomically lease due sources using PostgreSQL FOR UPDATE SKIP LOCKED."""
        now_utc = (now or datetime.now(UTC)).astimezone(UTC)
        lease_until = now_utc + timedelta(seconds=self.settings.scheduler_lease_seconds)

        async with self.db_manager.session_factory() as session:
            stmt = (
                select(SourceModel, SourceScheduleStateModel)
                .join(
                    SourceScheduleStateModel,
                    SourceScheduleStateModel.source_id == SourceModel.id,
                )
                .where(
                    and_(
                        SourceModel.enabled.is_(True),
                        SourceModel.id.not_in(REVIEWED_FEEDS),
                        SourceScheduleStateModel.health_status != "paused",
                        SourceScheduleStateModel.next_run_at <= now_utc,
                        or_(
                            SourceScheduleStateModel.lease_expires_at.is_(None),
                            SourceScheduleStateModel.lease_expires_at < now_utc,
                        ),
                        or_(
                            SourceScheduleStateModel.backoff_until.is_(None),
                            SourceScheduleStateModel.backoff_until <= now_utc,
                        ),
                        or_(
                            SourceScheduleStateModel.circuit_open_until.is_(None),
                            SourceScheduleStateModel.circuit_open_until <= now_utc,
                        ),
                    )
                )
                .order_by(
                    SourceScheduleStateModel.priority.desc(),
                    SourceScheduleStateModel.next_run_at.asc(),
                )
                .limit(batch_size)
                .with_for_update(of=SourceScheduleStateModel, skip_locked=True)
            )
            rows = list((await session.execute(stmt)).all())
            if not rows:
                return []

            leased: list[tuple[SourceModel, SourceScheduleStateModel]] = []
            for src, st in rows:
                if st.budget_reset_at <= now_utc:
                    st.requests_used_today = 0
                    st.budget_reset_at = next_utc_midnight(now_utc)
                st.lease_owner = f"{self.worker_id[:90]}:{uuid.uuid4().hex}"
                st.lease_expires_at = lease_until
                st.updated_at = now_utc
                leased.append((src, st))
            await session.commit()
            return leased

    async def run_once(
        self,
        *,
        batch_size: int = 32,
        now: datetime | None = None,
        cycle_id: str | None = None,
    ) -> SchedulerCycleSummary:
        """Recover stale leases, lease due sources, and execute them concurrently."""
        now_utc = (now or datetime.now(UTC)).astimezone(UTC)
        cycle_started = time.monotonic()
        await self.ensure_schedule_states(now=now_utc)
        recovered = await self.recover_stale_leases(now=now_utc)
        leased = await self.lease_due_sources(batch_size=batch_size, now=now_utc)
        if not leased:
            return SchedulerCycleSummary(
                worker_id=self.worker_id,
                leased_count=0,
                completed_count=0,
                success_count=0,
                not_modified_count=0,
                failed_count=0,
                budget_exhausted_count=0,
                stale_leases_recovered=recovered,
                results=(),
            )

        effective_cycle = cycle_id or uuid.uuid4().hex[:12]
        own_client = self._external_http_client is None
        client = self._external_http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=5.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=40),
        )
        try:
            tasks = [
                self._execute_leased_source(
                    source=src,
                    schedule_state=st,
                    http_client=client,
                    cycle_id=effective_cycle,
                    now_utc=now_utc,
                    cycle_started=cycle_started,
                )
                for src, st in leased
            ]
            results = tuple(await asyncio.gather(*tasks))
        finally:
            if own_client:
                await client.aclose()

        return SchedulerCycleSummary(
            worker_id=self.worker_id,
            leased_count=len(leased),
            completed_count=len(results),
            success_count=sum(1 for r in results if r.status == "success"),
            not_modified_count=sum(1 for r in results if r.status == "not_modified"),
            failed_count=sum(1 for r in results if r.status == "failed"),
            budget_exhausted_count=sum(1 for r in results if r.status == "budget_exhausted"),
            stale_leases_recovered=recovered,
            results=results,
        )

    async def _execute_leased_source(
        self,
        *,
        source: SourceModel,
        schedule_state: SourceScheduleStateModel,
        http_client: httpx.AsyncClient,
        cycle_id: str,
        now_utc: datetime,
        cycle_started: float,
    ) -> SourceCycleResult:
        idem_key = f"sched-{source.id}-{cycle_id}"[:128]
        primary_host = source.allowed_hosts[0] if source.allowed_hosts else source.id
        host_sem = self.politeness.semaphore_for_host(primary_host)

        async with self.politeness.global_semaphore, host_sem:
            started_mono = time.monotonic()
            # Check idempotency & daily request budget inside DB transaction
            async with self.db_manager.session_factory() as session:
                existing_run = (
                    await session.execute(
                        select(SchedulerRunLogModel).where(
                            and_(
                                SchedulerRunLogModel.source_id == source.id,
                                SchedulerRunLogModel.idempotency_key == idem_key,
                            )
                        )
                    )
                ).scalar_one_or_none()
                if existing_run is not None:
                    await session.execute(
                        update(SourceScheduleStateModel)
                        .where(
                            SourceScheduleStateModel.source_id == source.id,
                            SourceScheduleStateModel.lease_owner == schedule_state.lease_owner,
                        )
                        .values(lease_owner=None, lease_expires_at=None, updated_at=now_utc)
                    )
                    await session.commit()
                    return SourceCycleResult(
                        source_id=source.id,
                        status="skipped",
                        http_304_hit=existing_run.http_304_hits > 0,
                        fetched_count=existing_run.fetched_count,
                        new_events_count=existing_run.new_events_count,
                        updated_events_count=existing_run.updated_events_count,
                        unchanged_count=existing_run.unchanged_count,
                        duration_ms=existing_run.duration_ms,
                        error_code=existing_run.error_code,
                    )

                st = (
                    await session.execute(
                        select(SourceScheduleStateModel)
                        .where(SourceScheduleStateModel.source_id == source.id)
                        .with_for_update()
                    )
                ).scalar_one()
                elapsed = time.monotonic() - cycle_started
                if (
                    not st.lease_owner
                    or st.lease_owner != schedule_state.lease_owner
                    or st.lease_expires_at is None
                    or st.lease_expires_at <= now_utc + timedelta(seconds=elapsed)
                ):
                    return self._expired(source.id)
                if st.budget_reset_at <= now_utc:
                    st.requests_used_today = 0
                    st.budget_reset_at = next_utc_midnight(now_utc)

                if st.requests_used_today >= st.daily_budget_requests:
                    st.next_run_at = st.budget_reset_at
                    st.lease_owner = None
                    st.lease_expires_at = None
                    st.updated_at = now_utc
                    session.add(
                        SchedulerRunLogModel(
                            id=uuid.uuid4(),
                            source_id=source.id,
                            idempotency_key=idem_key,
                            status="budget_exhausted",
                            duration_ms=0,
                            error_code="daily_budget_exhausted",
                            started_at=now_utc,
                            finished_at=now_utc,
                        )
                    )
                    await session.commit()
                    return SourceCycleResult(
                        source_id=source.id,
                        status="budget_exhausted",
                        http_304_hit=False,
                        fetched_count=0,
                        new_events_count=0,
                        updated_events_count=0,
                        unchanged_count=0,
                        duration_ms=0,
                        error_code="daily_budget_exhausted",
                    )

            # Perform external fetch outside DB transaction
            try:
                outcome = await self.handler.fetch_source(
                    source=source,
                    schedule_state=schedule_state,
                    http_client=http_client,
                )
                if outcome.status not in ("success", "failed", "not_modified") or (
                    outcome.raw_observations
                    and len(outcome.raw_observations) != len(outcome.observations)
                ):
                    raise ValueError
            except Exception as exc:
                # Isolate one broken adapter without logging bodies, headers or query strings.
                outcome = SourceFetchOutcome(
                    status="failed", error_code="adapter_failed", error_detail=type(exc).__name__
                )
            duration_ms = max(1, int((time.monotonic() - started_mono) * 1000))
            finished_utc = now_utc + timedelta(seconds=time.monotonic() - cycle_started)

            return await self._persist_outcome(
                source=source,
                idem_key=idem_key,
                outcome=outcome,
                duration_ms=duration_ms,
                started_utc=now_utc,
                finished_utc=finished_utc,
                lease=schedule_state.lease_owner,
            )

    async def _persist_outcome(
        self,
        *,
        source: SourceModel,
        idem_key: str,
        outcome: SourceFetchOutcome,
        duration_ms: int,
        started_utc: datetime,
        finished_utc: datetime,
        lease: str | None,
    ) -> SourceCycleResult:
        new_events = 0
        updated_events = 0
        unchanged = 0
        http_304_hits = int(outcome.status == "not_modified" and outcome.http_status == 304)
        fetched_count = len(outcome.observations)

        persist_start = time.monotonic()

        def owns(st: SourceScheduleStateModel) -> bool:
            now = finished_utc + timedelta(seconds=time.monotonic() - persist_start)
            return (
                lease is not None
                and st.lease_owner == lease
                and st.lease_expires_at is not None
                and st.lease_expires_at > now
            )

        # Persist parsed observations cleanly through PaddockService
        if outcome.status == "success" and outcome.observations:
            producer = AuthenticatedProducer(
                token_sha256=source.token_sha256 or "",
                sources_by_id={source.id: source},
            )
            raw_list: Sequence[Mapping[str, Any]] = outcome.raw_observations or [
                obs.model_dump(mode="json") for obs in outcome.observations
            ]
            for obs_in, raw_payload in zip(outcome.observations, raw_list, strict=True):
                # A long alias must not truncate the content digest. Preserve distinct
                # observation times for legitimate A -> B -> A changes.
                obs_idem = "sched-" + compute_request_sha256(raw_payload)
                async with self.db_manager.session_factory() as obs_session:
                    owner = await obs_session.get(
                        SourceScheduleStateModel, source.id, with_for_update=True
                    )
                    if owner is None or not owns(owner):
                        return self._expired(source.id)
                    svc = PaddockService(obs_session)
                    try:
                        replay = await obs_session.scalar(
                            select(ObservationModel.id).where(
                                ObservationModel.source_id == source.id,
                                ObservationModel.idempotency_key == obs_idem,
                            )
                        )
                        receipt = await svc.submit_observation(
                            producer=producer,
                            idempotency_key=obs_idem,
                            raw_payload=raw_payload,
                            obs_in=obs_in,
                        )
                        revision = await obs_session.scalar(
                            select(EventRevisionModel.revision)
                            .where(
                                EventRevisionModel.primary_observation_id == receipt.observation_id
                            )
                            .order_by(EventRevisionModel.revision)
                            .limit(1)
                        )
                        if replay is not None or revision is None:
                            unchanged += 1
                        elif revision == 1:
                            new_events += 1
                        else:
                            updated_events += 1
                    except (ServiceError, PaddockDomainError) as exc:
                        await obs_session.rollback()
                        logger.warning(
                            "scheduler_observation_rejected", source_id=source.id, error=exc.code
                        )
                        outcome = SourceFetchOutcome(
                            status="failed", error_code="invalid_observation"
                        )
                        break

        should_alert: dict[str, Any] | None = None
        async with self.db_manager.session_factory() as session:
            st = (
                await session.execute(
                    select(SourceScheduleStateModel)
                    .where(SourceScheduleStateModel.source_id == source.id)
                    .with_for_update()
                )
            ).scalar_one()

            if not owns(st):
                return self._expired(source.id)
            st.requests_used_today += 1
            st.last_run_at = finished_utc
            st.last_latency_ms = duration_ms
            st.avg_latency_ms = (
                float(duration_ms)
                if st.avg_latency_ms is None
                else round(st.avg_latency_ms * 0.7 + duration_ms * 0.3, 2)
            )
            st.lease_owner = None
            st.lease_expires_at = None
            st.updated_at = finished_utc

            if outcome.status == "failed":
                st.consecutive_failures += 1
                st.last_error_code = outcome.error_code or "upstream_fetch_failure"
                backoff_sec = max(
                    outcome.retry_after, compute_backoff_seconds(st.consecutive_failures)
                )
                st.backoff_until = finished_utc + timedelta(seconds=backoff_sec)
                st.next_run_at = st.backoff_until

                if st.consecutive_failures >= CIRCUIT_OPEN_THRESHOLD:
                    st.health_status = "circuit_open"
                    st.circuit_open_until = max(
                        st.backoff_until, finished_utc + CIRCUIT_OPEN_DURATION
                    )
                    st.next_run_at = st.circuit_open_until
                    should_alert = {
                        "event": "scheduler_circuit_open",
                        "source_id": source.id,
                        "consecutive_failures": st.consecutive_failures,
                        "error_code": st.last_error_code,
                        "circuit_open_until": format_rfc3339(st.circuit_open_until),
                    }
                elif st.consecutive_failures >= 2:
                    st.health_status = "backoff"
                else:
                    st.health_status = "degraded"

                # Persist failure and its run in the same transaction.
                session.add(
                    SchedulerRunLogModel(
                        id=uuid.uuid4(),
                        source_id=source.id,
                        idempotency_key=idem_key,
                        status="failed",
                        http_304_hits=0,
                        fetched_count=0,
                        new_events_count=0,
                        updated_events_count=0,
                        unchanged_count=0,
                        duration_ms=duration_ms,
                        error_code=st.last_error_code,
                        started_at=started_utc,
                        finished_at=finished_utc,
                    )
                )
                # Record isolated fetch failure (published events remain untouched)
                svc = PaddockService(session)
                await svc.record_source_fetch_failure(
                    source_id=source.id,
                    signal_code=st.last_error_code,
                    source_url=outcome.target_url,
                    http_status=outcome.http_status,
                    detail=outcome.error_detail,
                )
            else:
                st.consecutive_failures = 0
                st.backoff_until = None
                st.circuit_open_until = None
                st.last_error_code = None
                st.health_status = "healthy"
                st.last_success_at = finished_utc

                discovered_changes = new_events + updated_events
                if outcome.status == "not_modified" or discovered_changes == 0:
                    st.consecutive_unchanged += 1
                else:
                    st.consecutive_unchanged = 0
                st.items_discovered_total += new_events

                next_interval = adapt_poll_interval(
                    current_interval=st.poll_interval_seconds,
                    min_interval=st.adaptive_min_seconds,
                    max_interval=st.adaptive_max_seconds,
                    discovered_changes=discovered_changes,
                    consecutive_unchanged=st.consecutive_unchanged,
                    imminent_booking=outcome.imminent_booking,
                )
                st.poll_interval_seconds = next_interval
                st.next_run_at = finished_utc + timedelta(seconds=next_interval)

                cp = dict(st.checkpoint or {})
                if outcome.etag:
                    cp["etag"] = outcome.etag
                if outcome.last_modified:
                    cp["last_modified"] = outcome.last_modified
                if outcome.checkpoint_updates:
                    cp.update(outcome.checkpoint_updates)
                st.checkpoint = cp

                session.add(
                    SchedulerRunLogModel(
                        id=uuid.uuid4(),
                        source_id=source.id,
                        idempotency_key=idem_key,
                        status=outcome.status,
                        http_304_hits=http_304_hits,
                        fetched_count=fetched_count,
                        new_events_count=new_events,
                        updated_events_count=updated_events,
                        unchanged_count=unchanged,
                        duration_ms=duration_ms,
                        error_code=None,
                        started_at=started_utc,
                        finished_at=finished_utc,
                    )
                )
                await session.commit()

        if should_alert is not None:
            await self._dispatch_alert(should_alert)

        return SourceCycleResult(
            source_id=source.id,
            status=outcome.status,
            http_304_hit=http_304_hits > 0,
            fetched_count=fetched_count,
            new_events_count=new_events,
            updated_events_count=updated_events,
            unchanged_count=unchanged,
            duration_ms=duration_ms,
            error_code=outcome.error_code,
        )

    async def _dispatch_alert(self, payload: dict[str, Any]) -> None:
        if self._alert_sender is not None:
            try:
                await self._alert_sender(payload)
            except Exception as exc:
                logger.warning("scheduler_alert_sender_failed", error=str(exc))
            return

        webhook = self.settings.alert_webhook_url
        if not webhook:
            return
        if not is_safe_public_https_url(webhook):
            logger.warning("scheduler_alert_webhook_ssrf_blocked")
            return
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.post(webhook, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("scheduler_alert_webhook_post_failed", error=str(exc))

    @staticmethod
    def _expired(source_id: str) -> SourceCycleResult:
        return SourceCycleResult(source_id, "skipped", False, 0, 0, 0, 0, 0, "lost_lease")
