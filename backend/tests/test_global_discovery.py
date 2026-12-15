"""Tests for WP-3 Global Source Discovery, Hard Denylist, Self-Growth & 100x Async Verifier."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from acquirers.discovery import (
    BROWSER_DYNAMIC_ENABLED,
    AsyncSourceVerifier,
    CandidateSourceRecord,
    DiscoveredEventSignal,
    SourceGrowthEngine,
    SourcePolicyError,
    build_global_candidate_seeds,
    check_dns_ssrf,
    detect_feed_links,
    extract_outbound_organizer_links,
    is_prohibited_source,
    parse_ical_calendar,
    parse_rss_atom_feed,
    parse_sitemap_xml,
    promote_verified_candidate,
    validate_ssrf_url,
)

SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = REPO_ROOT / "docs" / "backend" / "sources" / "global-candidate-registry-100.json"
VERIFIED_PATH = REPO_ROOT / "docs" / "backend" / "sources" / "verified-active-sources.json"

REQUIRED_NON_RACE_CATEGORIES = frozenset(
    {
        "driver_appearance",
        "team_fan_event",
        "sponsor_activation",
        "popup_store",
        "f1_exhibition",
        "f1_arcade_event",
        "themed_exhibition_collab",
    }
)


def test_hard_denylist_blocks_wechat_and_fail_closes_invalid_social_urls() -> None:
    assert BROWSER_DYNAMIC_ENABLED is False
    # WeChat Official Accounts remain hard-denylisted
    wechat_urls = [
        "https://mp.weixin.qq.com/s/abcdef",
        "https://weixin.qq.com/r/12345",
        "https://wechat.com/official",
    ]
    for url in wechat_urls:
        prohibited, reason = is_prohibited_source(url=url)
        assert prohibited is True, f"Expected denylist block for {url}"
        assert reason is not None
        with pytest.raises(SourcePolicyError):
            validate_ssrf_url(url)

    for bad_handle in ("微信公众号_f1", "微信公众平台"):
        prohibited, _ = is_prohibited_source(handle=bad_handle)
        assert prohibited is True

    # Invalid/shortlink Xiaohongshu URLs still fail closed via social_sources
    invalid_xhs_urls = [
        "https://www.xiaohongshu.com/explore/123456",
        "https://xiaohongshu.com/user/profile/abc",
        "http://xhslink.com/a/xyz",
    ]
    for url in invalid_xhs_urls:
        with pytest.raises(SourcePolicyError):
            validate_ssrf_url(url)

    # Canonical 24-hex Xiaohongshu direct post URL is admitted & canonicalized
    valid_xhs = "https://xiaohongshu.com/discovery/item/65a1b2c3d4e5f60718293a4b/"
    assert (
        validate_ssrf_url(valid_xhs)
        == "https://www.xiaohongshu.com/explore/65a1b2c3d4e5f60718293a4b"
    )


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://127.0.0.1/events",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "https://localhost:8080/health",
        "https://metadata.google.internal/computeMetadata/v1/",
        "file:///etc/passwd",
        "https://user:secret@example.com/events",
        "https://example.com:8443/events",
    ],
)
def test_ssrf_validation_blocks_private_metadata_and_nonstandard_urls(unsafe_url: str) -> None:
    with pytest.raises(SourcePolicyError):
        validate_ssrf_url(unsafe_url)


async def test_async_verifier_enforces_hard_denylist_and_ssrf_before_network() -> None:
    called_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_urls.append(str(request.url))
        return httpx.Response(200, text="unexpected")

    verifier = AsyncSourceVerifier(
        inter_pass_delay_seconds=0.0,
        allow_fake_ip_tun=True,
        transport=httpx.MockTransport(handler),
    )
    bad_candidates = [
        CandidateSourceRecord(
            candidate_id="bad-xhs",
            url="https://www.xiaohongshu.com/user/f1",
            platform="web",
            discovery_line="line_c_open_discovery",
            publisher="XHS",
            tier=5,
            activity_categories=["popup_store"],
        ),
        CandidateSourceRecord(
            candidate_id="bad-wx",
            url="https://mp.weixin.qq.com/s/test",
            platform="web",
            discovery_line="line_c_open_discovery",
            publisher="WeChat",
            tier=5,
            activity_categories=["popup_store"],
        ),
        CandidateSourceRecord(
            candidate_id="bad-ssrf",
            url="http://169.254.169.254/latest/meta-data",
            platform="web",
            discovery_line="line_c_open_discovery",
            publisher="Meta",
            tier=5,
            activity_categories=["popup_store"],
        ),
    ]
    results = await verifier.verify_candidates(bad_candidates)
    assert called_urls == []
    assert all(r.verification_status == "rejected" for r in results)
    assert all(r.robots_allowed is False for r in results)
    assert all(r.stability_checks_passed is False for r in results)


def test_unverified_candidates_are_never_promoted() -> None:
    base = CandidateSourceRecord(
        candidate_id="cand-unverified",
        url="https://example.org/f1-popup",
        platform="web",
        discovery_line="line_c_open_discovery",
        publisher="Example Organizer",
        tier=5,
        activity_categories=["popup_store"],
        verification_status="verified",
        http_status=200,
        robots_allowed=True,
        stability_checks_passed=True,
        quality_score=0.80,
        pass1_sha256="a" * 64,
        pass2_sha256="a" * 64,
        response_sha256="a" * 64,
        verified_at="2026-12-07T00:00:00Z",
    )
    promoted = promote_verified_candidate(base)
    assert promoted.source_id == "disc-cand-unverified"

    broken_cases = [
        replace(base, verification_status="pending"),
        replace(base, verification_status="waf_blocked"),
        replace(base, verification_status="robots_disallowed"),
        replace(base, verification_status="rejected"),
        replace(base, http_status=403),
        replace(base, robots_allowed=False),
        replace(base, stability_checks_passed=False),
        replace(base, response_sha256=None),
        replace(base, quality_score=0.10),
    ]
    for broken in broken_cases:
        with pytest.raises(SourcePolicyError):
            promote_verified_candidate(broken)


def test_check_dns_ssrf_blocks_private_and_handles_tun_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 0))],
    )
    ok_loop, reason_loop = check_dns_ssrf("rebind.example.org")
    assert ok_loop is False
    assert reason_loop == "ssrf_resolved_non_global_ip:127.0.0.1"

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("198.18.0.42", 0))],
    )
    ok_tun_strict, reason_strict = check_dns_ssrf("tun.example.org", allow_fake_ip_tun=False)
    assert ok_tun_strict is False
    assert reason_strict == "ssrf_fake_ip_tun_198_18"

    ok_tun_allowed, note_tun = check_dns_ssrf("tun.example.org", allow_fake_ip_tun=True)
    assert ok_tun_allowed is True
    assert note_tun == "dns_fake_ip_tun_198_18"


def test_rss_ical_sitemap_and_outbound_discovery_parsers() -> None:
    html = """
    <html><head>
      <link rel="alternate" type="application/rss+xml" title="F1 Events" href="/events/feed.xml">
      <link rel="alternate" type="text/calendar" title="F1 Cal" href="/events/calendar.ics">
      <link rel="sitemap" href="/sitemap.xml">
    </head><body>
      <a href="https://tickets.example.org/f1-london-fanzone">London F1 Fan Zone</a>
      <a href="https://www.xiaohongshu.com/explore/blocked">Blocked XHS</a>
      <a href="https://mp.weixin.qq.com/s/blocked">Blocked WeChat</a>
      <a href="webcal://cal.example.org/f1.ics">Subscribe iCal</a>
    </body></html>
    """
    bundle = detect_feed_links(html, "https://partner.example.org/home")
    assert "https://partner.example.org/events/feed.xml" in bundle.rss_atom_feeds
    assert "https://partner.example.org/events/calendar.ics" in bundle.ical_urls
    assert "https://cal.example.org/f1.ics" in bundle.ical_urls
    assert "https://partner.example.org/sitemap.xml" in bundle.sitemap_urls

    outbound = extract_outbound_organizer_links(html, "https://partner.example.org/home")
    urls = [item.url for item in outbound]
    assert "https://tickets.example.org/f1-london-fanzone" in urls
    assert all("weixin.qq.com" not in u for u in urls)
    # Invalid non-24-hex xiaohongshu URL is rejected fail-closed
    assert all("xiaohongshu.com/explore/blocked" not in u for u in urls)

    rss_xml = """<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Paddock Feed</title>
      <item><title>Formula 1 Fan Zone London</title>
        <link>https://partner.example.org/fanzone</link>
        <description>Driver appearance and pop-up store</description>
      </item>
    </channel></rss>"""
    feed_res = parse_rss_atom_feed(rss_xml, "https://partner.example.org/events/feed.xml")
    assert feed_res.feed_type == "rss"
    assert feed_res.f1_relevant_count == 1

    ics_text = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nX-WR-CALNAME:F1 Drops\r\n"
        "BEGIN:VEVENT\r\nUID:ev-1\r\nSUMMARY:F1 Arcade Watch Party\r\n"
        "DTSTART:20261122T180000Z\r\nLOCATION:London\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    cal_res = parse_ical_calendar(ics_text, "https://partner.example.org/events/calendar.ics")
    assert cal_res.f1_relevant_count == 1
    assert cal_res.events[0].summary == "F1 Arcade Watch Party"

    sitemap_xml = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://partner.example.org/events/f1-exhibition</loc></url>
      <url><loc>https://partner.example.org/privacy-policy</loc></url>
    </urlset>"""
    locs = parse_sitemap_xml(sitemap_xml, "https://partner.example.org/")
    assert locs == ["https://partner.example.org/events/f1-exhibition"]


async def test_self_growth_closed_loop_with_mock_http() -> None:
    good_html = (
        "<html><head><title>Silverstone Fan Activation</title>"
        '<meta property="og:title" content="Formula 1 Fan Activation Weekend">'
        '<link rel="canonical" href="https://organizer.example.org/f1-weekend">'
        "</head><body><main><h1>Formula 1 Fan Activation Weekend</h1>"
        "<p>Join the official Formula 1 team fan zone, simulator challenge, driver Q&amp;A, "
        "and pop-up merch showcase at Silverstone Heritage Plaza with free entry.</p>"
        "</main></body></html>"
    )
    rss_body = (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>Organizer Events</title>'
        "<item><title>Formula 1 Pop-Up Store</title>"
        "<link>https://organizer.example.org/popup</link>"
        "<description>Official F1 merch drop</description></item></channel></rss>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        if host == "waf.example.org":
            return httpx.Response(
                403,
                headers={"cf-mitigated": "challenge"},
                text="Attention Required! | Cloudflare",
            )
        if host == "disallowed.example.org" and path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private-events\n")
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/events/feed.xml":
            return httpx.Response(
                200,
                headers={"content-type": "application/rss+xml"},
                text=rss_body,
            )
        if host == "organizer.example.org":
            return httpx.Response(200, headers={"content-type": "text/html"}, text=good_html)
        return httpx.Response(404, text="Not found")

    verifier = AsyncSourceVerifier(
        inter_pass_delay_seconds=0.0,
        allow_fake_ip_tun=True,
        transport=httpx.MockTransport(handler),
    )
    engine = SourceGrowthEngine()

    signal = DiscoveredEventSignal(
        event_id="evt-001",
        title="British GP Fan Festival",
        organizer="Silverstone Partner",
        source_url="https://seed.example.org/news",
        caption_text="Hosted with @partner_live",
        outbound_urls=(
            "https://organizer.example.org/f1-weekend",
            "https://organizer.example.org/events/feed.xml",
            "https://waf.example.org/f1-blocked",
            "https://disallowed.example.org/private-events",
            "https://www.xiaohongshu.com/explore/999",
            "https://mp.weixin.qq.com/s/999",
            "http://127.0.0.1:8080/internal",
        ),
        activity_categories=("team_fan_event",),
    )

    result = await engine.run_growth_cycle([signal], verifier)
    assert result.events_processed == 1
    # 3 policy rejections (invalid XHS /explore/999, mp.weixin.qq.com, 127.0.0.1)
    assert result.candidates_rejected_policy >= 3
    # Only the 2 genuinely verified HTTP 200 robots-allowed sources are promoted!
    assert result.candidates_verified == 2
    assert len(result.sources_promoted) == 2
    promoted_urls = {p.seed_url for p in result.sources_promoted}
    assert "https://organizer.example.org/f1-weekend" in promoted_urls
    assert "https://organizer.example.org/events/feed.xml" in promoted_urls
    assert all(p.stability_checks_passed and p.robots_allowed for p in result.sources_promoted)


def test_candidate_seeds_and_live_verified_artifacts_meet_sprint_003_gates() -> None:
    seeds = build_global_candidate_seeds()
    assert len(seeds) >= 100

    assert REGISTRY_PATH.exists(), f"Missing {REGISTRY_PATH}"
    assert VERIFIED_PATH.exists(), f"Missing {VERIFIED_PATH}"

    reg = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    ver = json.loads(VERIFIED_PATH.read_text(encoding="utf-8"))

    candidates = reg["candidates"]
    assert len(candidates) >= 100
    lines = {c["discovery_line"] for c in candidates}
    assert lines == {
        "line_a_instagram",
        "line_b_official_ecosystem",
        "line_c_open_discovery",
    }

    covered_cats = set(reg["summary"]["covered_activity_categories"])
    assert REQUIRED_NON_RACE_CATEGORIES.issubset(covered_cats)

    # Zero Xiaohongshu / WeChat entries anywhere in candidate records or active sources
    for cand in candidates:
        prohibited, _ = is_prohibited_source(
            url=cand["url"],
            handle=cand.get("handle"),
            label=cand.get("publisher"),
        )
        assert prohibited is False

    # >= 30 genuinely live-verified sources with 2-pass stability & SHA-256 evidence
    active_sources = ver["sources"]
    assert len(active_sources) >= 30
    source_ids = [src["source_id"] for src in active_sources]
    assert len(source_ids) == len(set(source_ids))
    for src in active_sources:
        prohibited, _ = is_prohibited_source(url=src["seed_url"], label=src["publisher"])
        assert prohibited is False
        assert src["http_status"] == 200
        assert src["robots_allowed"] is True
        assert src["stability_checks_passed"] is True
        assert src["recommended_mode"] == "native_static"
        assert SHA256_RE.fullmatch(src["response_sha256"])
        assert SHA256_RE.fullmatch(src["pass1_sha256"])
        assert SHA256_RE.fullmatch(src["pass2_sha256"])
        assert src["quality_score"] >= 0.25
        assert src["verified_at"]
