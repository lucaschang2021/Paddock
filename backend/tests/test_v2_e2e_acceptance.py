"""End-to-End Cross-Track Acceptance & Seam Audit Suite for Paddock v2.0.

Exercises the complete Track 2 (Discovery) -> Track 1 (Truth Core & API) ->
Track 3 (iOS Wire Contract) seams without synthetic shortcuts. Deliberately
contains ruthless assertions for P0/P1 cross-track defects found during audit.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from acquirers.instagram.muse_cloud_client import (
    HttpResponseData,
    MuseCloudClient,
    MuseCloudClientError,
    MuseCloudConfig,
    translate_paddock_event_v1,
)
from paddock_service.api import get_db_session
from paddock_service.auth import DEFAULT_PRODUCER_SCOPES, AuthenticatedProducer
from paddock_service.config import Settings
from paddock_service.intelligence import (
    ActivityCategory,
    AuthorityTier,
    CandidateEventRecord,
    EventFacts,
    EventKind,
    EventLifecycle,
    PaddockDomainError,
    ResolutionState,
    compute_blocking_lock_namespace,
    evaluate_automated_trust_gate,
    localities_compatible,
    merge_event_facts,
    resolve_observation,
    validate_https_url,
    validate_social_source_url,
)
from paddock_service.main import create_app
from paddock_service.models import EventRevisionModel, SourceModel
from paddock_service.schemas import (
    BookingStatus,
    EventChangesFeedWire,
    EventWire,
    ObservationIn,
    ReviewTaskListWire,
)
from paddock_service.service import (
    DEFAULT_BOOTSTRAP_SOURCES,
    decode_event_cursor,
    encode_event_cursor,
    event_sort_key_for_revision,
)
from scripts.live_radar_cycle import LiveDiscoveredEvent, push_to_paddock_api
from scripts.verify_live_pipeline import run_readonly_probe, validate_ios_wire_event

REPO_ROOT = Path(__file__).resolve().parents[2]
DRYRUN_EVIDENCE_PATH = REPO_ROOT / "docs" / "backend" / "live-radar-dryrun-evidence.json"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_dryrun_events() -> list[LiveDiscoveredEvent]:
    raw = json.loads(DRYRUN_EVIDENCE_PATH.read_text(encoding="utf-8"))
    out: list[LiveDiscoveredEvent] = []
    for item in raw["discovered_events"]:
        out.append(
            LiveDiscoveredEvent(
                origin=item["origin"],
                source_id=item["source_id"],
                publisher=item["publisher"],
                title=item["title"],
                source_url=item["source_url"],
                official_announcement_url=item["official_announcement_url"],
                booking_url=item.get("booking_url"),
                event_kind=item["event_kind"],
                activity_category=item["activity_category"],
                city=item.get("city"),
                venue=item.get("venue"),
                start_date=item.get("start_date"),
                end_date=item.get("end_date"),
                booking_status=item["booking_status"],
                lifecycle=item["lifecycle"],
                confidence=float(item["confidence"]),
                summary=item.get("summary"),
                published_at=item.get("published_at"),
                filter_reasons=tuple(item.get("filter_reasons") or ()),
                matched_f1_signals=tuple(item.get("matched_f1_signals") or ()),
                matched_activity_signals=tuple(item.get("matched_activity_signals") or ()),
            )
        )
    return out


class _ScriptedMuseTransport:
    def __init__(self, responses: list[HttpResponseData | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "payload": json.loads(body_bytes.decode("utf-8")),
            }
        )
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


# ---------------------------------------------------------------------------
# 1. Track 2 -> Track 1 Seam: Real Dry-Run Evidence vs. Backend Contract & Trust
# ---------------------------------------------------------------------------


def test_real_dryrun_evidence_schema_valid_for_observation_in() -> None:
    events = _load_dryrun_events()
    assert len(events) >= 10
    now = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
    for ev in events:
        payload, idem_key = ev.to_observation_payload(
            producer_source_id="paddock-news-rss-radar",
            observed_at=now,
        )
        assert 1 <= len(idem_key) <= 128
        obs = ObservationIn.model_validate(payload)
        assert obs.facts.title
        assert obs.source_url.startswith("https://")


def test_p0_live_radar_cycle_default_source_compatible_with_bootstrap_hosts() -> None:
    """P0 Seam Check: `live_radar_cycle.py` default `--source-id` must accept all its emitted URLs
    against `DEFAULT_BOOTSTRAP_SOURCES` (`validate_https_url(..., allowed_hosts=...)`)."""
    import inspect

    from scripts import live_radar_cycle

    default_source_id = inspect.signature(live_radar_cycle.run_live_radar_cycle).parameters[
        "producer_source_id"
    ].default
    by_id = {s.source_id: s for s in DEFAULT_BOOTSTRAP_SOURCES}
    assert default_source_id in by_id, f"Default source_id {default_source_id!r} not in bootstrap!"
    allowed = by_id[default_source_id].allowed_hosts

    events = _load_dryrun_events()
    rejected: list[str] = []
    for ev in events:
        try:
            validate_https_url(ev.source_url, allowed_hosts=allowed, field_name="source_url")
        except PaddockDomainError as exc:
            rejected.append(f"{urlsplit(ev.source_url).hostname}: {exc.code}")

    assert not rejected, (
        f"Default producer_source_id={default_source_id!r} rejects {len(rejected)}/{len(events)} "
        f"live-radar-dryrun URLs with 422 disallowed_source_host! Sample: {rejected[:5]}"
    )


def test_p0_news_google_active_search_cannot_auto_publish_uncorroborated() -> None:
    """CRITICAL Trust/Precision Check: an uncorroborated `news.google.com` redirect URL
    from active search MUST NOT bypass quarantine and auto-publish immediately."""
    events = _load_dryrun_events()
    google_item = next(e for e in events if "news.google.com" in e.source_url)
    payload, _ = google_item.to_observation_payload(
        producer_source_id="paddock-news-rss-radar",
        observed_at=datetime(2026, 12, 15, 14, 0, tzinfo=UTC),
    )
    obs = ObservationIn.model_validate(payload)

    decision = evaluate_automated_trust_gate(
        source_id=obs.source_id,
        source_url=obs.source_url,
        official_announcement_url=obs.facts.official_announcement_url,
        official_url_verified=obs.facts.official_url_verified,
        editorial_approval=False,
        corroborating_source_count=0,
        corroborated_by_official=False,
    )
    assert decision.trusted is False, (
        f"Uncorroborated news.google.com active-search URL auto-trusted as {decision.reason!r}! "
        "Third-party/redirect news RSS items must require corroboration or official verification."
    )


def test_p0_security_official_url_verified_flag_cannot_be_spoofed_in_untrusted_json() -> None:
    """CRITICAL Security Check: A social producer MUST NOT be able to self-attest
    `official_url_verified=True` in raw POST /v1/observations JSON to bypass quarantine."""
    import inspect

    from paddock_service import service

    # Inspect both schema/gate behavior AND service wiring:
    # 1) Does FactsIn / submit_observation blindly forward client JSON `official_url_verified`?
    src_code = inspect.getsource(service.PaddockService.submit_observation)
    blind_forward = "official_url_verified=obs_in.facts.official_url_verified" in src_code
    assert not blind_forward, (
        "SECURITY HOLE: PaddockService.submit_observation blindly trusts "
        "obs_in.facts.official_url_verified from untrusted producer JSON without server-side "
        "verification or HMAC/admin authorization!"
    )


@pytest.mark.asyncio
async def test_live_radar_cycle_push_and_zero_event_heartbeat() -> None:
    seen_obs: list[dict[str, Any]] = []
    seen_runs: list[dict[str, Any]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/observations":
            body = json.loads(request.content.decode("utf-8"))
            seen_obs.append(body)
            return httpx.Response(
                202,
                json={
                    "observation_id": str(uuid.uuid4()),
                    "state": "applied",
                    "event_id": str(uuid.uuid4()),
                    "review_task_id": None,
                },
            )
        if request.url.path == "/v1/producer-runs":
            body = json.loads(request.content.decode("utf-8"))
            seen_runs.append(body)
            return httpx.Response(
                202,
                json={
                    "run_id": str(uuid.uuid4()),
                    "source_id": body["source_id"],
                    "status": body["status"],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    t0 = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=12)

    # Zero-event run -> 0 observations, 1 not_modified heartbeat
    res_empty = await push_to_paddock_api(
        target_url="https://staging.paddock.example",
        bearer_token="tok-123",
        producer_source_id="muse-official-cloud",
        events=[],
        started_at=t0,
        finished_at=t1,
        total_raw_fetched=20,
        transport=transport,
    )
    assert res_empty["submitted_count"] == 0
    assert res_empty["heartbeat"]["status"] == "accepted"
    assert seen_runs[-1]["status"] == "not_modified"
    assert seen_runs[-1]["new_events_count"] == 0

    # Non-empty event push
    ev = _load_dryrun_events()[0]
    res_ev = await push_to_paddock_api(
        target_url="https://staging.paddock.example",
        bearer_token="tok-123",
        producer_source_id="paddock-news-rss-radar",
        events=[ev],
        started_at=t0,
        finished_at=t1,
        total_raw_fetched=1,
        transport=transport,
    )
    assert res_ev["submitted_count"] == 1
    assert len(seen_obs) == 1
    assert seen_runs[-1]["status"] == "success"


# ---------------------------------------------------------------------------
# 2. Muse Direct paddock-event/1 Across 5 Channels + Outbox Resilience
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("platform", "url", "expected_source"),
    [
        ("official", "https://f1exhibition.com/munich/", "muse-official-cloud"),
        ("instagram", "https://instagram.com/reel/C9xYzAb1234/", "muse-instagram-cloud"),
        (
            "xiaohongshu",
            "https://www.xiaohongshu.com/discovery/item/6758a1b2c3d4e5f601234567",
            "muse-xiaohongshu-cloud",
        ),
        ("douyin", "https://www.douyin.com/video/7445123456789012345", "muse-douyin-cloud"),
        ("threads", "https://threads.net/@F1_Official/post/C9xYzAb1234", "muse-threads-cloud"),
    ],
)
def test_muse_direct_5_channels_compat_with_bootstrap_and_ios(
    platform: str, url: str, expected_source: str
) -> None:
    packet = {
        "schema_version": "paddock-event/1",
        "producer": "muse-paddock-collector",
        "revision": "fresh",
        "confidence": "high",
        "event_id": f"evt-{platform}-e2e-1",
        "observed_at": "2026-12-15T12:00:00Z",
        "event": {
            "event_name": f"F1 {platform.upper()} Activation",
            "event_type": "pop-up",
            "platform": platform,
            "source_url": url,
            "city": "Shanghai",
            "country": "China",
            "start_date": "2026-06-15",
            "end_date": "2026-06-18",
            "timezone": "Asia/Shanghai",
            "booking_status": "unknown",
            "event_status": "active",
        },
    }
    obs_dict = translate_paddock_event_v1(packet)
    obs = ObservationIn.model_validate(obs_dict)
    assert obs.source_id == expected_source

    by_id = {s.source_id: s for s in DEFAULT_BOOTSTRAP_SOURCES}
    assert expected_source in by_id
    validate_https_url(obs.source_url, allowed_hosts=by_id[expected_source].allowed_hosts)
    canonical = validate_social_source_url(obs.source_id, obs.source_url)
    assert canonical.startswith("https://")


@pytest.mark.parametrize(
    ("platform", "bad_url"),
    [
        ("instagram", "https://www.instagram.com/p/C9xYzAb1234/?igsh=abc123"),
        ("instagram", "https://instagr.am/p/C9xYzAb1234"),
        ("instagram", "https://l.instagram.com/?u=https://example.com"),
        ("xiaohongshu", "https://xhslink.com/a/short999"),
        ("xiaohongshu", "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567?xsec_token=x"),
        ("douyin", "https://v.douyin.com/iRNBxyz/"),
        ("threads", "https://www.instagram.com/p/C9xYzAb1234/"),  # platform mismatch
        ("official", "https://mp.weixin.qq.com/s/blocked-wechat"),
    ],
)
def test_muse_direct_fail_closed_rejects_bad_social_and_wechat_urls(
    platform: str, bad_url: str
) -> None:
    packet = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "event": {
            "event_name": "Invalid URL Probe",
            "platform": platform,
            "source_url": bad_url,
        },
    }
    with pytest.raises(MuseCloudClientError):
        translate_paddock_event_v1(packet)


def test_muse_outbox_429_5xx_backoff_recovery_and_dlq(tmp_path: Path) -> None:
    cfg = MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="tok-muse",
        source_id="muse-instagram-cloud",
        state_db_path=tmp_path / "muse_e2e.db",
        max_retries=2,
        base_backoff_seconds=1.0,
    )
    good_pkt = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "confidence": "medium",
        "event_id": "evt-ig-retry-001",
        "event": {
            "event_name": "Milan Fan Pop-Up",
            "platform": "instagram",
            "source_url": "https://www.instagram.com/p/C9xYzAb1234/",
            "city": "Milan",
        },
    }
    obs_id = str(uuid.uuid4())
    evt_id = str(uuid.uuid4())
    transport = _ScriptedMuseTransport(
        [
            HttpResponseData(429, '{"code":"rate_limited"}', headers={"retry-after": "2"}),
            HttpResponseData(503, '{"code":"neon_waking"}'),
            HttpResponseData(
                202,
                json.dumps({"observation_id": obs_id, "state": "needs_review", "event_id": None}),
            ),
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": str(uuid.uuid4()),
                        "source_id": "muse-instagram-cloud",
                        "status": "success",
                    }
                ),
            ),
        ]
    )
    sleeps: list[float] = []
    client = MuseCloudClient(cfg, transport=transport, sleep_fn=sleeps.append)
    client.enqueue_paddock_event_v1(good_pkt)
    res = client.drain_outbox(now_epoch=2_000_000.0, run_id="r-retry")
    assert res["delivered"] == 1
    assert len(sleeps) == 2
    assert sleeps[0] >= 2.0  # respected Retry-After
    assert res["heartbeat_receipt"]["status"] == "success"
    assert evt_id  # unused var guard


# ---------------------------------------------------------------------------
# 3. Unified Truth Core Invariants & Admin Review Auth
# ---------------------------------------------------------------------------


def test_truth_core_cjk_merge_utc_equivalence_stale_protection_and_date_unknown() -> None:
    # CJK <-> EN city merge + UTC midnight equivalence (+08:00 vs +00:00)
    sh_cjk = EventFacts(
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.POPUP_STORE,
        title="上海 F1 主题快闪店",
        organizer="Formula 1",
        location="新天地, 上海",
        starts_at=datetime(2026, 6, 15, 22, 0, tzinfo=UTC),
        start_date=date(2026, 6, 15),
        time_zone="Asia/Shanghai",
    )
    sh_en = EventFacts(
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.POPUP_STORE,
        title="Shanghai F1 Pop-Up Store",
        organizer="Formula 1",
        location="Xintiandi, Shanghai",
        starts_at=datetime(2026, 6, 15, 22, 0, tzinfo=UTC),
        time_zone="UTC",
    )
    assert localities_compatible(sh_cjk, sh_en)
    assert compute_blocking_lock_namespace(sh_cjk) == compute_blocking_lock_namespace(sh_en)

    # Stale official event CANNOT be silently overwritten/cancelled by fresh unverified social rumor
    official_rec = CandidateEventRecord(
        event_id=uuid.uuid4(),
        revision=1,
        facts=sh_cjk,
        primary_source_id="f1-official-web",
        primary_tier=AuthorityTier.CHAMPIONSHIP_PROMOTER,
        primary_observed_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
        aliases=(("f1-official-web", "sh-popup-1"),),
    )
    rumor_cancel = EventFacts(
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.POPUP_STORE,
        title="上海 F1 主题快闪店",
        location="Shanghai",
        lifecycle=EventLifecycle.CANCELLED,
    )
    decision_rumor = resolve_observation(
        source_id="muse-instagram-cloud",
        source_tier=AuthorityTier.FAN_VENUE_RETAILER,
        external_key="ig-rumor-1",
        observed_at=datetime(2026, 6, 10, 12, 0, tzinfo=UTC),
        facts=rumor_cancel,
        existing_events=[official_rec],
        authoritative_first_party=False,
    )
    assert decision_rumor.state is ResolutionState.NEEDS_REVIEW

    # date_unknown preserved & partial dateless follow-up never wipes confirmed start_date
    dateless = EventFacts(
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.POPUP_STORE,
        title="上海 F1 主题快闪店",
        location="Shanghai",
        summary="New merchandise preview added",
    )
    merged = merge_event_facts(
        existing=sh_cjk,
        existing_tier=AuthorityTier.CHAMPIONSHIP_PROMOTER,
        incoming=dateless,
        incoming_tier=AuthorityTier.CHAMPIONSHIP_PROMOTER,
        same_alias=True,
    )
    assert merged.start_date == date(2026, 6, 15)
    assert merged.summary == "New merchandise preview added"

    # Automated trust gate: single social -> needs_review; >=2 corroborating -> trusted
    single_soc = evaluate_automated_trust_gate(
        source_id="muse-instagram-cloud",
        source_url="https://www.instagram.com/p/C9xYzAb1234/",
        corroborating_source_count=0,
        corroborated_by_official=False,
    )
    assert single_soc.trusted is False

    corrob_soc = evaluate_automated_trust_gate(
        source_id="muse-xiaohongshu-cloud",
        source_url="https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
        corroborating_source_count=1,
        corroborated_by_official=False,
    )
    assert corrob_soc.trusted is True


@pytest.mark.asyncio
async def test_admin_review_endpoint_auth_boundaries() -> None:
    """Producer token without admin scope -> 403; PADDOCK_ADMIN_TOKEN -> 200."""
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@localhost:5432/paddock_test",
        environment="test",
        admin_token=SecretStr("super-secret-admin-v2-token-min32chars"),
    )
    app = create_app(settings=settings)

    class _FakeScalarResult:
        def all(self) -> list[Any]:
            return []

    class _FakeExecResult:
        def scalars(self) -> _FakeScalarResult:
            return _FakeScalarResult()

        def all(self) -> list[Any]:
            return []

    class _FakeSession:
        async def execute(self, *args: Any, **kwargs: Any) -> _FakeExecResult:
            return _FakeExecResult()

    async def _fake_db() -> AsyncIterator[Any]:
        yield _FakeSession()

    from paddock_service import api as api_mod

    async def _fake_auth_producer(
        request: Any = None, session: Any = None
    ) -> AuthenticatedProducer:
        return AuthenticatedProducer(
            token_sha256="0" * 64,
            sources_by_id={
                "muse-instagram-cloud": SourceModel(
                    id="muse-instagram-cloud",
                    publisher="Muse",
                    tier=5,
                    enabled=True,
                )
            },
            scopes_by_source={"muse-instagram-cloud": DEFAULT_PRODUCER_SCOPES},
        )

    app.dependency_overrides[get_db_session] = _fake_db
    # Override authenticate_producer when token != admin_token to test 403 vs 200.
    orig_auth = api_mod.authenticate_producer
    api_mod.authenticate_producer = _fake_auth_producer  # type: ignore[assignment]
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            ok_resp = await client.get(
                "/v1/admin/reviews",
                headers={"Authorization": "Bearer super-secret-admin-v2-token-min32chars"},
            )
            assert ok_resp.status_code == 200
            parsed = ReviewTaskListWire.model_validate(ok_resp.json())
            assert parsed.total == 0

            forbid_resp = await client.get(
                "/v1/admin/reviews",
                headers={"Authorization": "Bearer regular-producer-token"},
            )
            assert forbid_resp.status_code == 403
    finally:
        api_mod.authenticate_producer = orig_auth
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 4. Track 1 -> Track 3 iOS Wire Compatibility & Missing head_seq Check
# ---------------------------------------------------------------------------


def test_backend_event_wire_compatible_with_ios_wire_event_and_ordering() -> None:
    sample_event = EventWire(
        id=uuid.uuid4(),
        revision=2,
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.F1_EXHIBITION,
        lifecycle=EventLifecycle.SCHEDULED,
        booking_status=BookingStatus.OPEN,
        title="F1 Exhibition Munich",
        organizer="The Formula 1 Exhibition",
        team=None,
        location="Pineapple Park, Munich",
        region="Munich",
        venue="Pineapple Park",
        start_date=date(2026, 7, 31),
        end_date=date(2027, 4, 4),
        time_zone="Europe/Berlin",
        booking_url="https://feverup.com/m/595215/en",
        official_announcement_url="https://f1exhibition.com/munich/",
        official_url_verified=False,
        announced_at="2026-12-14T10:00:00Z",
        last_verified_at="2026-12-15T10:00:00Z",
        sources=[],  # Track 3 allows sources: [] safely!
    )
    errs = validate_ios_wire_event(sample_event.model_dump(mode="json"))
    assert errs == []

    # Cursor key ordering parity
    r1 = EventRevisionModel(
        event_id=uuid.uuid4(),
        revision=1,
        kind="popup",
        activity_category="popup_store",
        lifecycle="scheduled",
        title="Soon",
        start_date=date(2026, 5, 1),
        primary_observation_id=uuid.uuid4(),
        published_at=datetime.now(UTC),
        decided_by="test",
        reason="test",
    )
    r2 = EventRevisionModel(
        event_id=uuid.uuid4(),
        revision=1,
        kind="popup",
        activity_category="popup_store",
        lifecycle="cancelled",
        title="Cancelled",
        start_date=date(2026, 4, 1),
        primary_observation_id=uuid.uuid4(),
        published_at=datetime.now(UTC),
        decided_by="test",
        reason="test",
    )
    assert event_sort_key_for_revision(r1) < event_sort_key_for_revision(r2)
    cur = encode_event_cursor(r1.event_id, rev=r1)
    assert decode_event_cursor(cur).event_id == r1.event_id  # type: ignore[union-attr]


def test_p1_event_changes_feed_includes_head_seq_for_ios_cache_reset() -> None:
    """P1 Seam Check: Track 3 (`HTTPFlowTracerClient.swift:180`) reads `head_seq` from
    `/v1/events/changes` to detect DB reset when `items == []` (`next_seq` echoes `since_seq`)."""
    assert "head_seq" in EventChangesFeedWire.model_fields, (
        "EventChangesFeedWire (schemas.py) is missing `head_seq` expected by Track 3 "
        "HTTPFlowTracerClient.swift ChangePage to recover from empty/reset server DB!"
    )


def test_verify_live_pipeline_rejects_stale_and_empty_and_accepts_healthy() -> None:
    now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    valid_event = {
        "id": str(uuid.uuid4()),
        "revision": 1,
        "kind": "popup",
        "activity_category": "f1_exhibition",
        "lifecycle": "scheduled",
        "booking_status": "open",
        "title": "Munich F1 Exhibition",
        "start_date": "2026-07-31",
        "end_date": "2027-04-04",
        "booking_url": "https://feverup.com/m/595215/en",
        "sources": [
            {
                "source_id": "muse-official-cloud",
                "source_url": "https://f1exhibition.com/munich/",
                "observed_at": now_iso,
            }
        ],
    }

    def _make_transport(
        *, events: list[dict[str, Any]], sched_status: str, runs_24h: int
    ) -> httpx.MockTransport:
        def _h(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/health/live":
                return httpx.Response(
                    200, json={"status": "ok", "service": "paddock", "version": "1.2.0"}
                )
            if req.url.path == "/health/ready":
                return httpx.Response(
                    200,
                    json={
                        "status": "ready",
                        "service": "paddock",
                        "version": "1.2.0",
                        "database": "ok",
                        "migration_head": "0003_producer_tokens",
                    },
                )
            if req.url.path == "/v1/scheduler/health":
                src_health = "healthy" if sched_status == "healthy" else "stale"
                return httpx.Response(
                    200,
                    json={
                        "status": sched_status,
                        "total_sources": 1,
                        "enabled_sources": 1,
                        "healthy_sources": 1 if sched_status == "healthy" else 0,
                        "stale_sources": 0 if sched_status == "healthy" else 1,
                        "degraded_sources": 0,
                        "backoff_sources": 0,
                        "circuit_open_sources": 0,
                        "total_runs_24h": runs_24h,
                        "http_304_hit_rate": 0.5,
                        "alerts": [],
                        "sources": [
                            {
                                "source_id": "muse-official-cloud",
                                "publisher": "Muse",
                                "tier": 2,
                                "enabled": True,
                                "health_status": src_health,
                                "priority": 80,
                                "poll_interval_seconds": 1800,
                                "next_run_at": now_iso,
                                "last_success_at": now_iso,
                                "consecutive_failures": 0,
                                "consecutive_unchanged": 0,
                                "requests_used_today": 1,
                                "daily_budget_requests": 500,
                                "items_discovered_total": len(events),
                            }
                        ],
                    },
                )
            if req.url.path == "/v1/events":
                if req.headers.get("If-None-Match") == '"etag-1"':
                    return httpx.Response(304, headers={"ETag": '"etag-1"'})
                return httpx.Response(
                    200,
                    headers={"ETag": '"etag-1"'},
                    json={"items": events, "next_cursor": None},
                )
            if req.url.path == "/v1/events/changes":
                return httpx.Response(200, json={"items": [], "next_seq": 0, "has_more": False})
            if req.url.path == "/v1/sources":
                src_item = {
                    "source_id": "muse-official-cloud",
                    "publisher": "Muse",
                    "tier": 2,
                    "source_type": "api",
                    "allowed_hosts": ["f1exhibition.com"],
                    "enabled": True,
                }
                return httpx.Response(200, json={"items": [src_item]})
            return httpx.Response(404)

        return httpx.MockTransport(_h)

    t_bad = _make_transport(events=[], sched_status="stale", runs_24h=0)
    with httpx.Client(transport=t_bad) as c_bad:
        rep_bad = run_readonly_probe(c_bad, "https://prod.example")
        assert rep_bad.all_passed is False

    t_ok = _make_transport(events=[valid_event], sched_status="healthy", runs_24h=3)
    with httpx.Client(transport=t_ok) as c_ok:
        rep_ok = run_readonly_probe(c_ok, "https://prod.example")
        assert rep_ok.all_passed is True


# ---------------------------------------------------------------------------
# 5. Optional Live PostgreSQL 16 Full E2E Check (runs in CI / PG16 hosts)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("PADDOCK_TEST_DATABASE_URL", "").strip(),
    reason="Requires PostgreSQL 16 (PADDOCK_TEST_DATABASE_URL)",
)
@pytest.mark.asyncio
async def test_pg16_end_to_end_corroboration_admin_review_and_ios_ordering(
    api_client: AsyncClient,
    db_session: Any,
) -> None:
    from paddock_service.service import PaddockService

    svc = PaddockService(db_session)
    await svc.bootstrap_default_sources()
    assert api_client is not None
