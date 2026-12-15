"""WP-1 Real PostgreSQL 16 tests for the 100x High-Concurrency Continuous Scheduler."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import ActivityCategory, EventKind, EventLifecycle
from paddock_service.models import (
    SchedulerRunLogModel,
    SourceCandidateModel,
    SourceModel,
    SourceScheduleStateModel,
)
from paddock_service.scheduler import (
    CIRCUIT_OPEN_THRESHOLD,
    ContinuousScheduler,
    DefaultHttpSourceHandler,
    SourceFetchOutcome,
    is_safe_public_https_url,
)
from paddock_service.schemas import (
    BookingStatus,
    FactsIn,
    ObservationIn,
    SchedulerHealthWire,
    SourceCandidateListWire,
)
from tests.conftest import SeedSourceFn


async def test_muse_health_needs_recent_success_and_ignores_late_reports(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, api_client: AsyncClient
) -> None:
    sid = "muse-instagram-cloud"
    _, token = await seed_source(source_id=sid, source_type="api", tier=5)
    now = datetime.now(UTC)

    async def report(key: str, when: datetime, status: str = "success") -> httpx.Response:
        return await api_client.post(
            "/v1/producer-runs",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
            json={
                "source_id": sid,
                "status": status,
                "started_at": when.isoformat(),
                "finished_at": when.isoformat(),
                "checkpoint": {"target_url": "https://example.invalid/", "scan": key},
            },
        )

    endpoint = "/v1/scheduler/health"
    assert (await api_client.get(endpoint)).json()["status"] == "stale"
    assert (await report("old", now - timedelta(days=5))).status_code == 202
    health = (await api_client.get(endpoint)).json()
    assert health["status"] == "stale" and health["total_runs_24h"] == 0
    assert "heartbeat_overdue" in health["alerts"][0]
    worker = ContinuousScheduler(
        db_manager=db_manager, settings=Settings(), handler=DefaultHttpSourceHandler()
    )
    assert not await worker.lease_due_sources(now=now)
    assert (await report("skip", now - timedelta(minutes=8), "skipped")).status_code == 202
    assert (await api_client.get(endpoint)).json()["status"] == "stale"
    assert (await report("future", now + timedelta(days=1))).status_code == 422
    assert (await report("current", now, "not_modified")).status_code == 202
    assert (await report("late", now - timedelta(minutes=2), "failed")).status_code == 202
    healthy = (await api_client.get(endpoint)).json()
    assert healthy["status"] == "healthy"
    assert healthy["http_304_hit_rate"] == 0
    async with db_manager.session_factory() as session:
        state = await session.get(SourceScheduleStateModel, sid)
        assert state is not None and state.checkpoint == {"scan": "current"}
        assert state.next_run_at == now + timedelta(hours=1)


async def test_registered_source_does_not_follow_redirects_or_unregistered_targets() -> None:
    seen: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://another.invalid/"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        for origin in ["unregistered.invalid", "registered.invalid"]:
            result = await DefaultHttpSourceHandler().fetch_source(
                source=SourceModel(allowed_hosts=["registered.invalid"]),
                schedule_state=SourceScheduleStateModel(
                    checkpoint={"target_url": f"https://{origin}/"}
                ),
                http_client=client,
            )
            assert result.status == "failed"
    assert seen == ["https://registered.invalid/"]


@pytest.mark.asyncio
async def test_scheduler_leasing_skip_locked_priority_and_stale_lease_recovery(
    db_manager: DatabaseManager,
    seed_source: SeedSourceFn,
) -> None:
    """Verify SKIP LOCKED concurrent leasing, priority ordering, and stale lease recovery."""
    await seed_source(
        source_id="src-low-tier5",
        publisher="Low Tier Fan Site",
        tier=5,
        allowed_hosts=["low.example.com"],
    )
    await seed_source(
        source_id="src-high-tier1",
        publisher="High Tier Governing Body",
        tier=1,
        allowed_hosts=["high.example.com"],
    )
    await seed_source(
        source_id="src-mid-tier3",
        publisher="Mid Tier Circuit",
        tier=3,
        allowed_hosts=["mid.example.com"],
    )

    settings = Settings(database_url=db_manager.engine.url.render_as_string(hide_password=False))
    sched_a = ContinuousScheduler(
        db_manager=db_manager,
        settings=settings,
        handler=DefaultHttpSourceHandler(),
        worker_id="worker-a",
    )
    sched_b = ContinuousScheduler(
        db_manager=db_manager,
        settings=settings,
        handler=DefaultHttpSourceHandler(),
        worker_id="worker-b",
    )

    now_utc = datetime.now(UTC)
    created = await sched_a.ensure_schedule_states(now=now_utc)
    assert created == 3

    # Simulate crashed worker holding an expired lease on src-mid-tier3
    async with db_manager.session_factory() as session:
        await session.execute(
            update(SourceScheduleStateModel)
            .where(SourceScheduleStateModel.source_id == "src-mid-tier3")
            .values(
                lease_owner="crashed-worker",
                lease_expires_at=now_utc - timedelta(seconds=30),
            )
        )
        await session.commit()

    recovered = await sched_a.recover_stale_leases(now=now_utc)
    assert recovered == 1

    # Worker A leases batch_size=2 -> gets highest priorities (tier 1, then tier 3)
    leased_a = await sched_a.lease_due_sources(batch_size=2, now=now_utc)
    assert [src.id for src, _ in leased_a] == ["src-high-tier1", "src-mid-tier3"]

    # Worker B concurrently leases -> SKIP LOCKED skips Worker A's locked rows and gets tier 5!
    leased_b = await sched_b.lease_due_sources(batch_size=2, now=now_utc)
    assert [src.id for src, _ in leased_b] == ["src-low-tier5"]


@pytest.mark.asyncio
async def test_scheduler_conditional_get_304_adaptive_polling_and_idempotency(
    db_manager: DatabaseManager,
    seed_source: SeedSourceFn,
) -> None:
    """Verify Conditional GET 200 -> 304 fast-path, adaptive polling, and run idempotency."""
    await seed_source(
        source_id="silverstone-official",
        publisher="Silverstone Circuit",
        tier=3,
        allowed_hosts=["www.silverstone.example"],
    )

    call_count = 0
    seen_if_none_match: list[str | None] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        seen_if_none_match.append(request.headers.get("If-None-Match"))
        if call_count == 1:
            payload = {"title": "Silverstone Festival Fan Zone", "start_date": "2026-07-03"}
            return httpx.Response(
                200,
                json=payload,
                headers={
                    "ETag": '"v1-silverstone"',
                    "Last-Modified": "Mon, 01 Dec 2026 08:00:00 GMT",
                },
            )
        assert request.headers.get("If-None-Match") == '"v1-silverstone"'
        return httpx.Response(304, headers={"ETag": '"v1-silverstone"'})

    async def parse_json_event(
        source: SourceModel,
        _state: SourceScheduleStateModel,
        resp: httpx.Response,
    ) -> list[ObservationIn]:
        data = resp.json()
        return [
            ObservationIn(
                source_id=source.id,
                external_key="silverstone-2026-fan-zone",
                source_url="https://www.silverstone.example/events/fan-zone",
                observed_at=datetime.now(UTC),
                body_sha256=hashlib.sha256(resp.content).hexdigest(),
                facts=FactsIn(
                    kind=EventKind.POPUP,
                    activity_category=ActivityCategory.TEAM_FAN_EVENT,
                    lifecycle=EventLifecycle.SCHEDULED,
                    booking_status=BookingStatus.OPEN,
                    title=str(data["title"]),
                    organizer="Silverstone Circuit",
                    region="Silverstone, UK",
                    venue="Silverstone Fan Zone",
                    start_date=data["start_date"],
                    end_date="2026-07-05",
                ),
            )
        ]

    settings = Settings(database_url=db_manager.engine.url.render_as_string(hide_password=False))
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    try:
        scheduler = ContinuousScheduler(
            db_manager=db_manager,
            settings=settings,
            handler=DefaultHttpSourceHandler(
                url_resolver=lambda _s, _st: "https://www.silverstone.example/feed.json",
                parser=parse_json_event,
            ),
            http_client=http_client,
        )

        t0 = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)
        summary1 = await scheduler.run_once(now=t0, cycle_id="cycle-001")
        assert summary1.leased_count == 1
        assert summary1.success_count == 1
        assert summary1.results[0].new_events_count == 1

        # Verify adaptive polling sped up from default 3600s -> 1800s on new discovery
        async with db_manager.session_factory() as session:
            st1 = (
                await session.execute(
                    select(SourceScheduleStateModel).where(
                        SourceScheduleStateModel.source_id == "silverstone-official"
                    )
                )
            ).scalar_one()
            assert st1.poll_interval_seconds == 1800
            assert st1.checkpoint["etag"] == '"v1-silverstone"'
            assert st1.consecutive_unchanged == 0
            assert st1.items_discovered_total == 1

        # Make source due again and run cycle-002 -> Conditional GET returns 304 Not Modified
        t1 = t0 + timedelta(seconds=1801)
        summary2 = await scheduler.run_once(now=t1, cycle_id="cycle-002")
        assert summary2.not_modified_count == 1
        assert summary2.results[0].http_304_hit is True
        assert seen_if_none_match == [None, '"v1-silverstone"']

        # Make source due again and run cycle-003 -> 2nd consecutive 304 backs off interval!
        t2 = t1 + timedelta(seconds=1801)
        summary3 = await scheduler.run_once(now=t2, cycle_id="cycle-003")
        assert summary3.not_modified_count == 1

        async with db_manager.session_factory() as session:
            st3 = (
                await session.execute(
                    select(SourceScheduleStateModel).where(
                        SourceScheduleStateModel.source_id == "silverstone-official"
                    )
                )
            ).scalar_one()
            assert st3.consecutive_unchanged == 2
            assert st3.poll_interval_seconds == 2700  # 1800 * 1.5

            # Replaying same cycle_id is idempotent (skipped without duplicate HTTP call)
            await session.execute(
                update(SourceScheduleStateModel)
                .where(SourceScheduleStateModel.source_id == "silverstone-official")
                .values(next_run_at=t2)
            )
            await session.commit()

        replay = await scheduler.run_once(now=t2, cycle_id="cycle-003")
        assert replay.results[0].status == "skipped"
        assert call_count == 3
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_scheduler_daily_budget_reset_backoff_circuit_breaker_and_alert_hook(
    db_manager: DatabaseManager,
    seed_source: SeedSourceFn,
) -> None:
    """Verify budget enforcement + UTC reset, backoff -> circuit_open, and SSRF-safe alerts."""
    assert is_safe_public_https_url("https://hooks.example.com/alerts") is True
    assert is_safe_public_https_url("http://hooks.example.com/alerts") is False
    assert is_safe_public_https_url("https://127.0.0.1/hook") is False
    assert is_safe_public_https_url("https://10.0.0.5/hook") is False
    assert is_safe_public_https_url("https://localhost/hook") is False

    await seed_source(
        source_id="flaky-partner",
        publisher="Flaky Partner",
        tier=4,
        allowed_hosts=["flaky.example.com"],
    )

    alerts: list[dict[str, Any]] = []

    async def capture_alert(payload: dict[str, Any]) -> None:
        alerts.append(payload)

    class FailingHandler:
        async def fetch_source(
            self,
            *,
            source: SourceModel,
            schedule_state: SourceScheduleStateModel,
            http_client: httpx.AsyncClient,
        ) -> SourceFetchOutcome:
            return SourceFetchOutcome(
                status="failed",
                http_status=503,
                error_code="http_5xx",
                error_detail="Upstream 503",
                target_url="https://flaky.example.com/events",
            )

    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        scheduler_default_daily_budget=2,
    )
    scheduler = ContinuousScheduler(
        db_manager=db_manager,
        settings=settings,
        handler=FailingHandler(),
        alert_sender=capture_alert,
    )

    t0 = datetime(2026, 12, 7, 23, 50, 0, tzinfo=UTC)
    await scheduler.ensure_schedule_states(now=t0)

    # Trigger 2 failures -> hits daily budget of 2
    for idx in range(2):
        async with db_manager.session_factory() as session:
            await session.execute(
                update(SourceScheduleStateModel)
                .where(SourceScheduleStateModel.source_id == "flaky-partner")
                .values(next_run_at=t0, backoff_until=None)
            )
            await session.commit()
        res = await scheduler.run_once(now=t0 + timedelta(seconds=idx), cycle_id=f"fail-{idx}")
        assert res.failed_count == 1

    # 3rd attempt before UTC midnight -> budget_exhausted!
    async with db_manager.session_factory() as session:
        await session.execute(
            update(SourceScheduleStateModel)
            .where(SourceScheduleStateModel.source_id == "flaky-partner")
            .values(next_run_at=t0, backoff_until=None)
        )
        await session.commit()
    res_budget = await scheduler.run_once(now=t0 + timedelta(seconds=5), cycle_id="budget-hit")
    assert res_budget.budget_exhausted_count == 1

    # Raise budget & drive up to CIRCUIT_OPEN_THRESHOLD (5) -> circuit_open + alert hook!
    t_next_day = datetime(2026, 12, 8, 0, 5, 0, tzinfo=UTC)
    async with db_manager.session_factory() as session:
        await session.execute(
            update(SourceScheduleStateModel)
            .where(SourceScheduleStateModel.source_id == "flaky-partner")
            .values(daily_budget_requests=20, next_run_at=t_next_day, backoff_until=None)
        )
        await session.commit()

    # After midnight reset (requests_used_today resets to 0) + 3 more failures -> total 5 -> open!
    for idx in range(3):
        async with db_manager.session_factory() as session:
            await session.execute(
                update(SourceScheduleStateModel)
                .where(SourceScheduleStateModel.source_id == "flaky-partner")
                .values(next_run_at=t_next_day, backoff_until=None)
            )
            await session.commit()
        await scheduler.run_once(
            now=t_next_day + timedelta(seconds=idx), cycle_id=f"fail-day2-{idx}"
        )

    async with db_manager.session_factory() as session:
        st = (
            await session.execute(
                select(SourceScheduleStateModel).where(
                    SourceScheduleStateModel.source_id == "flaky-partner"
                )
            )
        ).scalar_one()
        assert st.consecutive_failures == CIRCUIT_OPEN_THRESHOLD
        assert st.health_status == "circuit_open"
        assert st.circuit_open_until is not None
        assert st.requests_used_today == 3  # Reset happened at UTC midnight!

    assert len(alerts) == 1
    assert alerts[0]["event"] == "scheduler_circuit_open"
    assert alerts[0]["source_id"] == "flaky-partner"


@pytest.mark.asyncio
async def test_scheduler_high_concurrency_30_sources_and_health_endpoints(
    db_manager: DatabaseManager,
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify 30 concurrent sources finish rapidly and /v1/scheduler/health + /candidates work."""
    for i in range(30):
        await seed_source(
            source_id=f"global-src-{i:02d}",
            publisher=f"Global Source {i:02d}",
            tier=(i % 5) + 1,
            allowed_hosts=[f"host-{i % 5}.example.com"],
        )

    class FastConcurrentHandler:
        async def fetch_source(
            self,
            *,
            source: SourceModel,
            schedule_state: SourceScheduleStateModel,
            http_client: httpx.AsyncClient,
        ) -> SourceFetchOutcome:
            await asyncio.sleep(0.01)
            return SourceFetchOutcome(
                status="not_modified" if int(source.id.split("-")[-1]) % 3 == 0 else "success",
                http_status=304 if int(source.id.split("-")[-1]) % 3 == 0 else 200,
                etag=f'"etag-{source.id}"',
            )

    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        scheduler_max_concurrency=16,
        scheduler_per_host_concurrency=3,
    )
    scheduler = ContinuousScheduler(
        db_manager=db_manager,
        settings=settings,
        handler=FastConcurrentHandler(),
    )
    summary = await scheduler.run_once(batch_size=30)
    assert summary.leased_count == 30
    assert summary.completed_count == 30
    assert summary.not_modified_count == 10
    assert summary.success_count == 20

    # Seed a candidate record and query GET /v1/sources/candidates
    async with db_manager.session_factory() as session:
        session.add(
            SourceCandidateModel(
                candidate_id="cand-heineken-01",
                url="https://www.heineken.com/f1",
                handle="@heineken",
                platform="web",
                discovered_organizer="Heineken",
                verification_status="verified",
                http_status=200,
                robots_allowed=True,
                stability_checks_passed=2,
            )
        )
        await session.commit()

    health_resp = await api_client.get("/v1/scheduler/health")
    assert health_resp.status_code == 200
    health = SchedulerHealthWire.model_validate(health_resp.json())
    assert health.total_sources == 30
    assert health.enabled_sources == 30
    assert health.healthy_sources == 30
    assert health.total_runs_24h == 30
    assert abs(health.http_304_hit_rate - (10 / 30)) < 0.01
    assert health.p50_latency_ms is not None
    assert health.p95_latency_ms is not None

    cand_resp = await api_client.get(
        "/v1/sources/candidates", params={"verification_status": "verified"}
    )
    assert cand_resp.status_code == 200
    cands = SourceCandidateListWire.model_validate(cand_resp.json())
    assert cands.total == 1
    assert cands.items[0].candidate_id == "cand-heineken-01"

    # Sanity check run logs persisted cleanly
    async with db_manager.session_factory() as session:
        runs = (await session.execute(select(SchedulerRunLogModel))).scalars().all()
        assert len(runs) == 30
        assert json.loads(health_resp.text)["status"] == "healthy"


async def test_stale_worker_cannot_publish_or_clear_replacement_lease(
    db_manager: DatabaseManager, seed_source: SeedSourceFn
) -> None:
    await seed_source(source_id="race-source")
    start = datetime.now(UTC)
    settings = Settings(scheduler_lease_seconds=15)
    waiting = asyncio.Event()
    resume = asyncio.Event()

    class Delayed:
        async def fetch_source(
            self,
            *,
            source: SourceModel,
            schedule_state: SourceScheduleStateModel,
            http_client: httpx.AsyncClient,
        ) -> SourceFetchOutcome:
            waiting.set()
            await resume.wait()
            return SourceFetchOutcome(
                status="success",
                checkpoint_updates={"wrong": True},
                observations=(
                    ObservationIn(
                        source_id=source.id,
                        external_key="late",
                        body_sha256="a" * 64,
                        source_url="https://f1exhibition.com/",
                        observed_at=start,
                        facts=FactsIn(kind=EventKind.OTHER, title="Late arrival"),
                    ),
                ),
            )

    runner = ContinuousScheduler(
        db_manager=db_manager, settings=settings, handler=Delayed(), worker_id="reused"
    )
    first = asyncio.create_task(runner.run_once(now=start))
    try:
        await asyncio.wait_for(waiting.wait(), 5)
        ((_, new),) = await runner.lease_due_sources(now=start + timedelta(seconds=16))
    finally:
        resume.set()
    result = await first
    assert result.results[0].error_code == "lost_lease"
    from paddock_service.models import ObservationModel

    async with db_manager.session_factory() as session:
        st = await session.get(SourceScheduleStateModel, "race-source")
        assert st and st.lease_owner == new.lease_owner and "wrong" not in st.checkpoint
        assert await session.scalar(select(ObservationModel.id)) is None


@pytest.mark.parametrize(
    ("status", "expected_status", "error"),
    [
        (200, "failed", "parser_not_configured"),
        (304, "not_modified", None),
        (429, "failed", "http_429"),
    ],
)
async def test_parserless_fetch_never_counts_as_intelligence(
    status: int, expected_status: str, error: str | None
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(status, headers={"Retry-After": "7200"})
        )
    ) as client:
        outcome = await DefaultHttpSourceHandler().fetch_source(
            source=SourceModel(allowed_hosts=["registered.example"]),
            schedule_state=SourceScheduleStateModel(checkpoint={}),
            http_client=client,
        )
        assert (outcome.status, outcome.error_code) == (expected_status, error)
        if status == 429:
            assert outcome.retry_after == 7200
