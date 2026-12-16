"""Polite, read-only Live Platform Access Probe for Paddock Global F1 Intelligence.

Evaluates public HTTP reachability, robots.txt policy, login/WAF barriers, and
machine-readable metadata (JSON-LD, OpenGraph, RSS/XML) across 6 source categories:
  1. Instagram
  2. Xiaohongshu
  3. Douyin
  4. Threads
  5. Official F1, all 11 Teams, Drivers, Sponsors, Circuits & Event Organizers (30+ URLs)
  6. Multilingual News RSS (EN, ZH, JP, IT, DE, ES)

Strictly zero CAPTCHA/WAF bypassing, zero credential use, zero write operations.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from acquirers.discovery.growth_engine import SourcePolicyError, validate_ssrf_url

PROBE_USER_AGENT = "PaddockLiveRadar/2.1 (+https://github.com/lucaschang2021/Paddock)"
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_OG_TITLE_RE = re.compile(
    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']|'
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
    re.I,
)
_JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
_LOGIN_WALL_RE = re.compile(
    r"(?:login|sign\s*in|log\s*in|captcha|verify\s+you\s+are\s+human|"
    r"just\s+a\s+moment|attention\s+required|access\s+denied|security\s+verification|"
    r"请登录|扫码登录|安全验证|人机验证)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    category: str
    name: str
    url: str
    kind: str = "html"  # "html" | "rss" | "oembed"


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    category: str
    name: str
    url: str
    final_url: str | None
    http_status: int | None
    robots_status: int | None
    robots_allowed: bool | None
    access_mode: str  # "open_http_ok" | "rss_ok" | "waf_or_bot_blocked" | "login_wall" | "http_error" | "network_error"
    failure_code: str | None
    latency_ms: int
    content_type: str
    has_og_title: bool = False
    has_json_ld: bool = False
    rss_items_count: int = 0
    title_sample: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "name": self.name,
            "url": self.url,
            "final_url": self.final_url,
            "http_status": self.http_status,
            "robots_status": self.robots_status,
            "robots_allowed": self.robots_allowed,
            "access_mode": self.access_mode,
            "failure_code": self.failure_code,
            "latency_ms": self.latency_ms,
            "content_type": self.content_type,
            "has_og_title": self.has_og_title,
            "has_json_ld": self.has_json_ld,
            "rss_items_count": self.rss_items_count,
            "title_sample": self.title_sample,
            "notes": self.notes,
        }


def build_default_probe_targets() -> tuple[ProbeTarget, ...]:
    """Return 40+ live public targets covering all 6 required source categories."""
    return (
        # 1. Instagram
        ProbeTarget("instagram", "Instagram Official @f1 Profile", "https://www.instagram.com/f1/"),
        ProbeTarget(
            "instagram",
            "Instagram Graph oEmbed (unauthenticated)",
            "https://graph.facebook.com/v20.0/instagram_oembed?url=https://www.instagram.com/f1/",
            kind="oembed",
        ),
        # 2. Xiaohongshu
        ProbeTarget("xiaohongshu", "Xiaohongshu Explore", "https://www.xiaohongshu.com/explore"),
        ProbeTarget(
            "xiaohongshu",
            "Xiaohongshu Sample Note URL",
            "https://www.xiaohongshu.com/explore/665a1b2c000000001e034b9a",
        ),
        # 3. Douyin
        ProbeTarget("douyin", "Douyin Web Home", "https://www.douyin.com/"),
        ProbeTarget("douyin", "Douyin Sample Video URL", "https://www.douyin.com/video/7365432109876543210"),
        # 4. Threads
        ProbeTarget("threads", "Threads Official @f1 Profile", "https://www.threads.net/@f1"),
        ProbeTarget("threads", "Threads.com Official @f1 Profile", "https://www.threads.com/@f1"),
        # 5. Official F1, all 11 Teams, Drivers, Sponsors, Circuits & Organizers (30+ URLs)
        ProbeTarget("official_f1", "Formula 1 Latest Hub", "https://www.formula1.com/en/latest"),
        ProbeTarget("official_f1", "FIA News", "https://www.fia.com/news"),
        ProbeTarget("official_f1", "F1 Exhibition", "https://f1exhibition.com/"),
        ProbeTarget("official_f1", "F1 Arcade London", "https://www.f1arcade.com/uk/london"),
        ProbeTarget("official_f1", "F1 Arcade Las Vegas", "https://www.f1arcade.com/us/las-vegas"),
        ProbeTarget("official_f1", "F1 Arcade Boston", "https://www.f1arcade.com/us/boston"),
        ProbeTarget("official_f1", "F1 Arcade Philadelphia", "https://www.f1arcade.com/us/philadelphia"),
        ProbeTarget("official_f1", "F1 Arcade Denver", "https://www.f1arcade.com/us/denver"),
        ProbeTarget("official_f1", "F1 Experiences", "https://f1experiences.com/"),
        # 11 F1 Teams
        ProbeTarget("official_team", "McLaren Racing", "https://www.mclaren.com/racing/formula-1/"),
        ProbeTarget("official_team", "Williams Racing", "https://www.williamsf1.com/posts"),
        ProbeTarget("official_team", "Mercedes-AMG F1", "https://www.mercedesamgf1.com/news"),
        ProbeTarget("official_team", "Oracle Red Bull Racing", "https://www.redbullracing.com/int-en"),
        ProbeTarget("official_team", "Scuderia Ferrari", "https://www.ferrari.com/en-EN/formula1"),
        ProbeTarget("official_team", "Aston Martin F1", "https://www.astonmartinf1.com/en-GB/news"),
        ProbeTarget("official_team", "Alpine F1 Team", "https://www.alpinecars.com/en/formula-1/"),
        ProbeTarget("official_team", "Haas F1 Team", "https://www.haasf1team.com/news"),
        ProbeTarget("official_team", "Visa Cash App RB / Racing Bulls", "https://www.visacashapprb.com/int-en/news"),
        ProbeTarget("official_team", "Audi F1", "https://www.audif1.com/"),
        ProbeTarget("official_team", "Cadillac F1 Team", "https://www.cadillacf1team.com/"),
        # Drivers & Museums & Sponsors & Event Organizers
        ProbeTarget("official_driver_brand", "Silverstone Museum", "https://www.silverstonemuseum.co.uk/whats-on/"),
        ProbeTarget("official_driver_brand", "Petersen Automotive Museum", "https://www.petersen.org/"),
        ProbeTarget("official_driver_brand", "Goodwood Motorsport Events", "https://www.goodwood.com/motorsport/"),
        ProbeTarget("official_driver_brand", "TAG Heuer F1", "https://www.tagheuer.com/us/en/"),
        ProbeTarget("official_driver_brand", "PUMA Motorsport", "https://us.puma.com/us/en/sports/motorsport"),
        ProbeTarget("official_driver_brand", "Eventbrite F1 Search", "https://www.eventbrite.com/d/online/formula-1/"),
        # Circuits & GP Promoters
        ProbeTarget("official_circuit", "Silverstone Events", "https://www.silverstone.co.uk/events"),
        ProbeTarget("official_circuit", "Australian GP (Melbourne)", "https://www.grandprix.com.au/"),
        ProbeTarget("official_circuit", "Singapore GP", "https://singaporegp.sg/en"),
        ProbeTarget("official_circuit", "Las Vegas GP", "https://www.f1lasvegasgp.com/"),
        ProbeTarget("official_circuit", "Grand Prix Plaza", "https://www.grandprixplaza.com/"),
        ProbeTarget("official_circuit", "Circuit of The Americas", "https://circuitoftheamericas.com/events/"),
        ProbeTarget("official_circuit", "Suzuka Circuit", "https://www.suzukacircuit.jp/eng/"),
        ProbeTarget("official_circuit", "Autodromo Nazionale Monza", "https://www.monzanet.it/en/"),
        ProbeTarget("official_circuit", "Yas Marina Circuit", "https://www.yasmarinacircuit.com/en/experiences"),
        ProbeTarget("official_circuit", "Miami GP", "https://f1miamigp.com/"),
        # 6. Multilingual News RSS (EN, ZH, JP, IT, DE, ES)
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (EN)",
            f"https://news.google.com/rss/search?q={quote_plus('Formula 1 exhibition OR pop-up OR fan festival when:30d')}&hl=en-US&gl=US&ceid=US:en",
            kind="rss",
        ),
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (ZH)",
            f"https://news.google.com/rss/search?q={quote_plus('F1 快闪 OR 主题展 OR 车迷嘉年华 when:30d')}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
            kind="rss",
        ),
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (JP)",
            f"https://news.google.com/rss/search?q={quote_plus('F1 展示 OR ポップアップ OR ファンイベント OR 鈴鹿 when:30d')}&hl=ja&gl=JP&ceid=JP:ja",
            kind="rss",
        ),
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (IT)",
            f"https://news.google.com/rss/search?q={quote_plus('Formula 1 mostra OR fan zone OR evento OR Milano when:30d')}&hl=it&gl=IT&ceid=IT:it",
            kind="rss",
        ),
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (DE)",
            f"https://news.google.com/rss/search?q={quote_plus('Formel 1 Ausstellung OR Fan Zone OR Pop-up when:30d')}&hl=de&gl=DE&ceid=DE:de",
            kind="rss",
        ),
        ProbeTarget(
            "multilingual_rss",
            "Google News RSS (ES)",
            f"https://news.google.com/rss/search?q={quote_plus('Formula 1 exposicion OR fan zone OR evento OR Madrid when:30d')}&hl=es&gl=ES&ceid=ES:es",
            kind="rss",
        ),
    )


async def _fetch_robots_policy(
    client: httpx.AsyncClient,
    origin: str,
    cache: dict[str, tuple[int | None, RobotFileParser | None]],
) -> tuple[int | None, RobotFileParser | None]:
    if origin in cache:
        return cache[origin]
    try:
        resp = await client.get(f"{origin}/robots.txt")
        if resp.status_code == 200 and resp.text:
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            cache[origin] = (200, rp)
        else:
            cache[origin] = (resp.status_code, None)
    except httpx.HTTPError:
        cache[origin] = (None, None)
    return cache[origin]


def classify_probe_response(
    *,
    target: ProbeTarget,
    status: int | None,
    final_url: str | None,
    body: str,
    content_type: str,
    robots_allowed: bool | None,
    error_name: str | None,
) -> tuple[str, str | None, bool, bool, int, str, str]:
    """Classify HTTP probe response honestly without guessing."""
    if error_name is not None or status is None:
        return ("network_error", error_name or "network_error", False, False, 0, "", "Request failed")

    title_m = _TITLE_RE.search(body[:30000])
    title_sample = " ".join(title_m.group(1).split())[:100] if title_m else ""
    has_og = bool(_OG_TITLE_RE.search(body[:40000]))
    has_ld = bool(_JSON_LD_RE.search(body))
    rss_items = len(re.findall(r"<item\b|<entry\b", body, re.I)) if target.kind == "rss" else 0

    if target.kind == "rss":
        if status == 200 and rss_items > 0:
            return ("rss_ok", None, False, False, rss_items, title_sample, f"{rss_items} RSS items")
        if status == 200:
            return ("rss_ok", None, False, False, 0, title_sample, "200 XML (0 matching items)")
        return ("http_error", f"http_{status}", False, False, 0, title_sample, f"HTTP {status}")

    if status in {401, 403, 429, 451, 475, 503}:
        code = "rate_limited_429" if status == 429 else (
            "auth_required" if status == 401 else f"waf_blocked_{status}"
        )
        return ("waf_or_bot_blocked", code, has_og, has_ld, 0, title_sample, f"HTTP {status} blocked/WAF")

    if status >= 400:
        return ("http_error", f"http_{status}", has_og, has_ld, 0, title_sample, f"HTTP {status}")

    # 200 OK — check for login wall or redirect to login
    final_lower = (final_url or "").lower()
    if any(k in final_lower for k in ("/accounts/login", "/login", "passport.", "verify")):
        return ("login_wall", "login_redirect", has_og, has_ld, 0, title_sample, "Redirected to login wall")

    if target.category in {"instagram", "xiaohongshu", "douyin", "threads"}:
        if not has_og and not has_ld:
            return (
                "waf_or_bot_blocked",
                "js_antibot_shell",
                has_og,
                has_ld,
                0,
                title_sample,
                f"JS anti-bot / auth shell ({len(body)} bytes, no OG/JSON-LD); requires Muse Cloud Browser",
            )
        if has_og:
            return (
                "login_wall",
                "partial_og_only_needs_auth",
                has_og,
                has_ld,
                0,
                title_sample,
                "OG meta visible; full feed/posts require authenticated Muse Cloud browser",
            )

    if _LOGIN_WALL_RE.search(title_sample):
        return ("waf_or_bot_blocked", "js_challenge_title", has_og, has_ld, 0, title_sample, "Challenge page")

    note_parts = []
    if has_ld:
        note_parts.append("JSON-LD")
    if has_og:
        note_parts.append("OG")
    if robots_allowed is False:
        note_parts.append("robots_disallow")
    return ("open_http_ok", None, has_og, has_ld, 0, title_sample, ", ".join(note_parts) or "HTML 200")


async def run_live_platform_probe(
    targets: Sequence[ProbeTarget] | None = None,
    *,
    timeout_seconds: float = 10.0,
    max_concurrency: int = 8,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ProbeOutcome]:
    """Execute polite read-only HTTP + robots.txt probes across all targets."""
    selected = tuple(targets) if targets is not None else build_default_probe_targets()
    sem = asyncio.Semaphore(max_concurrency)
    robots_cache: dict[str, tuple[int | None, RobotFileParser | None]] = {}

    async def _probe_one(client: httpx.AsyncClient, t: ProbeTarget) -> ProbeOutcome:
        t0 = time.perf_counter()
        if t.category in {"instagram", "xiaohongshu", "douyin", "threads"}:
            # Diagnostic probe of social platform homepage/profile/sample URLs (read-only)
            p_check = urlsplit(t.url)
            if p_check.scheme.lower() != "https" or not p_check.hostname:
                return ProbeOutcome(
                    category=t.category,
                    name=t.name,
                    url=t.url,
                    final_url=None,
                    http_status=None,
                    robots_status=None,
                    robots_allowed=None,
                    access_mode="http_error",
                    failure_code="invalid_probe_url",
                    latency_ms=0,
                    content_type="",
                )
            norm = t.url
        else:
            try:
                norm = validate_ssrf_url(t.url, require_https=True)
            except SourcePolicyError as exc:
                return ProbeOutcome(
                    category=t.category,
                    name=t.name,
                    url=t.url,
                    final_url=None,
                    http_status=None,
                    robots_status=None,
                    robots_allowed=None,
                    access_mode="http_error",
                    failure_code=f"ssrf:{exc}",
                    latency_ms=0,
                    content_type="",
                )

        parts = urlsplit(norm)
        origin = f"{parts.scheme}://{parts.netloc}"
        async with sem:
            robots_status, rp = await _fetch_robots_policy(client, origin, robots_cache)
            robots_allowed = rp.can_fetch(PROBE_USER_AGENT, norm) if rp is not None else None
            try:
                resp = await client.get(norm)
                status = resp.status_code
                body = resp.text[:150000]
                ctype = resp.headers.get("content-type", "").split(";")[0].strip()
                final_url = str(resp.url)
                err_name = None
            except httpx.HTTPError as exc:
                status = None
                body = ""
                ctype = ""
                final_url = None
                err_name = type(exc).__name__

        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
        mode, fcode, has_og, has_ld, rss_n, tsample, notes = classify_probe_response(
            target=t,
            status=status,
            final_url=final_url,
            body=body,
            content_type=ctype,
            robots_allowed=robots_allowed,
            error_name=err_name,
        )
        return ProbeOutcome(
            category=t.category,
            name=t.name,
            url=t.url,
            final_url=final_url,
            http_status=status,
            robots_status=robots_status,
            robots_allowed=robots_allowed,
            access_mode=mode,
            failure_code=fcode,
            latency_ms=latency_ms,
            content_type=ctype,
            has_og_title=has_og,
            has_json_ld=has_ld,
            rss_items_count=rss_n,
            title_sample=tsample,
            notes=notes,
        )

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds, connect=6.0),
        follow_redirects=True,
        max_redirects=5,
        headers={"User-Agent": PROBE_USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
        transport=transport,
    ) as client:
        return list(await asyncio.gather(*(_probe_one(client, t) for t in selected)))


def render_access_matrix_markdown(outcomes: Sequence[ProbeOutcome], *, probed_at: datetime | None = None) -> str:
    """Render honest Markdown Platform Access Matrix report."""
    ts = (probed_at or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    by_mode: dict[str, int] = {}
    for o in outcomes:
        by_mode[o.access_mode] = by_mode.get(o.access_mode, 0) + 1

    lines = [
        "# Paddock Live Platform Access Matrix",
        "",
        f"> **Probed live**: `{ts}` · **Total targets**: `{len(outcomes)}` · **Zero WAF/CAPTCHA bypassing** · **Robots-aware read-only GETs**",
        "",
        "## Summary Counts",
        "",
    ]
    for mode, cnt in sorted(by_mode.items()):
        lines.append(f"- `{mode}`: **{cnt}**")
    lines.extend(["", "## Detailed Live Probe Results", "", "| Category | Source | HTTP | Robots | Access Mode | Failure Code | Metadata / Notes |", "|---|---|---|---|---|---|---|"])
    for o in outcomes:
        rob = "allow" if o.robots_allowed is True else ("disallow" if o.robots_allowed is False else f"n/a ({o.robots_status})")
        meta = o.notes or (f"RSS={o.rss_items_count}" if o.rss_items_count else "-")
        lines.append(
            f"| `{o.category}` | [{o.name}]({o.url}) | `{o.http_status or 'ERR'}` | `{rob}` | `{o.access_mode}` | `{o.failure_code or '-'}` | {meta.replace('|', '/')} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    outcomes = asyncio.run(run_live_platform_probe())
    summary = {
        "probed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "total": len(outcomes),
        "outcomes": [o.to_dict() for o in outcomes],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
