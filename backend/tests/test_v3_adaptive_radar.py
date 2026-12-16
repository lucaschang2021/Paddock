"""Tests for Paddock v3 Adaptive Polling Scheduler, Change Tracker, Platform Probe & Radar Integration."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from acquirers.discovery.adaptive_scheduler import (  # noqa: E402
    FAST_MAX_SECONDS,
    FAST_MIN_SECONDS,
    NORMAL_DEFAULT_SECONDS,
    SLOW_MIN_SECONDS,
    AdaptiveScheduler,
)
from acquirers.discovery.change_tracker import (  # noqa: E402
    ChangeTracker,
    TrackedEventState,
)
from acquirers.discovery.non_race_filter import NonRacePrecisionFilter  # noqa: E402
from acquirers.discovery.platform_access_probe import (  # noqa: E402
    ProbeTarget,
    classify_probe_response,
    render_access_matrix_markdown,
    run_live_platform_probe,
)
from acquirers.discovery.web_search_discovery import (  # noqa: E402
    build_global_search_queries,
    build_google_news_rss_url,
)
from scripts.live_radar_cycle import (  # noqa: E402
    OfficialEventPageSpec,
    extract_f1_drivers,
    infer_booking_status,
    poll_official_event_pages,
    run_live_radar_cycle,
)


# ---------------------------------------------------------------------------
# 1. Adaptive SQLite Scheduler & HTTP 429 Host-Level Circuit Breaker
# ---------------------------------------------------------------------------
def test_adaptive_scheduler_tiers_and_429_host_circuit_breaker(tmp_path: Path) -> None:
    db = tmp_path / "scheduler.sqlite"
    t0 = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)

    with AdaptiveScheduler(db) as sched:
        # First poll is always due
        assert sched.is_source_due("f1arcade-london", host="www.f1arcade.com", now=t0) == (True, "first_poll")

        # High-yield + imminent booking + race-weekend boost -> FAST tier (5 min)
        d_fast = sched.record_poll_result(
            "f1arcade-london",
            host="www.f1arcade.com",
            status="success",
            events_found=2,
            imminent_booking=True,
            race_weekend_boost=True,
            now=t0,
        )
        assert d_fast.tier == "fast"
        assert d_fast.interval_seconds == FAST_MIN_SECONDS
        assert sched.is_source_due("f1arcade-london", host="www.f1arcade.com", now=t0 + timedelta(minutes=3)) == (
            False,
            "not_due_yet",
        )
        assert sched.is_source_due("f1arcade-london", host="www.f1arcade.com", now=t0 + timedelta(minutes=6))[0]

        # Changing event without race boost -> FAST (10-15 min)
        d_chg = sched.record_poll_result(
            "formula1-official-latest",
            host="www.formula1.com",
            status="success",
            events_found=1,
            changed_events=1,
            now=t0,
        )
        assert d_chg.tier == "fast"
        assert FAST_MIN_SECONDS <= d_chg.interval_seconds <= FAST_MAX_SECONDS

        # Active source with 1 empty poll -> NORMAL (30 min)
        d_norm = sched.record_poll_result(
            "haas-news",
            host="www.haasf1team.com",
            status="not_modified",
            events_found=0,
            now=t0,
        )
        assert d_norm.tier == "normal"
        assert d_norm.interval_seconds == NORMAL_DEFAULT_SECONDS

        # Persistently quiet source (4+ empty polls) -> SLOW (6h+)
        for i in range(4):
            d_slow = sched.record_poll_result(
                "quiet-museum",
                host="museum.example.com",
                status="not_modified",
                events_found=0,
                now=t0 + timedelta(hours=i),
            )
        assert d_slow.tier == "slow"
        assert d_slow.interval_seconds >= SLOW_MIN_SECONDS

        # HTTP 429 Immediate Stop + Retry-After + Host-Level Cooldown blocks sibling source!
        d_429 = sched.record_rate_limit_429(
            "f1arcade-london",
            host="www.f1arcade.com",
            retry_after_seconds=1800,
            now=t0,
        )
        assert d_429.interval_seconds >= 1800
        assert sched.is_host_rate_limited("www.f1arcade.com", now=t0 + timedelta(minutes=10))
        # Sibling source on the SAME host is immediately paused
        assert sched.is_source_due("f1arcade-boston", host="www.f1arcade.com", now=t0 + timedelta(minutes=10)) == (
            False,
            "host_rate_limited_429",
        )
        # Second consecutive 429 doubles exponential backoff
        d_429_2 = sched.record_rate_limit_429(
            "f1arcade-london",
            host="www.f1arcade.com",
            retry_after_seconds=None,
            now=t0 + timedelta(minutes=31),
        )
        assert d_429_2.interval_seconds >= 1800

        # Successful recovery clears host-level 429 block
        sched.record_poll_result(
            "f1arcade-london",
            host="www.f1arcade.com",
            status="success",
            events_found=1,
            imminent_booking=True,
            now=t0 + timedelta(hours=2),
        )
        assert not sched.is_host_rate_limited("www.f1arcade.com", now=t0 + timedelta(hours=2))
        snap = sched.snapshot_summary()
        assert snap["tracked_sources"] == 4
        assert snap["active_host_429_blocks"] == 0


# ---------------------------------------------------------------------------
# 2. Continuous Change-Tracking Diff Engine (Revision Preservation, Zero Dupes)
# ---------------------------------------------------------------------------
def test_change_tracker_preserves_external_key_and_skips_noops(tmp_path: Path) -> None:
    db = tmp_path / "changes.sqlite"
    url = "https://www.formula1.com/en/latest/article/williams-2027-launch.abc"

    with ChangeTracker(db) as tracker:
        s1 = TrackedEventState(
            start_date="2027-02-08",
            venue="Waterloo",
            city="London",
            booking_status="open",
            booking_url="https://williamsf1.com/tickets",
            drivers=("Alex Albon",),
            lifecycle="scheduled",
        )
        d1 = tracker.evaluate_event(
            canonical_key=url,
            default_external_key="radar-2027-williams-launch-aaa111",
            source_url=url,
            title="Williams 2027 Season Launch",
            state=s1,
        )
        assert d1.action == "new"
        assert d1.should_submit is True
        assert d1.revision_number == 1
        assert d1.external_key == "radar-2027-williams-launch-aaa111"

        # Identical state -> unchanged (skip no-op re-submission!)
        d2 = tracker.evaluate_event(
            canonical_key=url,
            default_external_key="radar-2027-williams-launch-DIFFERENT",
            source_url=url,
            title="Williams 2027 Season Launch",
            state=s1,
        )
        assert d2.action == "unchanged"
        assert d2.should_submit is False
        assert d2.external_key == "radar-2027-williams-launch-aaa111"

        # Meaningful change: booking_status -> sold_out, driver added, venue updated
        s2 = TrackedEventState(
            start_date="2027-02-09",
            venue="26 Leake Street, Waterloo",
            city="London",
            booking_status="sold_out",
            booking_url="https://williamsf1.com/tickets",
            drivers=("Carlos Sainz", "Alex Albon"),
            lifecycle="scheduled",
        )
        d3 = tracker.evaluate_event(
            canonical_key=url,
            default_external_key="radar-2027-williams-launch-SHOULD-BE-IGNORED",
            source_url=url,
            title="Williams 2027 Season Launch (Updated)",
            state=s2,
        )
        assert d3.action == "revision"
        assert d3.should_submit is True
        assert d3.revision_number == 2
        assert d3.external_key == "radar-2027-williams-launch-aaa111"  # stable key preserved!
        assert set(d3.changed_fields) == {"start_date", "venue", "booking_status", "drivers"}
        assert d3.diff["booking_status"] == {"before": "open", "after": "sold_out"}

        # Cancellation revision
        s3 = TrackedEventState(
            start_date="2027-02-09",
            venue="26 Leake Street, Waterloo",
            city="London",
            booking_status="closed",
            booking_url=None,
            drivers=("Alex Albon", "Carlos Sainz"),
            lifecycle="cancelled",
        )
        d4 = tracker.evaluate_event(
            canonical_key=url,
            default_external_key="radar-new",
            source_url=url,
            title="Williams 2027 Season Launch (Cancelled)",
            state=s3,
        )
        assert d4.action == "revision"
        assert d4.revision_number == 3
        assert d4.external_key == "radar-2027-williams-launch-aaa111"
        assert "lifecycle" in d4.changed_fields
        assert tracker.snapshot_summary() == {"tracked_events": 1, "events_with_revisions": 1}


# ---------------------------------------------------------------------------
# 3. Platform Access Probe Classification & Markdown Renderer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_platform_access_probe_classifies_all_modes_honestly() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/robots.txt"):
            if "instagram.com" in url:
                return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if "instagram.com" in url:
            return httpx.Response(
                200,
                text='<html><head><meta property="og:title" content="F1 Instagram"/></head></html>',
            )
        if "douyin.com" in url:
            return httpx.Response(200, text="<html><body><script>window._ac_signature=1;</script></body></html>")
        if "f1exhibition.com" in url:
            return httpx.Response(403, text="Forbidden")
        if "f1arcade.com" in url:
            return httpx.Response(
                200,
                text=(
                    '<html><head><title>F1 Arcade London</title>'
                    '<meta property="og:title" content="F1 Arcade London"/>'
                    '<script type="application/ld+json">{"@type":"EntertainmentBusiness"}</script>'
                    "</head></html>"
                ),
            )
        if "news.google.com" in url:
            return httpx.Response(
                200,
                text="<rss><channel><item><title>F1 Milan Fan Fest</title></item></channel></rss>",
            )
        return httpx.Response(404)

    targets = (
        ProbeTarget("instagram", "IG", "https://www.instagram.com/f1/"),
        ProbeTarget("douyin", "Douyin", "https://www.douyin.com/"),
        ProbeTarget("official_f1", "F1 Exhibition", "https://f1exhibition.com/"),
        ProbeTarget("official_f1", "F1 Arcade", "https://www.f1arcade.com/uk/london"),
        ProbeTarget("multilingual_rss", "RSS", "https://news.google.com/rss/search?q=F1", kind="rss"),
    )
    outcomes = await run_live_platform_probe(targets, transport=httpx.MockTransport(handler))
    by_name = {o.name: o for o in outcomes}
    assert by_name["IG"].access_mode == "login_wall"
    assert by_name["IG"].robots_allowed is False
    assert by_name["Douyin"].access_mode == "waf_or_bot_blocked"
    assert by_name["Douyin"].failure_code == "js_antibot_shell"
    assert by_name["F1 Exhibition"].access_mode == "waf_or_bot_blocked"
    assert by_name["F1 Arcade"].access_mode == "open_http_ok"
    assert by_name["F1 Arcade"].has_json_ld is True
    assert by_name["RSS"].access_mode == "rss_ok"
    assert by_name["RSS"].rss_items_count == 1

    md = render_access_matrix_markdown(outcomes)
    assert "# Paddock Live Platform Access Matrix" in md
    assert "js_antibot_shell" in md

    # Direct unit test of classify_probe_response for login redirect
    mode, code, *_ = classify_probe_response(
        target=ProbeTarget("xiaohongshu", "XHS", "https://www.xiaohongshu.com/explore"),
        status=200,
        final_url="https://www.xiaohongshu.com/login",
        body="<html></html>",
        content_type="text/html",
        robots_allowed=False,
        error_name=None,
    )
    assert mode == "login_wall"
    assert code == "login_redirect"


# ---------------------------------------------------------------------------
# 4. Multilingual RSS + Driver/Booking Extraction + End-to-End Radar Integration
# ---------------------------------------------------------------------------
def test_multilingual_queries_driver_and_booking_extractors() -> None:
    queries = build_global_search_queries()
    regions = {q.region for q in queries}
    assert {"global", "zh", "jp", "it", "de", "es"}.issubset(regions)
    assert "hl=ja&gl=JP" in build_google_news_rss_url("F1 展示", region="jp")
    assert "hl=it&gl=IT" in build_google_news_rss_url("Formula 1 mostra", region="it")
    assert "hl=de&gl=DE" in build_google_news_rss_url("Formel 1 Ausstellung", region="de")
    assert "hl=es&gl=ES" in build_google_news_rss_url("Formula 1 exposicion", region="es")

    flt = NonRacePrecisionFilter()
    assert flt.evaluate_stage1("Formel 1 Ausstellung kommt nach München", "Offizielle F1 Ausstellung").accepted
    assert flt.evaluate_stage1("F1展示 ポップアップ 東京開催", "東京でF1展示イベント").accepted

    assert extract_f1_drivers("Alex Albon and Carlos Sainz unveil FW50 in London") == (
        "Alex Albon",
        "Carlos Sainz",
    )
    assert infer_booking_status("Tickets are sold out for Saturday", "https://f1arcade.com/book") == "sold_out"
    assert infer_booking_status("Join the waitlist now", None) == "waitlist"
    assert infer_booking_status("Book your simulator", "https://f1arcade.com/book") == "open"


@pytest.mark.asyncio
async def test_radar_cycle_change_tracking_revisions_and_honest_acquisition_failure(
    tmp_path: Path,
) -> None:
    """Prove 3-pass cycle: new -> unchanged skip (not_modified) -> revision (same external_key) + failed heartbeat on total acquisition failure."""
    state_db = tmp_path / "radar.sqlite"
    verified_empty = tmp_path / "empty-verified.json"
    verified_empty.write_text(json.dumps({"sources": []}), encoding="utf-8")

    page_spec = (
        OfficialEventPageSpec(
            source_id="formula1-w50-event",
            url="https://www.formula1.com/en/latest/article/williams-w50-live-london.xyz",
            publisher="Formula 1",
        ),
    )

    phase = {"step": 1}
    posted_obs: list[dict[str, Any]] = []
    posted_runs: list[dict[str, Any]] = []

    html_v1 = """<html><head>
      <meta property="og:title" content="Williams W50 Live Exhibition in London"/>
      <meta property="og:description" content="Official F1 exhibition at Waterloo with Alex Albon."/>
      <script type="application/ld+json">{
        "@type":"Event","name":"Williams W50 Live Exhibition",
        "startDate":"2027-02-11T10:00:00Z","endDate":"2027-02-28",
        "location":{"name":"26 Leake Street","address":{"addressLocality":"London","addressCountry":"GB"}},
        "offers":{"url":"https://www.formula1.com/tickets/w50"}
      }</script>
    </head><body><p>Alex Albon opens the F1 exhibition in London.</p></body></html>"""

    html_v2 = """<html><head>
      <meta property="og:title" content="Williams W50 Live Exhibition in London"/>
      <meta property="og:description" content="Tickets sold out for official F1 exhibition with Alex Albon and Carlos Sainz."/>
      <script type="application/ld+json">{
        "@type":"Event","name":"Williams W50 Live Exhibition",
        "startDate":"2027-02-12T10:00:00Z","endDate":"2027-02-28",
        "location":{"name":"26 Leake Street","address":{"addressLocality":"London","addressCountry":"GB"}},
        "offers":{"url":"https://www.formula1.com/tickets/w50"}
      }</script>
    </head><body><p>Tickets sold out! Alex Albon and Carlos Sainz appear in London.</p></body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/v1/observations":
            body = json.loads(request.content.decode("utf-8"))
            posted_obs.append(body)
            return httpx.Response(
                202,
                json={"observation_id": "obs-1", "state": "applied", "event_id": "ev-1"},
            )
        if request.method == "POST" and request.url.path == "/v1/producer-runs":
            body = json.loads(request.content.decode("utf-8"))
            posted_runs.append(body)
            return httpx.Response(202, json={"run_id": "run-1", "status": body["status"]})
        if request.method == "GET" and request.url.path == "/v1/events":
            return httpx.Response(200, json={"items": []})
        if "formula1.com" in str(request.url):
            if phase["step"] == 1:
                return httpx.Response(200, text=html_v1)
            if phase["step"] == 2:
                return httpx.Response(200, text=html_v1)
            if phase["step"] == 3:
                return httpx.Response(200, text=html_v2)
            return httpx.Response(429, headers={"Retry-After": "900"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)

    # Pass 1: New event submitted with drivers & starts_at
    r1 = await run_live_radar_cycle(
        dry_run=False,
        max_sources=0,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="tok",
        verified_sources_path=verified_empty,
        official_event_pages=page_spec,
        state_db=state_db,
        transport=transport,
    )
    assert len(posted_obs) == 1
    assert posted_obs[0]["facts"]["drivers"] == ["Alex Albon"]
    assert posted_obs[0]["facts"]["booking_status"] == "open"
    assert posted_obs[0]["facts"]["starts_at"] == "2027-02-11T10:00:00Z"
    assert r1["change_tracker"]["new_events"] == 1
    first_ext_key = posted_obs[0]["external_key"]

    # Force source due again in SQLite so Pass 2 polls immediately
    with AdaptiveScheduler(state_db) as s:
        s._conn.execute("UPDATE source_state SET next_due_at = '2020-01-01T00:00:00Z'")
        s._conn.commit()

    # Pass 2: Unchanged HTML -> skipped by ChangeTracker, emits healthy status="not_modified"!
    phase["step"] = 2
    r2 = await run_live_radar_cycle(
        dry_run=False,
        max_sources=0,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="tok",
        verified_sources_path=verified_empty,
        official_event_pages=page_spec,
        state_db=state_db,
        transport=transport,
    )
    assert len(posted_obs) == 1  # NO duplicate / no-op submission!
    assert r2["change_tracker"]["unchanged_skipped"] == 1
    assert posted_runs[-1]["status"] == "not_modified"
    assert posted_runs[-1]["unchanged_count"] == 1

    # Force due again for Pass 3 (meaningful change -> revision!)
    with AdaptiveScheduler(state_db) as s:
        s._conn.execute("UPDATE source_state SET next_due_at = '2020-01-01T00:00:00Z'")
        s._conn.commit()

    phase["step"] = 3
    r3 = await run_live_radar_cycle(
        dry_run=False,
        max_sources=0,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="tok",
        verified_sources_path=verified_empty,
        official_event_pages=page_spec,
        state_db=state_db,
        transport=transport,
    )
    assert len(posted_obs) == 2
    assert posted_obs[1]["external_key"] == first_ext_key  # ZERO duplicate event creation!
    assert posted_obs[1]["facts"]["booking_status"] == "sold_out"
    assert posted_obs[1]["facts"]["start_date"] == "2027-02-12"
    assert sorted(posted_obs[1]["facts"]["drivers"]) == ["Alex Albon", "Carlos Sainz"]
    assert r3["change_tracker"]["revisions"] == 1

    # Pass 4: Total acquisition failure (429) -> emits status="failed" + error_code (NEVER green not_modified!)
    with AdaptiveScheduler(state_db) as s:
        s._conn.execute("UPDATE source_state SET next_due_at = '2020-01-01T00:00:00Z'")
        s._conn.commit()

    phase["step"] = 4
    await run_live_radar_cycle(
        dry_run=False,
        max_sources=0,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="tok",
        verified_sources_path=verified_empty,
        official_event_pages=page_spec,
        state_db=state_db,
        transport=transport,
    )
    assert posted_runs[-1]["status"] == "failed"
    assert posted_runs[-1]["error_code"] == "all_official_sources_failed"

    # Confirm host 429 block is persisted in SQLite and skips sibling poll
    with AdaptiveScheduler(state_db) as s:
        assert s.is_host_rate_limited("www.formula1.com")
        _, sum_skip = await poll_official_event_pages(
            page_spec,
            http_state={},
            precision_filter=NonRacePrecisionFilter(),
            scheduler=s,
            transport=transport,
        )
        assert sum_skip.sources_skipped_adaptive == 1
