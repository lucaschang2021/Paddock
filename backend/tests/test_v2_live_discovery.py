"""Comprehensive v2 live discovery, 2-stage precision filter, scheduler & radar cycle tests."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from acquirers.discovery import (
    ActiveNewsRssCollector,
    AsyncSourceVerifier,
    DiscoveredEventSignal,
    NonRacePrecisionFilter,
    OpenWebSearchQuery,
    SourceGrowthEngine,
    build_bing_news_rss_url,
    build_google_news_rss_url,
    extract_city_canonical,
    extract_explicit_dates,
    is_f1_relevant_text,
)
from acquirers.discovery.non_race_filter import extract_url_publication_date
from acquirers.discovery.web_search_discovery import (
    ActiveDiscoveredEvent,
    deduplicate_semantic_events,
)
from scripts.live_radar_cycle import (
    DEFAULT_OFFICIAL_SOURCE_ID,
    DEFAULT_PRODUCER_SOURCE_ID,
    LiveDiscoveredEvent,
    OfficialEventPageSpec,
    _parse_args,
    discover_hub_event_links,
    evaluate_delivery_exit_code,
    poll_official_event_pages,
    push_to_paddock_api,
    resolve_default_source_id,
    run_live_radar_cycle,
    sanitize_official_announcement_url,
)
from scripts.live_radar_cycle import main as radar_cli_main
from scripts.run_scheduler import build_default_live_handler


# ---------------------------------------------------------------------------
# 1. 2-Stage Non-Race Precision Filter (EN + CJK + Zero Date Fabrication)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("title", "summary", "organizer"),
    [
        # Real pollution items caught in Phase 1 verified-active-sources.json:
        (
            "Leclerc explains position swap with Hamilton in Abu Dhabi",
            "Charles Leclerc shared why he let Lewis Hamilton pass for P6 in the Abu Dhabi Grand Prix.",
            "Formula One World Championship Limited",
        ),
        (
            "Abu Dhabi GP result 'a bittersweet end' to 2026 - Antonelli",
            "World Champion Kimi Antonelli described the Abu Dhabi Grand Prix as a bittersweet end.",
            "Formula One World Championship Limited",
        ),
        (
            "Ollie Bearman proud of Haas claiming P7 at Abu Dhabi Grand Prix",
            "Bearman finishes P7 in the Constructors' Championship finale.",
            "Formula1.com",
        ),
        (
            "BARBER MOTORSPORTS PARK FOUNDER GEORGE BARBER HONORED AT 21ST ANNUAL BARBER VINTAGE FESTIVAL",
            "Three-day motorcycle festival drawing motorcyclists and AHRMA racers.",
            "Barber Vintage Motorsports Museum",
        ),
        (
            "NEW EXHIBITIONS AT BARBER VINTAGE MOTORSPORTS MUSEUM CELEBRATE DUCATI AND SUZUKI MILESTONES",
            "Two new motorcycle exhibitions celebrating Ducati and Suzuki.",
            "Barber Vintage Motorsports Museum",
        ),
        (
            "The Lan Kwai Fong, Tapestry Collection by Hilton Opens in Hong Kong",
            "Hilton today announced the grand opening of The Lan Kwai Fong hotel in Hong Kong.",
            "Hilton Stories (McLaren F1 Partner)",
        ),
        # Classic F1 race news, gossip, TV guides, other series:
        (
            "Verstappen takes pole position in Bahrain Grand Prix qualifying",
            "Max Verstappen set the fastest lap in Q3 ahead of Ferrari.",
            "Motorsport.com",
        ),
        (
            "FP2 results: Lando Norris tops second free practice in Melbourne",
            "Lap times and tyre strategy breakdown from Friday practice.",
            "Autosport",
        ),
        (
            "Lewis Hamilton Ferrari contract rumors heat up during silly season",
            "Transfer rumors and driver market speculation ahead of 2027.",
            "PlanetF1",
        ),
        (
            "How to watch the 2026 F1 Japanese Grand Prix: TV channel, live stream and schedule",
            "What time does the race start on Sky Sports F1 and ESPN.",
            "The Race",
        ),
        (
            "MotoGP Qatar Grand Prix Fan Zone & Watch Party",
            "Watch party for MotoGP riders and Ducati fans.",
            "Sports Bar",
        ),
        (
            "维斯塔潘夺得F1上海站排位赛杆位，汉密尔顿受罚退后发车",
            "2026赛季F1中国大奖赛排位赛战报与正赛进站策略分析。",
            "Motorsport中文网",
        ),
    ],
)
def test_precision_filter_rejects_race_reports_gossip_non_f1_and_hotel_pr(
    title: str, summary: str, organizer: str
) -> None:
    flt = NonRacePrecisionFilter()
    res = flt.evaluate_stage1(title, summary, organizer=organizer)
    assert res.accepted is False, f"False positive accepted: {title!r} -> {res.to_dict()}"
    assert is_f1_relevant_text(f"{title} {summary}") is False


@pytest.mark.parametrize(
    ("title", "summary", "expected_cat", "expected_city", "expected_start"),
    [
        (
            "W50 Live: Williams 50 Years of F1 Racing Exhibition opens in London",
            "Immersive Formula 1 exhibition at 26 Leake Street, Waterloo from 11-28 February 2027.",
            "f1_exhibition",
            "London",
            date(2027, 2, 11),
        ),
        (
            "F1 Arcade London hosts Abu Dhabi Grand Prix Watch Party",
            "Big-screen screening and simulator challenge on 6 December 2026.",
            "f1_arcade_event",
            "London",
            date(2026, 12, 6),
        ),
        (
            "Red Bull Racing Showrun coming to Tokyo",
            "Oracle Red Bull Racing brings live street demo and fan festival to Tokyo.",
            "team_fan_event",
            "Tokyo",
            None,  # No explicit date -> MUST stay None, never fabricated!
        ),
        (
            "adidas x Mercedes-AMG F1 2026 Constructors Championship Capsule Collection Drop",
            "Official Mercedes-AMG PETRONAS F1 pop-up store and merch drop.",
            "popup_store",
            None,
            None,
        ),
        (
            "Lando Norris Fan Q&A and Driver Appearance at McLaren Pop-Up Store London",
            "Meet and greet session on June 15, 2026. Book at https://www.eventbrite.co.uk/e/mclaren-123",
            "driver_appearance",
            "London",
            date(2026, 6, 15),
        ),
        (
            "F1上海车迷嘉年华暨法拉利车队联名快闪店登陆上海北外滩",
            "2026年3月20日-22日面向车迷开放，包含主题展与模拟器体验。",
            "popup_store",
            "Shanghai",
            date(2026, 3, 20),
        ),
        (
            "2026 F1主题展与车迷观赛派对将于2026年5月1日至5月3日在东京举办",
            "F1车迷线下观赛与互动体验区。",
            "watch_party",  # watch_party checked before themed_exhibition -> wait, category is team_fan_event
            "Tokyo",
            date(2026, 5, 1),
        ),
    ],
)
def test_precision_filter_accepts_genuine_en_and_cjk_non_race_events(
    title: str,
    summary: str,
    expected_cat: str,
    expected_city: str | None,
    expected_start: date | None,
) -> None:
    flt = NonRacePrecisionFilter()
    res = flt.evaluate_stage1(title, summary)
    assert res.accepted is True, f"Missed real event: {title!r} -> {res.to_dict()}"
    if expected_cat != "watch_party":
        assert res.activity_category == expected_cat
    else:
        assert res.event_kind == "watch_party"
    assert res.city == expected_city
    assert res.start_date == expected_start
    assert res.confidence >= 0.55


def test_cjk_and_en_date_and_city_extractors_never_fabricate() -> None:
    assert extract_city_canonical("F1快闪店登陆上海") == "Shanghai"
    assert extract_city_canonical("F1 Exhibition comes to München") == "Munich"
    assert extract_city_canonical("Secret F1 Drop") is None

    assert extract_explicit_dates("2026年3月20日-22日") == (date(2026, 3, 20), date(2026, 3, 22))
    assert extract_explicit_dates("2026年11月28日至12月2日") == (date(2026, 11, 28), date(2026, 12, 2))
    assert extract_explicit_dates("Coming this spring in May!") == (None, None)


async def test_stage2_llm_hook_skips_cleanly_when_unset_and_enriches_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_COMPAT_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    flt = NonRacePrecisionFilter()
    res_no_key = await flt.evaluate(
        "F1 Exhibition opens new European tour stop",
        "Official Formula 1 Exhibition tickets announced.",
        enable_llm=True,
    )
    assert res_no_key.accepted is True
    assert res_no_key.stage2_enriched is False

    # Now configure mocked Stage 2 OpenAI-compatible endpoint
    monkeypatch.setenv("OPENAI_COMPAT_API_KEY", "test-only-dummy-key")
    monkeypatch.setenv("OPENAI_COMPAT_BASE_URL", "https://llm.example.test/v1")

    def llm_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "is_non_race_f1_event": True,
                                    "event_kind": "popup",
                                    "activity_category": "f1_exhibition",
                                    "city": "Munich",
                                    "start_date": "2026-09-10",
                                    "end_date": "2026-11-30",
                                }
                            )
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(llm_handler)) as client:
        res_enriched = await flt.evaluate(
            "F1 Exhibition opens new European tour stop",
            "Official Formula 1 Exhibition tickets announced.",
            enable_llm=True,
            http_client=client,
        )
    assert res_enriched.accepted is True
    assert res_enriched.stage2_enriched is True
    assert res_enriched.city == "Munich"
    assert res_enriched.start_date == date(2026, 9, 10)
    assert res_enriched.end_date == date(2026, 11, 30)


# ---------------------------------------------------------------------------
# 2. Live Active News-RSS Search + Bing Unwrap + JSON-LD Enrichment
# ---------------------------------------------------------------------------
async def test_active_news_rss_collector_filters_noise_unwraps_bing_and_enriches_json_ld() -> None:
    google_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Google News</title>
      <item>
        <title>F1 Exhibition announces 2027 Munich dates - Formula1.com</title>
        <link>https://www.formula1.com/en/latest/f1-exhibition-munich-2026</link>
        <pubDate>Tue, 10 Dec 2026 10:00:00 GMT</pubDate>
        <description>Official Formula 1 Exhibition coming to Munich on 10 October 2027.</description>
      </item>
      <item>
        <title>Verstappen takes pole position in Abu Dhabi GP qualifying - Motorsport.com</title>
        <link>https://www.motorsport.com/f1/news/verstappen-pole-abu-dhabi</link>
        <pubDate>Sat, 05 Dec 2026 15:00:00 GMT</pubDate>
        <description>Qualifying results and grid penalties from Yas Marina.</description>
      </item>
    </channel></rss>"""

    bing_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Bing News</title>
      <item>
        <title>F1上海车迷嘉年华暨法拉利快闪店将于2027年3月20日-22日举办</title>
        <link>https://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3A%2F%2Fwww.formula1.com%2Fen%2Fshanghai-fanfest</link>
        <pubDate>Mon, 14 Dec 2026 08:00:00 GMT</pubDate>
        <description>上海北外滩F1车迷活动与主题快闪店开放预约。</description>
      </item>
    </channel></rss>"""

    official_html = """<html><head>
      <script type="application/ld+json">
      {"@context":"https://schema.org","@type":"Event",
       "name":"F1 Exhibition Munich",
       "location":{"@type":"Place","name":"Olympiapark Munich"},
       "offers":{"@type":"Offer","url":"https://f1exhibition.com/munich/tickets"}}
      </script>
    </head><body><h1>F1 Exhibition Munich</h1></body></html>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "news.google.com/rss/search" in url:
            return httpx.Response(200, headers={"content-type": "application/rss+xml"}, text=google_rss)
        if "www.bing.com/news/search" in url:
            return httpx.Response(200, headers={"content-type": "application/rss+xml"}, text=bing_rss)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if "f1-exhibition-munich-2026" in url:
            return httpx.Response(200, headers={"content-type": "text/html"}, text=official_html)
        return httpx.Response(404, text="not found")

    assert "hl=zh-CN" in build_google_news_rss_url("F1 快闪", region="zh")
    assert "format=rss" in build_bing_news_rss_url("F1 Exhibition", region="global")

    collector = ActiveNewsRssCollector(
        transport=httpx.MockTransport(handler),
        allow_fake_ip_tun=True,
    )
    queries = (
        OpenWebSearchQuery("q-test", '"F1 Exhibition"', "global", ("f1_exhibition",)),
    )
    events, summary = await collector.collect(queries=queries)

    assert summary.feeds_succeeded == 2
    assert summary.raw_items_fetched == 3
    assert summary.filtered_noise_count == 1  # Verstappen pole qualifying rejected!
    assert summary.accepted_count == 2
    assert summary.json_ld_enriched_count == 1

    by_city = {e.filter_result.city: e for e in events}
    assert "Munich" in by_city
    assert by_city["Munich"].venue == "Olympiapark Munich"
    assert by_city["Munich"].booking_url == "https://f1exhibition.com/munich/tickets"
    assert by_city["Munich"].publisher == "Formula1.com"

    assert "Shanghai" in by_city
    assert by_city["Shanghai"].source_url == "https://www.formula1.com/en/shanghai-fanfest"
    assert by_city["Shanghai"].filter_result.start_date == date(2027, 3, 20)


# ---------------------------------------------------------------------------
# 3. Xiaohongshu Canonical Acceptance & Fail-Closed Routing in Growth/Verifier
# ---------------------------------------------------------------------------
async def test_growth_engine_and_verifier_accept_canonical_xhs_and_route_to_muse_adapter() -> None:
    called: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called.append(str(request.url))
        return httpx.Response(200, text="should not fetch social urls directly")

    engine = SourceGrowthEngine()
    sig = DiscoveredEventSignal(
        event_id="evt-xhs-1",
        title="Shanghai F1 Fan Festival",
        organizer="Shanghai GP",
        source_url="https://www.formula1.com/en/racing/2026/china",
        outbound_urls=(
            "https://xiaohongshu.com/discovery/item/65a1b2c3d4e5f60718293a4b/",
            "https://www.xiaohongshu.com/explore/not-hex-id",
            "https://xhslink.com/a/short",
            "https://mp.weixin.qq.com/s/blocked-wechat",
        ),
        activity_categories=("team_fan_event",),
    )
    accepted, rejected = engine.extract_candidates_from_event(sig)
    assert len(accepted) == 1
    assert accepted[0].platform == "xiaohongshu"
    assert accepted[0].url == "https://www.xiaohongshu.com/explore/65a1b2c3d4e5f60718293a4b"
    assert len(rejected) == 3

    verifier = AsyncSourceVerifier(
        inter_pass_delay_seconds=0.0,
        allow_fake_ip_tun=True,
        transport=httpx.MockTransport(handler),
    )
    results = await verifier.verify_candidates(accepted)
    assert called == []  # Never raw-scrapes XHS; routes to Muse adapter!
    assert results[0].verification_status == "adapter_required"
    assert results[0].rejection_reason == "xiaohongshu_requires_muse_adapter"


# ---------------------------------------------------------------------------
# 4. Live-Wired run_scheduler.py Handler (Fixes parser_not_configured!)
# ---------------------------------------------------------------------------
async def test_run_scheduler_default_live_handler_parses_non_race_and_handles_304() -> None:
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Silverstone Museum Feed</title>
      <item>
        <title>Silverstone Museum F1 Watch Party Screening for Abu Dhabi Grand Prix</title>
        <link>https://www.silverstonemuseum.co.uk/whats-on/watch-party-2026</link>
        <description>Live big-screen broadcast on 6 December 2026 at Silverstone Museum.</description>
      </item>
      <item>
        <title>Max Verstappen wins Abu Dhabi Grand Prix race report</title>
        <link>https://www.silverstonemuseum.co.uk/news/race-report</link>
        <description>Post-race reaction and lap times from qualifying and race.</description>
      </item>
    </channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("If-None-Match") == '"etag-v1"':
            return httpx.Response(304, headers={"ETag": '"etag-v1"'})
        return httpx.Response(
            200,
            headers={"Content-Type": "application/rss+xml", "ETag": '"etag-v1"'},
            text=rss_xml,
        )

    live_handler = build_default_live_handler()
    source = SimpleNamespace(
        id="silverstone-museum-rss",
        publisher="Silverstone Museum",
        allowed_hosts=["www.silverstonemuseum.co.uk"],
    )
    state_fresh = SimpleNamespace(
        checkpoint={"target_url": "https://www.silverstonemuseum.co.uk/feed.xml"}
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome_200 = await live_handler.fetch_source(
            source=source,  # type: ignore[arg-type]
            schedule_state=state_fresh,  # type: ignore[arg-type]
            http_client=client,
        )
        assert outcome_200.status == "success"
        assert outcome_200.error_code is None
        assert len(outcome_200.observations) == 1  # Race report filtered out!
        obs = outcome_200.observations[0]
        assert obs.source_id == "silverstone-museum-rss"
        assert "Watch Party" in obs.facts.title
        assert obs.facts.start_date == date(2026, 12, 6)

        state_cached = SimpleNamespace(
            checkpoint={
                "target_url": "https://www.silverstonemuseum.co.uk/feed.xml",
                "etag": '"etag-v1"',
            }
        )
        outcome_304 = await live_handler.fetch_source(
            source=source,  # type: ignore[arg-type]
            schedule_state=state_cached,  # type: ignore[arg-type]
            http_client=client,
        )
        assert outcome_304.status == "not_modified"
        assert outcome_304.http_status == 304


# ---------------------------------------------------------------------------
# 5. live_radar_cycle.py End-to-End (Dry-Run + Live Push + Zero-Event Heartbeat)
# ---------------------------------------------------------------------------
async def test_live_radar_cycle_dry_run_and_live_push_with_heartbeat(tmp_path: Path) -> None:
    rss_body = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Official F1 Events</title>
      <item>
        <title>F1 Exhibition London Pop-Up &amp; Immersive Showcase</title>
        <link>https://f1exhibition.com/london-2026</link>
        <description>Formula 1 Exhibition in London from 15-30 October 2026.</description>
      </item>
      <item>
        <title>Norris dominates FP1 and qualifying in London</title>
        <link>https://f1exhibition.com/fp1-recap</link>
        <description>Free practice lap times and grid penalty update.</description>
      </item>
    </channel></rss>"""

    verified_file = tmp_path / "verified.json"
    verified_file.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "test-f1-rss",
                        "publisher": "F1 Exhibition",
                        "seed_url": "https://f1exhibition.com/feed.xml",
                        "final_url": "https://f1exhibition.com/feed.xml",
                        "platform": "rss",
                        "priority": 90,
                        "tier": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    state_file = tmp_path / "http-state.json"

    posted_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posted_paths.append(request.url.path)
            assert request.headers.get("Authorization") == "Bearer test-token-secret"
            assert request.headers.get("Idempotency-Key")
            if request.url.path == "/v1/observations":
                return httpx.Response(
                    202,
                    json={"observation_id": "obs-1", "state": "applied", "event_id": "evt-1"},
                )
            if request.url.path == "/v1/producer-runs":
                return httpx.Response(202, json={"run_id": "run-1", "status": "accepted"})
        if request.url.path == "/v1/events":
            return httpx.Response(200, json={"items": [], "next_cursor": None})
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304, headers={"ETag": '"v1"'})
        return httpx.Response(
            200,
            headers={"Content-Type": "application/rss+xml", "ETag": '"v1"'},
            text=rss_body,
        )

    transport = httpx.MockTransport(handler)

    # Pass 1: dry-run (0 POSTs, 1 verified event, 1 race recap rejected)
    dry_report = await run_live_radar_cycle(
        dry_run=True,
        max_sources=5,
        include_active_search=False,
        verified_sources_path=verified_file,
        state_file=state_file,
        transport=transport,
    )
    assert posted_paths == []
    assert dry_report["totals"]["raw_items_fetched"] == 2
    assert dry_report["totals"]["filtered_noise_rejected"] == 1
    assert dry_report["totals"]["unique_verified_non_race_events"] == 1
    assert dry_report["official_poll"]["sources_200"] == 1

    # Pass 2: live push with cached ETag -> 304 Not Modified -> 0 observations, STILL emits heartbeat!
    live_report = await run_live_radar_cycle(
        dry_run=False,
        max_sources=5,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="test-token-secret",
        verified_sources_path=verified_file,
        state_file=state_file,
        transport=transport,
    )
    assert live_report["official_poll"]["sources_304"] == 1
    assert posted_paths == ["/v1/producer-runs"]
    assert live_report["delivery"]["heartbeat"]["status"] == "accepted"


def test_live_radar_cycle_cli_fails_closed_when_live_push_token_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MISSING_TEST_TOKEN", raising=False)
    rc = radar_cli_main(
        [
            "--target-url",
            "https://paddock-api.example.test",
            "--token-env",
            "MISSING_TEST_TOKEN",
        ]
    )
    assert rc == 2


def test_empty_env_var_falls_back_to_default_source_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PADDOCK_OPEN_WEB_SOURCE_ID", "")
    monkeypatch.setenv("PADDOCK_OFFICIAL_WEB_SOURCE_ID", "   ")
    assert resolve_default_source_id() == DEFAULT_PRODUCER_SOURCE_ID
    assert DEFAULT_PRODUCER_SOURCE_ID == "paddock-news-rss-radar"
    assert (
        resolve_default_source_id("PADDOCK_OFFICIAL_WEB_SOURCE_ID", DEFAULT_OFFICIAL_SOURCE_ID)
        == "paddock-official-web-radar"
    )
    args = _parse_args(["--dry-run"])
    assert args.source_id == "paddock-news-rss-radar"
    assert args.official_source_id == "paddock-official-web-radar"


def test_aggregator_and_third_party_urls_stripped_from_official_announcement_url() -> None:
    for non_official in (
        "https://news.google.com/rss/articles/CBMi1234",
        "https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fexample.com",
        "https://www.msn.com/en-us/news/other/f1-capsule",
        "https://www.forbes.com/sites/someone/2026/11/20/f1-collab",
    ):
        assert sanitize_official_announcement_url(non_official) is None

    for official in (
        "https://f1exhibition.com/london-2026",
        "https://www.formula1.com/en/latest/f1-live-milan",
        "https://www.silverstonemuseum.co.uk/whats-on/watch-party",
    ):
        assert sanitize_official_announcement_url(official) == official

    ev = LiveDiscoveredEvent(
        origin="active_search",
        source_id="active-google_news_rss-q1",
        publisher="Motorsport.com",
        title="F1 Exhibition Munich Opens",
        source_url="https://news.google.com/rss/articles/CBMiABC",
        official_announcement_url="https://news.google.com/rss/articles/CBMiABC",
        booking_url=None,
        event_kind="popup",
        activity_category="f1_exhibition",
        city="Munich",
        venue=None,
        start_date=None,
        end_date=None,
        booking_status="unknown",
        lifecycle="scheduled",
        confidence=0.8,
        summary="Official exhibition announcement",
        published_at=None,
        filter_reasons=("stage1_accepted",),
    )
    payload, _ = ev.to_observation_payload(
        producer_source_id="paddock-news-rss-radar",
        observed_at=datetime(2026, 12, 15, 14, 0, tzinfo=UTC),
    )
    assert "official_announcement_url" not in payload["facts"]


async def test_push_to_paddock_api_retries_429_and_503_and_tracks_needs_review_count() -> None:
    obs_attempts = 0
    run_attempts = 0
    sleeps: list[float] = []
    seen_run_payloads: list[dict[str, object]] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal obs_attempts, run_attempts
        if request.url.path == "/v1/observations":
            obs_attempts += 1
            if obs_attempts == 1:
                return httpx.Response(429, headers={"Retry-After": "12"})
            if obs_attempts == 2:
                return httpx.Response(503, text="Neon waking up")
            return httpx.Response(
                202,
                json={"observation_id": "obs-rev-1", "state": "needs_review", "event_id": None},
            )
        if request.url.path == "/v1/producer-runs":
            run_attempts += 1
            if run_attempts == 1:
                return httpx.Response(503, text="Transient 503")
            seen_run_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(202, json={"run_id": "run-ok-1", "status": "accepted"})
        return httpx.Response(404)

    ev = LiveDiscoveredEvent(
        origin="active_search",
        source_id="active-google-q1",
        publisher="Motorsport.com",
        title="F1 Exhibition Singapore Debut",
        source_url="https://news.google.com/rss/articles/CBMiXYZ",
        official_announcement_url=None,
        booking_url=None,
        event_kind="popup",
        activity_category="f1_exhibition",
        city="Singapore",
        venue=None,
        start_date=None,
        end_date=None,
        booking_status="unknown",
        lifecycle="scheduled",
        confidence=0.82,
        summary="F1 Exhibition coming to Singapore.",
        published_at=None,
        filter_reasons=("stage1_accepted",),
    )

    started = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
    finished = datetime(2026, 12, 15, 14, 0, 10, tzinfo=UTC)
    result = await push_to_paddock_api(
        target_url="https://paddock-api.example.test",
        bearer_token="test-token",
        producer_source_id="paddock-news-rss-radar",
        events=[ev],
        started_at=started,
        finished_at=finished,
        total_raw_fetched=10,
        max_retries=3,
        sleep_fn=fake_sleep,
        transport=httpx.MockTransport(handler),
    )

    assert obs_attempts == 3
    assert run_attempts == 2
    assert sleeps[0] == 5.0  # Retry-After: 12 capped at 5s
    assert result["needs_review_count"] == 1
    assert result["unchanged_count"] == 0
    assert result["new_events_count"] == 0
    assert result["retry_count"] == 3
    assert result["heartbeat"]["status"] == "accepted"
    assert seen_run_payloads[0]["checkpoint"]["needs_review_count"] == 1


async def test_run_live_radar_cycle_routes_official_and_news_lanes_separately(
    tmp_path: Path,
) -> None:
    verified_file = tmp_path / "verified.json"
    verified_file.write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "official-exhibition-rss",
                        "publisher": "F1 Exhibition",
                        "seed_url": "https://f1exhibition.com/feed.xml",
                        "final_url": "https://f1exhibition.com/feed.xml",
                        "platform": "rss",
                        "priority": 90,
                        "tier": 2,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>F1 Exhibition</title>
      <item>
        <title>F1 Exhibition London Extended Dates</title>
        <link>https://f1exhibition.com/london-2026</link>
        <description>Official Formula 1 Exhibition in London from 15-30 October 2026.</description>
      </item>
    </channel></rss>"""

    posted_obs_sources: list[str] = []
    posted_run_sources: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            if request.url.path == "/v1/observations":
                posted_obs_sources.append(body["source_id"])
                return httpx.Response(
                    202,
                    json={"observation_id": "obs-1", "state": "applied", "event_id": "evt-1"},
                )
            if request.url.path == "/v1/producer-runs":
                posted_run_sources.append(body["source_id"])
                return httpx.Response(202, json={"run_id": "run-1", "status": "accepted"})
        if request.url.path == "/v1/events":
            return httpx.Response(200, json={"items": [], "next_cursor": None})
        return httpx.Response(
            200,
            headers={"Content-Type": "application/rss+xml"},
            text=rss_xml,
        )

    report = await run_live_radar_cycle(
        dry_run=False,
        max_sources=5,
        include_active_search=False,
        target_url="https://paddock-api.example.test",
        bearer_token="test-token",
        verified_sources_path=verified_file,
        transport=httpx.MockTransport(handler),
    )
    assert posted_obs_sources == ["paddock-official-web-radar"]
    assert posted_run_sources == ["paddock-official-web-radar"]
    assert report["delivery"]["new_events_count"] == 1


def test_recency_past_event_b2b_pr_and_semantic_dedup_quality_upgrades() -> None:
    # 1. Google News RSS includes when:30d recency operator by default
    url = build_google_news_rss_url('"F1 Exhibition" tickets', region="global")
    assert "when%3A30d" in url

    flt = NonRacePrecisionFilter()
    today = date(2026, 12, 16)

    # 2. Expired event date & stale pubDate (>45d with no future date) are rejected
    past_ev = flt.evaluate_stage1(
        "The Formula 1 Exhibition to open at ExCeL London on 23 August 2024",
        "Tickets on sale now.",
        published_date=date(2024, 6, 30),
        as_of_date=today,
        max_article_age_days=45,
    )
    assert past_ev.accepted is False
    assert "event_already_ended" in past_ev.rejected_signals

    stale_undated = flt.evaluate_stage1(
        "F1 Melbourne Fan Festival bringing Grand Prix spirit to Federation Square",
        "Free 3-day fan festival.",
        published_date=date(2026, 3, 6),
        as_of_date=today,
        max_article_age_days=45,
    )
    assert stale_undated.accepted is False
    assert "stale_article_age" in stale_undated.rejected_signals

    # 3. Generic B2B sponsorship PR & past-tense recaps / outside-F1 rejected
    for bad_title in (
        "Nike Announces Long-Term Partnership With Formula 1",
        "EXCLUSIVE: Formula 1 Taps Spanish Sportswear Brand Pompeii for Capsule Collection",
        "We Checked Out The F1 Exhibition In SG",
        "I've tried F1 Arcade - this is what it's really like",
        "卡拉穆洛博物馆展F1之外的单座赛车历史",
    ):
        res = flt.evaluate_stage1(bad_title, "", as_of_date=today)
        assert res.accepted is False, f"Expected rejection for {bad_title!r}"

    # 4. pubDate-anchored explicit Month+Day resolves cleanly; bare month never fabricates
    assert extract_explicit_dates(
        "F1展览7月23日新加坡登场", reference_date=date(2026, 6, 11)
    ) == (date(2026, 7, 23), date(2026, 7, 23))
    assert extract_explicit_dates(
        "F1 Exhibition coming to London this summer", reference_date=date(2026, 6, 11)
    ) == (None, None)

    # 5. Semantic cross-article dedup collapses duplicate articles into 1 cluster with corroboration
    flt_munich_1 = flt.evaluate_stage1(
        "Munich becomes tenth Formula 1 Exhibition location",
        "Opens 10 February 2027 in Munich.",
        as_of_date=today,
    )
    flt_munich_2 = flt.evaluate_stage1(
        "Formula 1 Exhibition announces Munich tickets",
        "Official exhibition in Munich.",
        as_of_date=today,
    )
    ev1 = ActiveDiscoveredEvent(
        title="Munich becomes tenth Formula 1 Exhibition location",
        source_url="https://www.formula1.com/en/latest/munich-exhibition",
        publisher="Formula 1",
        query_id="q-f1-exhibition-tour",
        search_provider="google_news_rss",
        published_at="Mon, 14 Dec 2026 10:00:00 GMT",
        summary="Opens 10 February 2027 in Munich.",
        filter_result=flt_munich_1,
    )
    ev2 = ActiveDiscoveredEvent(
        title="Formula 1 Exhibition announces Munich tickets",
        source_url="https://news.google.com/rss/articles/CBMiDuplicate",
        publisher="Motorsport.com",
        query_id="q-f1-exhibition-tour",
        search_provider="google_news_rss",
        published_at="Tue, 15 Dec 2026 08:00:00 GMT",
        summary="Official exhibition in Munich.",
        filter_result=flt_munich_2,
    )
    merged, dropped = deduplicate_semantic_events([ev2, ev1])
    assert dropped == 1
    assert len(merged) == 1
    assert merged[0].source_url == "https://www.formula1.com/en/latest/munich-exhibition"
    assert merged[0].article_count == 2
    assert merged[0].corroborating_urls == ("https://news.google.com/rss/articles/CBMiDuplicate",)


def test_live_radar_cycle_exits_nonzero_on_404_401_or_failed_heartbeat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. All observations + heartbeat 404 -> exit 1
    report_404 = {
        "dry_run": False,
        "delivery": {
            "mode": "live_push",
            "lanes": {
                "paddock-news-rss-radar": {
                    "attempted_count": 2,
                    "submitted_count": 0,
                    "failed_count": 2,
                    "observation_errors": ["k1:http_404", "k2:http_404"],
                    "heartbeat": {"status": "rejected", "http_status": 404},
                }
            },
        },
    }
    rc_404, reasons_404 = evaluate_delivery_exit_code(report_404)
    assert rc_404 == 1
    assert any("heartbeat_failed" in r for r in reasons_404)
    assert any("auth_or_routing_error" in r for r in reasons_404)
    assert any("all_observations_failed" in r for r in reasons_404)

    # 2. Single 401 auth error even if heartbeat accepted -> exit 1
    report_401 = {
        "dry_run": False,
        "delivery": {
            "mode": "live_push",
            "lanes": {
                "paddock-news-rss-radar": {
                    "attempted_count": 2,
                    "submitted_count": 1,
                    "failed_count": 1,
                    "observation_errors": ["k1:http_401"],
                    "heartbeat": {"status": "accepted", "http_status": 202},
                }
            },
        },
    }
    rc_401, reasons_401 = evaluate_delivery_exit_code(report_401)
    assert rc_401 == 1
    assert any("auth_or_routing_error" in r for r in reasons_401)

    # 3. Failed heartbeat (500) even with 0 observations -> exit 1
    report_hb = {
        "dry_run": False,
        "delivery": {
            "mode": "live_push",
            "lanes": {
                "paddock-official-web-radar": {
                    "attempted_count": 0,
                    "submitted_count": 0,
                    "failed_count": 0,
                    "observation_errors": [],
                    "heartbeat": {"status": "rejected", "http_status": 500},
                }
            },
        },
    }
    rc_hb, reasons_hb = evaluate_delivery_exit_code(report_hb)
    assert rc_hb == 1
    assert any("heartbeat_failed" in r for r in reasons_hb)

    # 4. Healthy live push -> exit 0
    report_ok = {
        "dry_run": False,
        "delivery": {
            "mode": "live_push",
            "lanes": {
                "paddock-news-rss-radar": {
                    "attempted_count": 1,
                    "submitted_count": 1,
                    "failed_count": 0,
                    "observation_errors": [],
                    "heartbeat": {"status": "accepted", "http_status": 202},
                }
            },
        },
    }
    assert evaluate_delivery_exit_code(report_ok) == (0, [])

    # 5. CLI main() propagates exit code 1 when run_live_radar_cycle returns failed delivery
    import scripts.live_radar_cycle as lrc

    async def _fake_run(**_kwargs: object) -> dict[str, object]:
        return {
            **report_404,
            "elapsed_seconds": 0.1,
            "totals": {},
            "active_search": {},
            "official_poll": {},
        }

    monkeypatch.setenv("TEST_RADAR_TOKEN", "dummy-token")
    monkeypatch.setattr(lrc, "run_live_radar_cycle", _fake_run)
    rc_cli = radar_cli_main(
        [
            "--target-url",
            "https://paddock-api.example.test",
            "--token-env",
            "TEST_RADAR_TOKEN",
        ]
    )
    assert rc_cli == 1


@pytest.mark.asyncio
async def test_official_event_page_extractor_direct_hub_and_conditional_get() -> None:
    """Generic Official Event Page Extractor parses direct venues + hub articles with 304 caching."""
    arcade_html = """<!doctype html><html><head>
    <title>F1® Racing Experience &amp; Activity Bar London | F1® Arcade</title>
    <meta property="og:title" content="F1® Racing Experience &amp; Activity Bar London" />
    <meta property="og:description" content="Full-motion F1 racing simulator bar at F1 Arcade London hosting official watch party events." />
    <meta property="og:image" content="https://cdn.example.com/f1arcade-london.jpg" />
    <script type="application/ld+json">{
      "@context": "https://schema.org",
      "@type": "EntertainmentBusiness",
      "name": "F1® Arcade London",
      "address": {"@type": "PostalAddress", "addressLocality": "London", "addressCountry": "GB"},
      "geo": {"@type": "GeoCoordinates", "latitude": 51.514, "longitude": -0.096}
    }</script>
    </head><body>
      <p>Holiday gift card promotion valid until December 24, 2026 across UK venues.</p>
      <a href="https://www.facebook.com/f1arcade/">Facebook</a>
      <a href="/uk/booking/venue/london">Book Now</a>
    </body></html>"""

    hub_html = """<!doctype html><html><body>
      <a href="/en/latest/article/verstappen-wins-bahrain-grand-prix.abc">Race report</a>
      <a href="/en/latest/article/williams-announce-2027-season-launch-and-livery-reveal-date.xyz">Launch</a>
    </body></html>"""

    article_html = """<!doctype html><html><head>
    <meta property="og:title" content="Williams announce 2027 season launch and livery reveal date" />
    <meta property="og:description" content="Williams confirm a date for their 2027 livery reveal." />
    <meta property="og:image" content="https://media.formula1.com/williams-2027.jpg" />
    <script type="application/ld+json">{
      "@context": "https://schema.org",
      "@type": "NewsArticle",
      "headline": "Williams announce 2027 season launch and livery reveal date",
      "datePublished": "2026-12-15T15:41:00Z"
    }</script>
    </head><body>
      <a href="https://ticketing.formula1.com/seasons/">Race Tickets</a>
      <p>Williams have announced their 2027 season launch and livery reveal event, with drivers Alex Albon and Carlos Sainz unveiling the FW50 in London on February 8 ahead of the W50 Live fan exhibition.</p>
    </body></html>"""

    discovered_links = discover_hub_event_links(
        hub_html,
        "https://www.formula1.com/en/latest",
        path_prefix="/en/latest/article/",
    )
    assert discovered_links == [
        "https://www.formula1.com/en/latest/article/williams-announce-2027-season-launch-and-livery-reveal-date.xyz"
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304, headers={"ETag": '"v1"'})
        if url == "https://www.f1arcade.com/uk/london":
            return httpx.Response(200, text=arcade_html, headers={"ETag": '"v1"'})
        if url == "https://www.formula1.com/en/latest":
            return httpx.Response(200, text=hub_html, headers={"ETag": '"v1"'})
        if url.endswith("williams-announce-2027-season-launch-and-livery-reveal-date.xyz"):
            return httpx.Response(200, text=article_html, headers={"ETag": '"v1"'})
        return httpx.Response(404)

    pages = (
        OfficialEventPageSpec(
            source_id="f1arcade-london",
            url="https://www.f1arcade.com/uk/london",
            publisher="F1 Arcade",
        ),
        OfficialEventPageSpec(
            source_id="formula1-official-latest",
            url="https://www.formula1.com/en/latest",
            publisher="Formula 1",
            page_kind="hub",
            article_path_prefix="/en/latest/article/",
        ),
    )

    state: dict[str, dict[str, str]] = {}
    transport = httpx.MockTransport(handler)
    events, summary = await poll_official_event_pages(
        pages,
        http_state=state,
        precision_filter=NonRacePrecisionFilter(),
        transport=transport,
    )
    assert summary.sources_200 == 2
    assert summary.accepted_count == 2
    assert len(events) == 2

    arcade_ev = next(e for e in events if e.source_id == "f1arcade-london")
    assert arcade_ev.venue == "F1® Arcade London"
    assert arcade_ev.city == "London"
    assert arcade_ev.start_date is None  # evergreen venue must not grab promo date
    assert arcade_ev.booking_url == "https://www.f1arcade.com/uk/booking/venue/london"
    assert arcade_ev.booking_status == "open"
    assert arcade_ev.latitude == pytest.approx(51.514)
    assert arcade_ev.longitude == pytest.approx(-0.096)
    assert arcade_ev.poster_url == "https://cdn.example.com/f1arcade-london.jpg"

    williams_ev = next(e for e in events if e.source_id == "formula1-official-latest")
    assert williams_ev.start_date == "2027-02-08"
    assert williams_ev.city == "London"
    assert williams_ev.booking_url is None  # generic /seasons/ nav link excluded
    assert williams_ev.official_announcement_url == (
        "https://www.formula1.com/en/latest/article/"
        "williams-announce-2027-season-launch-and-livery-reveal-date.xyz"
    )

    # Pass 2: ETag conditional GET -> 304 Not Modified
    events2, summary2 = await poll_official_event_pages(
        pages,
        http_state=state,
        precision_filter=NonRacePrecisionFilter(),
        transport=transport,
    )
    assert events2 == []
    assert summary2.sources_304 == 2

    # Idempotency-Key is stable within the same cycle (same observed_at) and distinct across cycles
    t1 = datetime(2026, 12, 16, 7, 30, tzinfo=UTC)
    t2 = datetime(2026, 12, 16, 8, 0, tzinfo=UTC)
    _, idem_a = arcade_ev.to_observation_payload(
        producer_source_id="paddock-official-web-radar", observed_at=t1
    )
    _, idem_a_retry = arcade_ev.to_observation_payload(
        producer_source_id="paddock-official-web-radar", observed_at=t1
    )
    _, idem_b = arcade_ev.to_observation_payload(
        producer_source_id="paddock-official-web-radar", observed_at=t2
    )
    assert idem_a == idem_a_retry
    assert idem_a != idem_b


def test_url_pub_date_b2b_partnership_and_past_gp_weekend_rejection() -> None:
    """Reject Barilla B2B Forbes PR and past Nov-2026 Las Vegas GP watch parties seen in Dec 2026."""
    forbes_url = (
        "https://www.forbes.com/sites/jacquelinejevtich/2026/11/21/"
        "barilla-partners-with-f1-arcade-for-formula-1-las-vegas-grand-prix/"
    )
    assert extract_url_publication_date(forbes_url) == date(2026, 11, 21)
    assert extract_url_publication_date("https://f1arcade.com/uk/london") is None

    flt = NonRacePrecisionFilter()
    as_of = date(2026, 12, 16)

    # 1. Barilla B2B partnership PR (even if body mentions watch parties & RSS pubDate is newer/missing)
    res_barilla = flt.evaluate_stage1(
        "Barilla Partners With F1 Arcade For Formula 1 Las Vegas Grand Prix",
        "Fans can enjoy pasta and watch party viewing screens at F1 Arcade Las Vegas.",
        url=forbes_url,
        organizer="Forbes",
        published_date=date(2026, 12, 10),  # newer RSS pubDate must be tightened by URL 2026/11/21
        as_of_date=as_of,
        max_article_age_days=30,
    )
    assert not res_barilla.accepted
    assert "generic_b2b_pr_or_lookbook" in res_barilla.rejected_signals
    assert "past_gp_weekend_event" in res_barilla.rejected_signals

    # 2. Past Nov-2026 Las Vegas GP watch party seen in Dec 2026 (with Nov pubDate)
    res_vegas_dated = flt.evaluate_stage1(
        "F1 ARCADE BRINGS LAS VEGAS GRAND PRIX WATCH PARTY TO LONDON AND BIRMINGHAM WITH 3AM OPENING!",
        "Watch the Las Vegas Grand Prix live at F1 Arcade London and Birmingham.",
        url="https://news.google.com/rss/articles/CBMiTest",
        organizer="News",
        published_date=date(2026, 11, 20),
        as_of_date=as_of,
        max_article_age_days=30,
    )
    assert not res_vegas_dated.accepted
    assert "past_gp_weekend_event" in res_vegas_dated.rejected_signals

    # 3. Past Nov-2026 Las Vegas GP watch party seen in Dec 2026 (even with missing pubDate)
    res_vegas_undated = flt.evaluate_stage1(
        "F1 ARCADE BRINGS LAS VEGAS GRAND PRIX WATCH PARTY TO LONDON AND BIRMINGHAM WITH 3AM OPENING!",
        "Watch the Las Vegas Grand Prix live at F1 Arcade London.",
        url="https://news.google.com/rss/articles/CBMiTest2",
        organizer="News",
        published_date=None,
        as_of_date=as_of,
        max_article_age_days=30,
    )
    assert not res_vegas_undated.accepted
    assert "past_gp_weekend_event" in res_vegas_undated.rejected_signals

    # 4. Control: fresh upcoming 2027 GP watch party still passes
    res_upcoming = flt.evaluate_stage1(
        "F1 Arcade London hosts 2027 Bahrain Grand Prix Watch Party",
        "Join fans at F1 Arcade London for the 2027 season opener watch party.",
        url="https://f1arcade.com/uk/london",
        organizer="F1 Arcade",
        published_date=date(2026, 12, 15),
        as_of_date=as_of,
        max_article_age_days=30,
    )
    assert res_upcoming.accepted
