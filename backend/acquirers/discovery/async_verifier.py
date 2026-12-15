"""100x Fast Concurrent Async Source Verifier (WP-3).

Features:
- Concurrent asyncio + httpx.AsyncClient with per-host politeness semaphore (max_per_host=1)
- Enforced Xiaohongshu / WeChat hard denylist & SSRF validation before any network I/O
- Per-host cached robots.txt preflight + Crawl-delay enforcement (RFC 9309)
- Honest WAF / Cloudflare / Akamai / Turnstile / CAPTCHA / JS-shell rejection (zero bypasses)
- 2-pass live stability verification with SHA-256 response digests
- Scrapling 0.4.15 static parsing metrics, RSS/iCal/Sitemap detection & JSON-LD event extraction
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from scrapling.parser import Selector

from acquirers.discovery.growth_engine import (
    CandidateSourceRecord,
    DiscoveredActivityItem,
    SourcePolicyError,
    check_dns_ssrf,
    is_prohibited_source,
    validate_ssrf_url,
)
from acquirers.discovery.rss_ical_discovery import (
    detect_feed_links,
    is_f1_relevant_text,
    parse_ical_calendar,
    parse_rss_atom_feed,
    parse_sitemap_xml,
)

BROWSER_DYNAMIC_ENABLED = False
DEFAULT_USER_AGENT = "PaddockRadarDiscoveryBot/1.2 (+https://github.com/lucaschang2021/Paddock)"

_WAF_BODY_MARKERS: tuple[str, ...] = (
    "just a moment...",
    "attention required! | cloudflare",
    "cf-turnstile",
    "cf-challenge",
    "access denied",
    "request unsuccessful. incapsula",
    "akamai",
    "datadome",
    "perimeterx",
    "verify you are human",
    "g-recaptcha",
    "hcaptcha",
    "enable javascript and cookies to continue",
)


@dataclass(frozen=True, slots=True)
class ScraplingParseMetrics:
    """Deterministic Scrapling 0.4.15 HTML observation metrics."""

    meaningful_chars: int
    visible_chars: int
    script_count: int
    title: str | None
    canonical_url: str | None
    quality_score: float
    is_waf_or_captcha: bool
    is_empty_js_shell: bool


@dataclass(frozen=True, slots=True)
class RobotsDecision:
    """Cached robots.txt preflight ruling for a target host."""

    robots_url: str
    http_status: int | None
    allowed: bool
    crawl_delay_seconds: float
    parser: RobotFileParser | None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class VerificationRunSummary:
    """Aggregate throughput and status summary for a concurrent verification batch."""

    started_at: str
    finished_at: str
    wall_clock_seconds: float
    sequential_estimated_seconds: float
    speedup_factor: float
    total_candidates: int
    probed_http_count: int
    verified_count: int
    waf_blocked_count: int
    robots_disallowed_count: int
    rejected_count: int
    adapter_required_count: int
    feed_endpoints_discovered: int
    ical_endpoints_discovered: int
    sitemap_endpoints_discovered: int
    activities_discovered: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "wall_clock_seconds": round(self.wall_clock_seconds, 3),
            "sequential_estimated_seconds": round(self.sequential_estimated_seconds, 3),
            "speedup_factor": round(self.speedup_factor, 2),
            "total_candidates": self.total_candidates,
            "probed_http_count": self.probed_http_count,
            "verified_count": self.verified_count,
            "waf_blocked_count": self.waf_blocked_count,
            "robots_disallowed_count": self.robots_disallowed_count,
            "rejected_count": self.rejected_count,
            "adapter_required_count": self.adapter_required_count,
            "feed_endpoints_discovered": self.feed_endpoints_discovered,
            "ical_endpoints_discovered": self.ical_endpoints_discovered,
            "sitemap_endpoints_discovered": self.sitemap_endpoints_discovered,
            "activities_discovered": self.activities_discovered,
        }


def _norm_ws(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").replace("\u200b", "").split())


def _is_waf_response(status_code: int, headers: httpx.Headers, body_text: str) -> bool:
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    lowered = body_text[:12000].lower()
    if status_code in {403, 429, 503} and any(m in lowered for m in _WAF_BODY_MARKERS):
        return True
    if status_code == 200 and any(
        m in lowered
        for m in (
            "just a moment...",
            "cf-turnstile",
            "attention required! | cloudflare",
            "verify you are human",
            "enable javascript and cookies to continue",
        )
    ):
        return True
    return False


def observe_html_with_scrapling(html: str, final_url: str) -> ScraplingParseMetrics:
    """Analyze static HTML using Scrapling 0.4.15 Selector without dynamic browser."""
    sel = Selector(html, url=final_url)

    title: str | None = None
    og_nodes = sel.css('meta[property="og:title"]')
    if og_nodes:
        raw_og = str(og_nodes[0].attrib.get("content", "")).strip()
        if raw_og:
            title = _norm_ws(raw_og)[:300]
    if not title:
        h1_nodes = sel.css("h1")
        if h1_nodes:
            h1_text = _norm_ws(" ".join(str(t) for t in h1_nodes[0].css("::text").getall()))
            if h1_text:
                title = h1_text[:300]
    if not title:
        title_nodes = sel.css("head title")
        if title_nodes:
            t_text = _norm_ws(" ".join(str(t) for t in title_nodes[0].css("::text").getall()))
            if t_text:
                title = t_text[:300]

    canonical: str | None = None
    canon_nodes = sel.css('link[rel="canonical"]')
    if canon_nodes:
        raw_c = str(canon_nodes[0].attrib.get("href", "")).strip()
        if raw_c:
            canonical = raw_c[:2048]

    # Compute visible & meaningful text excluding hidden/script/style blocks
    body_nodes = sel.css("main, article")
    if not body_nodes:
        body_nodes = sel.css("body")
    scope_texts: list[str] = []
    target_root = body_nodes[0] if body_nodes else sel
    for node in target_root.css(":not(script):not(style):not(noscript):not(template)::text"):
        txt = _norm_ws(str(node))
        if txt:
            scope_texts.append(txt)
    meaningful_text = _norm_ws(" ".join(scope_texts))

    all_body = sel.css("body")
    visible_texts = [
        _norm_ws(str(n))
        for n in (all_body[0] if all_body else sel).css(":not(script):not(style)::text")
    ]
    visible_text = _norm_ws(" ".join(t for t in visible_texts if t))

    meaningful_chars = len(meaningful_text)
    visible_chars = max(len(visible_text), meaningful_chars)
    script_count = len(sel.css("script"))

    # Quality score (0.0 .. 1.0) inspired by FlowTracer static_scrapling quality scoring
    score = 0.0
    if meaningful_chars >= 400:
        score += 0.45
    elif meaningful_chars >= 120:
        score += 0.30
    elif meaningful_chars >= 60:
        score += 0.15

    if title:
        score += 0.25
    if canonical:
        score += 0.15
    if visible_chars > 0:
        density = min(1.0, meaningful_chars / max(visible_chars, 1))
        score += 0.15 * density

    lowered_html = html[:12000].lower()
    is_waf = any(
        m in lowered_html
        for m in (
            "just a moment...",
            "cf-turnstile",
            "attention required! | cloudflare",
            "verify you are human",
        )
    )
    is_empty_shell = meaningful_chars < 60 and (
        script_count >= 3 or 'id="root"' in html or 'id="__next"' in html
    )

    return ScraplingParseMetrics(
        meaningful_chars=meaningful_chars,
        visible_chars=visible_chars,
        script_count=script_count,
        title=title,
        canonical_url=canonical,
        quality_score=round(min(1.0, score), 4),
        is_waf_or_captcha=is_waf,
        is_empty_js_shell=is_empty_shell,
    )


def extract_discovered_activities_from_html(
    html: str,
    candidate: CandidateSourceRecord,
    verified_at: str,
) -> list[DiscoveredActivityItem]:
    """Extract F1 non-race activity items from JSON-LD Event blocks or page metadata."""
    sel = Selector(html, url=candidate.final_url or candidate.url)
    activities: list[DiscoveredActivityItem] = []
    seen_titles: set[str] = set()
    default_cat = (
        candidate.activity_categories[0] if candidate.activity_categories else "team_fan_event"
    )

    # 1. JSON-LD schema.org/Event extraction
    for script in sel.css('script[type="application/ld+json"]'):
        raw_json = "".join(str(t) for t in script.css("::text").getall()).strip()
        if not raw_json:
            continue
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        expanded: list[dict[str, Any]] = []
        for entry in items:
            if isinstance(entry, dict):
                if isinstance(entry.get("@graph"), list):
                    expanded.extend(g for g in entry["@graph"] if isinstance(g, dict))
                else:
                    expanded.append(entry)
        for node in expanded:
            node_type = str(node.get("@type", "")).lower()
            if "event" not in node_type:
                continue
            name = _norm_ws(str(node.get("name", "")))
            if not name or name.lower() in seen_titles:
                continue
            desc = _norm_ws(str(node.get("description", "")))[:280] or None
            if not is_f1_relevant_text(f"{name} {desc or ''} {candidate.publisher}"):
                continue
            seen_titles.add(name.lower())
            loc_obj = node.get("location")
            location: str | None = None
            if isinstance(loc_obj, dict):
                location = _norm_ws(str(loc_obj.get("name", ""))) or None
            elif isinstance(loc_obj, str):
                location = _norm_ws(loc_obj) or None
            start_raw = str(node.get("startDate", "")).strip() or None
            activities.append(
                DiscoveredActivityItem(
                    title=name[:200],
                    source_id=candidate.candidate_id,
                    source_url=candidate.final_url or candidate.url,
                    activity_category=default_cat,
                    organizer=candidate.publisher,
                    discovered_at=verified_at,
                    evidence_type="json_ld",
                    summary=desc,
                    start_date=start_raw[:32] if start_raw else None,
                    location=location,
                )
            )

    # 2. Fallback: high-signal F1 activity page title + description
    if not activities:
        metrics = observe_html_with_scrapling(html, candidate.final_url or candidate.url)
        desc_nodes = sel.css('meta[property="og:description"], meta[name="description"]')
        desc_txt: str | None = None
        if desc_nodes:
            raw_d = str(desc_nodes[0].attrib.get("content", "")).strip()
            if raw_d:
                desc_txt = _norm_ws(raw_d)[:280]
        if metrics.title and is_f1_relevant_text(f"{metrics.title} {desc_txt or ''}"):
            activities.append(
                DiscoveredActivityItem(
                    title=metrics.title[:200],
                    source_id=candidate.candidate_id,
                    source_url=candidate.final_url or candidate.url,
                    activity_category=default_cat,
                    organizer=candidate.publisher,
                    discovered_at=verified_at,
                    evidence_type="html_meta",
                    summary=desc_txt,
                )
            )

    return activities[:10]


class AsyncSourceVerifier:
    """Concurrent asyncio + httpx.AsyncClient source verifier with 2-pass stability checks."""

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        max_concurrency: int = 24,
        max_per_host: int = 1,
        request_timeout_seconds: float = 12.0,
        inter_pass_delay_seconds: float = 0.25,
        max_crawl_delay_seconds: float = 2.0,
        allow_fake_ip_tun: bool = False,
        probe_instagram_web: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.max_concurrency = max_concurrency
        self.max_per_host = max_per_host
        self.request_timeout_seconds = request_timeout_seconds
        self.inter_pass_delay_seconds = inter_pass_delay_seconds
        self.max_crawl_delay_seconds = max_crawl_delay_seconds
        self.allow_fake_ip_tun = allow_fake_ip_tun
        self.probe_instagram_web = probe_instagram_web
        self._transport = transport
        self._global_sem = asyncio.Semaphore(max_concurrency)
        self._host_sems: dict[str, asyncio.Semaphore] = {}
        self._robots_cache: dict[str, RobotsDecision] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}

    def _get_host_semaphore(self, host: str) -> asyncio.Semaphore:
        sem = self._host_sems.get(host)
        if sem is None:
            sem = asyncio.Semaphore(self.max_per_host)
            self._host_sems[host] = sem
        return sem

    async def _get_robots_decision(self, client: httpx.AsyncClient, url: str) -> RobotsDecision:
        parsed = urlsplit(url)
        host_key = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        cached = self._robots_cache.get(host_key)
        if cached is not None:
            return cached

        lock = self._robots_locks.get(host_key)
        if lock is None:
            lock = asyncio.Lock()
            self._robots_locks[host_key] = lock

        async with lock:
            cached = self._robots_cache.get(host_key)
            if cached is not None:
                return cached

            robots_url = urlunsplit(
                (parsed.scheme.lower(), parsed.netloc.lower(), "/robots.txt", "", "")
            )
            try:
                resp = await client.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent, "Accept": "text/plain,*/*;q=0.8"},
                )
            except httpx.HTTPError as exc:
                decision = RobotsDecision(
                    robots_url=robots_url,
                    http_status=None,
                    allowed=False,
                    crawl_delay_seconds=0.0,
                    parser=None,
                    reason=f"robots_fetch_error:{type(exc).__name__}",
                )
                self._robots_cache[host_key] = decision
                return decision

            if resp.status_code in {401, 403, 429} or _is_waf_response(
                resp.status_code, resp.headers, resp.text
            ):
                decision = RobotsDecision(
                    robots_url=robots_url,
                    http_status=resp.status_code,
                    allowed=False,
                    crawl_delay_seconds=0.0,
                    parser=None,
                    reason=f"robots_waf_or_forbidden_http_{resp.status_code}",
                )
                self._robots_cache[host_key] = decision
                return decision

            if resp.status_code >= 500:
                decision = RobotsDecision(
                    robots_url=robots_url,
                    http_status=resp.status_code,
                    allowed=False,
                    crawl_delay_seconds=0.0,
                    parser=None,
                    reason=f"robots_server_error_http_{resp.status_code}",
                )
                self._robots_cache[host_key] = decision
                return decision

            if resp.status_code == 404 or resp.status_code == 410:
                decision = RobotsDecision(
                    robots_url=robots_url,
                    http_status=resp.status_code,
                    allowed=True,
                    crawl_delay_seconds=0.0,
                    parser=None,
                )
                self._robots_cache[host_key] = decision
                return decision

            rp = RobotFileParser()
            rp.set_url(robots_url)
            rp.parse(resp.text.splitlines())
            delay_val = rp.crawl_delay(self.user_agent) or rp.crawl_delay("*")
            crawl_delay = float(delay_val) if delay_val is not None else 0.0
            decision = RobotsDecision(
                robots_url=robots_url,
                http_status=resp.status_code,
                allowed=True,
                crawl_delay_seconds=crawl_delay,
                parser=rp,
            )
            self._robots_cache[host_key] = decision
            return decision

    @staticmethod
    def _evaluate_payload(
        candidate: CandidateSourceRecord,
        resp: httpx.Response,
        verified_at: str,
    ) -> tuple[bool, float, int, str | None, list[DiscoveredActivityItem]]:
        """Evaluate HTTP 200 payload with Scrapling 0.4.15, RSS/Atom, iCal, or Sitemap parser."""
        ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        body_text = resp.text

        if _is_waf_response(resp.status_code, resp.headers, body_text):
            return False, 0.0, 0, "waf_challenge_on_200", []

        # RSS / Atom XML check
        if (
            candidate.platform == "rss"
            or ctype
            in {"application/rss+xml", "application/atom+xml", "application/xml", "text/xml"}
            or body_text.lstrip().startswith(("<?xml", "<rss", "<feed"))
        ):
            try:
                feed_res = parse_rss_atom_feed(body_text, str(resp.url))
                score = 0.85 if feed_res.items else 0.40
                acts = [
                    DiscoveredActivityItem(
                        title=item.title[:200],
                        source_id=candidate.candidate_id,
                        source_url=item.url,
                        activity_category=(
                            candidate.activity_categories[0]
                            if candidate.activity_categories
                            else "team_fan_event"
                        ),
                        organizer=candidate.publisher,
                        discovered_at=verified_at,
                        evidence_type="rss_item",
                        summary=item.summary,
                        start_date=item.published_at,
                    )
                    for item in feed_res.items
                    if item.is_f1_relevant
                ][:10]
                return True, score, len(body_text), None, acts
            except ValueError:
                if candidate.platform == "sitemap" or "urlset" in body_text[:400]:
                    try:
                        urls = parse_sitemap_xml(body_text, str(resp.url))
                        return True, (0.80 if urls else 0.45), len(body_text), None, []
                    except ValueError:
                        return False, 0.0, 0, "invalid_xml_payload", []
                if candidate.platform == "rss":
                    return False, 0.0, 0, "invalid_rss_atom_payload", []

        # iCalendar (.ics) check
        if (
            candidate.platform == "ical"
            or ctype in {"text/calendar", "application/ics"}
            or "BEGIN:VCALENDAR" in body_text[:400]
        ):
            try:
                cal_res = parse_ical_calendar(body_text, str(resp.url))
                score = 0.85 if cal_res.events else 0.45
                acts = [
                    DiscoveredActivityItem(
                        title=ev.summary[:200],
                        source_id=candidate.candidate_id,
                        source_url=ev.url or str(resp.url),
                        activity_category=(
                            candidate.activity_categories[0]
                            if candidate.activity_categories
                            else "team_fan_event"
                        ),
                        organizer=candidate.publisher,
                        discovered_at=verified_at,
                        evidence_type="ical_vevent",
                        summary=ev.description,
                        start_date=ev.dtstart,
                        location=ev.location,
                    )
                    for ev in cal_res.events
                    if ev.is_f1_relevant
                ][:10]
                return True, score, len(body_text), None, acts
            except ValueError:
                return False, 0.0, 0, "invalid_ical_payload", []

        # Static HTML via Scrapling 0.4.15
        metrics = observe_html_with_scrapling(body_text, str(resp.url))
        if metrics.is_waf_or_captcha:
            return (
                False,
                metrics.quality_score,
                metrics.meaningful_chars,
                "waf_captcha_detected",
                [],
            )
        if metrics.is_empty_js_shell:
            return False, metrics.quality_score, metrics.meaningful_chars, "js_shell_empty", []
        if metrics.meaningful_chars < 60 or metrics.quality_score < 0.25:
            return (
                False,
                metrics.quality_score,
                metrics.meaningful_chars,
                f"low_quality_score:{metrics.quality_score}",
                [],
            )

        bundle = detect_feed_links(body_text, str(resp.url))
        candidate.feed_urls = list(bundle.rss_atom_feeds)
        candidate.ical_urls = list(bundle.ical_urls)
        candidate.sitemap_urls = list(bundle.sitemap_urls)

        acts = extract_discovered_activities_from_html(body_text, candidate, verified_at)
        return True, metrics.quality_score, metrics.meaningful_chars, None, acts

    async def verify_one(
        self, client: httpx.AsyncClient, candidate: CandidateSourceRecord
    ) -> tuple[CandidateSourceRecord, float]:
        """Verify a single candidate with denylist, SSRF, robots.txt, and 2-pass stability."""
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")

        # 1. Hard denylist (Xiaohongshu / WeChat)
        prohibited, reason = is_prohibited_source(
            url=candidate.url,
            handle=candidate.handle,
            label=candidate.publisher,
        )
        if prohibited:
            candidate.verification_status = "rejected"
            candidate.robots_allowed = False
            candidate.stability_checks_passed = False
            candidate.rejection_reason = reason or "denylist_prohibited_platform"
            candidate.verified_at = now_iso
            return candidate, 0.0

        # 2. SSRF validation
        try:
            norm_url = validate_ssrf_url(candidate.url, require_https=False)
            candidate.url = norm_url
        except SourcePolicyError as exc:
            candidate.verification_status = "rejected"
            candidate.robots_allowed = False
            candidate.stability_checks_passed = False
            candidate.rejection_reason = exc.code
            candidate.verified_at = now_iso
            return candidate, 0.0

        # 3. Social platforms (Instagram/Xiaohongshu/Douyin/Threads) require Muse/social adapters
        if (
            candidate.platform in {"instagram", "xiaohongshu", "douyin", "threads"}
            and not self.probe_instagram_web
        ):
            candidate.verification_status = "adapter_required"
            candidate.robots_allowed = None
            candidate.stability_checks_passed = False
            candidate.rejection_reason = (
                "instagram_requires_wp2_adapter"
                if candidate.platform == "instagram"
                else f"{candidate.platform}_requires_muse_adapter"
            )
            candidate.verified_at = now_iso
            return candidate, 0.0

        parsed = urlsplit(norm_url)
        host = (parsed.hostname or "").lower()

        # 4. DNS SSRF resolution check (offloaded so DNS doesn't block event loop)
        dns_ok, dns_note = await asyncio.to_thread(
            check_dns_ssrf, host, allow_fake_ip_tun=self.allow_fake_ip_tun
        )
        if not dns_ok:
            candidate.verification_status = "rejected"
            candidate.robots_allowed = False
            candidate.stability_checks_passed = False
            candidate.rejection_reason = dns_note or "ssrf_dns_denied"
            candidate.verified_at = now_iso
            return candidate, 0.0
        if dns_note and not candidate.notes:
            candidate.notes = dns_note

        t0 = time.perf_counter()
        host_sem = self._get_host_semaphore(host)
        async with self._global_sem, host_sem:
            # 5. robots.txt preflight
            robots = await self._get_robots_decision(client, norm_url)
            candidate.robots_http_status = robots.http_status
            candidate.crawl_delay_seconds = robots.crawl_delay_seconds
            if not robots.allowed:
                candidate.robots_allowed = False
                candidate.http_status = robots.http_status
                candidate.verification_status = (
                    "waf_blocked"
                    if robots.http_status in {401, 403, 429}
                    or (robots.reason and "robots_waf" in robots.reason)
                    else "rejected"
                )
                candidate.stability_checks_passed = False
                candidate.rejection_reason = robots.reason or "robots_preflight_blocked"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            if robots.parser is not None and not robots.parser.can_fetch(self.user_agent, norm_url):
                candidate.robots_allowed = False
                candidate.verification_status = "robots_disallowed"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = "robots_txt_disallow_rule"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            candidate.robots_allowed = True

            # 6. Pass 1 GET
            accept_hdr = (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "text/calendar;q=0.9,*/*;q=0.8"
            )
            headers = {
                "User-Agent": self.user_agent,
                "Accept": accept_hdr,
                "Accept-Language": "en-US,en;q=0.9",
            }
            p1_start = time.perf_counter()
            try:
                resp1 = await client.get(norm_url, headers=headers)
            except httpx.HTTPError as exc:
                candidate.verification_status = "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = f"http_pass1_error:{type(exc).__name__}"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0
            p1_ms = (time.perf_counter() - p1_start) * 1000.0

            candidate.http_status = resp1.status_code
            candidate.final_url = str(resp1.url)
            candidate.content_type = resp1.headers.get("content-type", "").split(";", 1)[0].strip()
            candidate.etag = resp1.headers.get("etag")
            candidate.last_modified = resp1.headers.get("last-modified")

            # Re-check final redirect target against denylist & SSRF
            fin_prohibited, fin_reason = is_prohibited_source(url=candidate.final_url)
            if fin_prohibited:
                candidate.verification_status = "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = fin_reason or "redirect_to_prohibited_platform"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            if resp1.status_code != 200:
                is_waf = resp1.status_code in {401, 403, 429} or _is_waf_response(
                    resp1.status_code, resp1.headers, resp1.text
                )
                candidate.verification_status = "waf_blocked" if is_waf else "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = f"http_{resp1.status_code}"
                candidate.pass1_sha256 = sha256(resp1.content).hexdigest()
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            ok1, q1, mc1, err1, acts1 = self._evaluate_payload(candidate, resp1, now_iso)
            p1_sha = sha256(resp1.content).hexdigest()
            candidate.pass1_sha256 = p1_sha
            candidate.quality_score = q1
            candidate.meaningful_chars = mc1
            if not ok1:
                candidate.verification_status = (
                    "waf_blocked" if err1 and "waf" in err1 else "rejected"
                )
                candidate.stability_checks_passed = False
                candidate.rejection_reason = err1 or "pass1_evaluation_failed"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            # 7. Polite inter-pass delay honoring Crawl-delay (bounded for batch responsiveness)
            delay = min(
                self.max_crawl_delay_seconds,
                max(self.inter_pass_delay_seconds, robots.crawl_delay_seconds),
            )
            if delay > 0:
                await asyncio.sleep(delay)

            # 8. Pass 2 GET for stability proof
            p2_start = time.perf_counter()
            try:
                resp2 = await client.get(norm_url, headers=headers)
            except httpx.HTTPError as exc:
                candidate.verification_status = "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = f"http_pass2_error:{type(exc).__name__}"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0
            p2_ms = (time.perf_counter() - p2_start) * 1000.0
            p2_sha = sha256(resp2.content).hexdigest()
            candidate.pass2_sha256 = p2_sha

            if resp2.status_code != 200:
                is_waf2 = resp2.status_code in {401, 403, 429} or _is_waf_response(
                    resp2.status_code, resp2.headers, resp2.text
                )
                candidate.verification_status = "waf_blocked" if is_waf2 else "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = f"pass2_http_{resp2.status_code}"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            ok2, q2, mc2, err2, _ = self._evaluate_payload(candidate, resp2, now_iso)
            if not ok2:
                candidate.verification_status = (
                    "waf_blocked" if err2 and "waf" in err2 else "rejected"
                )
                candidate.stability_checks_passed = False
                candidate.rejection_reason = f"pass2_{err2 or 'eval_failed'}"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            # Verify stability: consistent quality & non-empty parse across both passes
            stable_chars = abs(mc1 - mc2) <= max(150, int(max(mc1, mc2) * 0.25))
            if not stable_chars:
                candidate.verification_status = "rejected"
                candidate.stability_checks_passed = False
                candidate.rejection_reason = "pass2_unstable_content_delta"
                candidate.verified_at = now_iso
                return candidate, time.perf_counter() - t0

            candidate.verification_status = "verified"
            candidate.stability_checks_passed = True
            candidate.response_sha256 = p2_sha
            candidate.quality_score = round((q1 + q2) / 2.0, 4)
            candidate.meaningful_chars = mc2
            candidate.latency_ms = round((p1_ms + p2_ms) / 2.0, 2)
            candidate.rejection_reason = None
            candidate.verified_at = now_iso
            candidate.discovered_activities = acts1
            if p1_sha != p2_sha and not candidate.notes:
                candidate.notes = (
                    "2-pass HTTP 200 stable (dynamic page tokens rotated between passes)"
                )

            return candidate, time.perf_counter() - t0

    async def verify_candidates(
        self, candidates: Sequence[CandidateSourceRecord]
    ) -> list[CandidateSourceRecord]:
        """Verify all candidates concurrently and return updated candidate records."""
        results, _ = await self.verify_candidates_with_summary(candidates)
        return results

    async def verify_candidates_with_summary(
        self, candidates: Sequence[CandidateSourceRecord]
    ) -> tuple[list[CandidateSourceRecord], VerificationRunSummary]:
        """Verify all candidates concurrently and return both records and throughput metrics."""
        started_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        t_start = time.perf_counter()

        limits = httpx.Limits(
            max_connections=max(32, self.max_concurrency * 2),
            max_keepalive_connections=max(16, self.max_concurrency),
        )
        timeout = httpx.Timeout(self.request_timeout_seconds, connect=8.0)

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            max_redirects=5,
            limits=limits,
            transport=self._transport,
        ) as client:
            tasks = [self.verify_one(client, cand) for cand in candidates]
            completed = await asyncio.gather(*tasks)

        wall_seconds = max(0.001, time.perf_counter() - t_start)
        finished_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")

        updated = [item[0] for item in completed]
        seq_est = sum(item[1] for item in completed)
        speedup = seq_est / wall_seconds if wall_seconds > 0 else 1.0

        summary = VerificationRunSummary(
            started_at=started_iso,
            finished_at=finished_iso,
            wall_clock_seconds=wall_seconds,
            sequential_estimated_seconds=seq_est,
            speedup_factor=max(1.0, speedup),
            total_candidates=len(updated),
            probed_http_count=sum(
                1 for c in updated if c.verification_status != "adapter_required"
            ),
            verified_count=sum(1 for c in updated if c.verification_status == "verified"),
            waf_blocked_count=sum(1 for c in updated if c.verification_status == "waf_blocked"),
            robots_disallowed_count=sum(
                1 for c in updated if c.verification_status == "robots_disallowed"
            ),
            rejected_count=sum(1 for c in updated if c.verification_status == "rejected"),
            adapter_required_count=sum(
                1 for c in updated if c.verification_status == "adapter_required"
            ),
            feed_endpoints_discovered=sum(len(c.feed_urls) for c in updated),
            ical_endpoints_discovered=sum(len(c.ical_urls) for c in updated),
            sitemap_endpoints_discovered=sum(len(c.sitemap_urls) for c in updated),
            activities_discovered=sum(len(c.discovered_activities) for c in updated),
        )
        return updated, summary
