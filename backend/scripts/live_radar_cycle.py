"""Unattended live F1 non-race intelligence cycle CLI ($0 GitHub Actions / local runner).

Executes a single bounded, polite, fail-closed intelligence cycle:
  (a) Active unknown-event search over live Google News RSS + Bing News RSS (EN + ZH)
      filtered through the 2-stage NonRacePrecisionFilter,
  (b) Official verified RSS/iCal/HTML JSON-LD source polling with conditional GET
      (`If-None-Match` / `If-Modified-Since` -> 304 Not Modified),
  (c) Imminent-event watchlist refresh (when `--target-url` is provided),
  (d) Idempotent observation delivery (`POST /v1/observations`) and zero-event
      heartbeat emission (`POST /v1/producer-runs`) when pushing to a target API.

Zero paid services, zero CAPTCHA/anti-bot bypasses, zero secrets in logs or reports.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html as html_lib
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from acquirers.discovery.adaptive_scheduler import AdaptiveScheduler  # noqa: E402
from acquirers.discovery.change_tracker import (  # noqa: E402
    ChangeTracker,
    TrackedEventState,
)
from acquirers.discovery.growth_engine import (  # noqa: E402
    SourcePolicyError,
    is_prohibited_source,
    validate_ssrf_url,
)
from acquirers.discovery.non_race_filter import (  # noqa: E402
    NonRacePrecisionFilter,
)
from acquirers.discovery.web_search_discovery import (  # noqa: E402
    ActiveDiscoveredEvent,
    ActiveNewsRssCollector,
    ActiveSearchRunSummary,
)
from acquirers.multimodal.web_event_parser import WebEventParser  # noqa: E402

USER_AGENT = "PaddockLiveRadar/2.0 (+https://github.com/lucaschang2021/Paddock)"
EXTRACTOR_VERSION = "live-radar-cycle-v2"
DEFAULT_PRODUCER_SOURCE_ID = "paddock-news-rss-radar"
DEFAULT_OFFICIAL_SOURCE_ID = "paddock-official-web-radar"
DEFAULT_VERIFIED_SOURCES = REPO_ROOT / "docs" / "backend" / "sources" / "verified-active-sources.json"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
_SLUG_RE = re.compile(r"[^a-z0-9]+")

AGGREGATOR_HOSTS: frozenset[str] = frozenset(
    {
        "news.google.com",
        "google.com",
        "www.google.com",
        "bing.com",
        "www.bing.com",
        "msn.com",
        "www.msn.com",
        "news.yahoo.com",
        "apple.news",
        "smartnews.com",
        "flipboard.com",
    }
)

OFFICIAL_ANNOUNCEMENT_HOST_SUFFIXES: tuple[str, ...] = (
    "formula1.com",
    "fia.com",
    "f1exhibition.com",
    "f1arcade.com",
    "f1experiences.com",
    "f1academy.com",
    "f1authentics.com",
    "williamsf1.com",
    "mclaren.com",
    "mclarenstore.com",
    "mercedesamgf1.com",
    "redbullracing.com",
    "redbull.com",
    "ferrari.com",
    "astonmartinf1.com",
    "alpinef1.com",
    "haasf1team.com",
    "sauber-group.com",
    "visacashapprb.com",
    "cadillacf1team.com",
    "silverstonemuseum.co.uk",
    "silverstone.co.uk",
    "yasmarinacircuit.com",
    "yasalam.ae",
    "singaporegp.sg",
    "f1lasvegasgp.com",
    "grandprix.com.au",
    "suzukacircuit.jp",
    "bahraingp.com",
    "saudiarabiangp.com",
    "f1miamigp.com",
    "autodromoimola.it",
    "acm.mc",
    "circuitcat.com",
    "gpcanada.ca",
    "redbullring.com",
    "spagrandprix.com",
    "hungaroring.hu",
    "dutchgp.com",
    "monzanet.it",
    "bakucitycircuit.com",
    "circuitoftheamericas.com",
    "mexicogp.mx",
    "f1saopaulo.com.br",
    "lcsc.qa",
    "petersen.org",
    "goodwood.com",
    "eventbrite.com",
    "eventbrite.co.uk",
    "feverup.com",
    "universe.com",
    "dice.fm",
    "ticketmaster.com",
    "ticketmaster.co.uk",
)


def is_official_non_aggregator_url(url: str | None) -> bool:
    """Return True ONLY for verified non-aggregator official/team/circuit/brand/ticketing URLs."""
    if not url or not url.startswith("https://"):
        return False
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    if not host:
        return False
    if host in AGGREGATOR_HOSTS or any(host.endswith(f".{agg}") for agg in AGGREGATOR_HOSTS):
        return False
    return any(
        host == suffix or host.endswith(f".{suffix}")
        for suffix in OFFICIAL_ANNOUNCEMENT_HOST_SUFFIXES
    )


def sanitize_official_announcement_url(url: str | None) -> str | None:
    """Strip aggregator/redirect URLs so official_announcement_url only holds verified hosts."""
    if not url:
        return None
    cleaned = url.strip()
    return cleaned if is_official_non_aggregator_url(cleaned) else None


def resolve_default_source_id(
    env_var: str = "PADDOCK_OPEN_WEB_SOURCE_ID",
    fallback: str = DEFAULT_PRODUCER_SOURCE_ID,
) -> str:
    """Resolve non-blank producer source_id from env var, falling back cleanly when unset/empty."""
    raw = os.environ.get(env_var, "")
    cleaned = raw.strip() if isinstance(raw, str) else ""
    return cleaned or fallback


@dataclass(frozen=True, slots=True)
class OfficialSourceEntry:
    source_id: str
    url: str
    publisher: str
    platform: str
    priority: int
    tier: int


@dataclass(frozen=True, slots=True)
class LiveDiscoveredEvent:
    """Normalized non-race F1 event discovered during a live radar cycle."""

    origin: str  # "active_search" | "official_poll" | "watchlist_refresh"
    source_id: str
    publisher: str
    title: str
    source_url: str
    official_announcement_url: str | None
    booking_url: str | None
    event_kind: str
    activity_category: str
    city: str | None
    venue: str | None
    start_date: str | None
    end_date: str | None
    booking_status: str
    lifecycle: str
    confidence: float
    summary: str | None
    published_at: str | None
    filter_reasons: tuple[str, ...]
    matched_f1_signals: tuple[str, ...] = ()
    matched_activity_signals: tuple[str, ...] = ()
    corroborating_urls: tuple[str, ...] = ()
    article_count: int = 1
    latitude: float | None = None
    longitude: float | None = None
    poster_url: str | None = None
    starts_at: str | None = None
    time_zone: str | None = None
    country: str | None = None
    drivers: tuple[str, ...] = ()
    external_key_override: str | None = None
    change_action: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "source_id": self.source_id,
            "publisher": self.publisher,
            "title": self.title,
            "source_url": self.source_url,
            "official_announcement_url": self.official_announcement_url,
            "booking_url": self.booking_url,
            "event_kind": self.event_kind,
            "activity_category": self.activity_category,
            "city": self.city,
            "country": self.country,
            "venue": self.venue,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "starts_at": self.starts_at,
            "time_zone": self.time_zone,
            "drivers": list(self.drivers),
            "booking_status": self.booking_status,
            "lifecycle": self.lifecycle,
            "confidence": round(self.confidence, 4),
            "summary": self.summary,
            "published_at": self.published_at,
            "filter_reasons": list(self.filter_reasons),
            "matched_f1_signals": list(self.matched_f1_signals),
            "matched_activity_signals": list(self.matched_activity_signals),
            "corroborating_urls": list(self.corroborating_urls),
            "article_count": self.article_count,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "poster_url": self.poster_url,
            "change_action": self.change_action,
        }

    def default_external_key(self) -> str:
        if self.external_key_override:
            return self.external_key_override[:256]
        slug = _SLUG_RE.sub("-", self.title.lower()).strip("-")[:48] or "event"
        yr = self.start_date[:4] if self.start_date and len(self.start_date) >= 4 else "undated"
        key_hash = hashlib.sha256(
            f"{self.source_url}:{self.title.lower()}".encode()
        ).hexdigest()[:12]
        return f"radar-{yr}-{slug}-{key_hash}"[:256]

    def to_tracked_state(self) -> TrackedEventState:
        return TrackedEventState(
            start_date=self.start_date,
            end_date=self.end_date,
            starts_at=self.starts_at,
            time_zone=self.time_zone,
            venue=self.venue,
            city=self.city,
            booking_status=self.booking_status,
            booking_url=self.booking_url,
            drivers=self.drivers,
            lifecycle=self.lifecycle,
        )

    def to_observation_payload(self, *, producer_source_id: str, observed_at: datetime) -> tuple[dict[str, Any], str]:
        external_key = self.default_external_key()

        safe_official_url = sanitize_official_announcement_url(self.official_announcement_url)
        facts: dict[str, Any] = {
            "kind": self.event_kind,
            "activity_category": self.activity_category,
            "title": self.title[:300],
            "organizer": self.publisher[:300] if self.publisher else None,
            "region": self.city[:200] if self.city else None,
            "venue": self.venue[:300] if self.venue else None,
            "location": (
                f"{self.venue}, {self.city}"
                if self.venue and self.city and self.city.lower() not in self.venue.lower()
                else (self.venue or self.city)
            ),
            "start_date": self.start_date,
            "end_date": self.end_date if self.start_date else None,
            "starts_at": self.starts_at,
            "time_zone": self.time_zone,
            "drivers": list(self.drivers) if self.drivers else None,
            "booking_url": self.booking_url if self.booking_url and self.booking_url.startswith("https://") else None,
            "booking_status": self.booking_status,
            "official_announcement_url": safe_official_url,
            "summary": self.summary[:1000] if self.summary else None,
            "poster_url": (
                self.poster_url
                if self.poster_url and self.poster_url.startswith("https://")
                else None
            ),
            "coordinates": (
                {"latitude": self.latitude, "longitude": self.longitude}
                if (
                    self.latitude is not None
                    and self.longitude is not None
                    and -90.0 <= self.latitude <= 90.0
                    and -180.0 <= self.longitude <= 180.0
                )
                else None
            ),
            "lifecycle": self.lifecycle,
        }
        facts_clean = {k: v for k, v in facts.items() if v is not None}
        body_sha = hashlib.sha256(
            json.dumps(
                {"external_key": external_key, "source_url": self.source_url, "facts": facts_clean},
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        observed_iso = observed_at.astimezone(UTC).isoformat()
        payload: dict[str, Any] = {
            "source_id": producer_source_id,
            "external_key": external_key,
            "source_url": self.source_url,
            "observed_at": observed_iso,
            "body_sha256": body_sha,
            "extractor_version": EXTRACTOR_VERSION,
            "quality_score": round(self.confidence, 4),
            "facts": facts_clean,
        }
        # Include observed_at in Idempotency-Key so retries within a cycle are idempotent
        # while subsequent scheduled cycles (with a newer observed_at) do not trigger 409.
        idem_key = f"radar-{hashlib.sha256(f'{producer_source_id}:{external_key}:{body_sha}:{observed_iso}'.encode()).hexdigest()[:32]}"
        return payload, idem_key


@dataclass(slots=True)
class OfficialPollSummary:
    sources_attempted: int = 0
    sources_200: int = 0
    sources_304: int = 0
    sources_failed: int = 0
    sources_skipped_adaptive: int = 0
    raw_items_fetched: int = 0
    filtered_noise_count: int = 0
    accepted_count: int = 0
    rejection_breakdown: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sources_attempted": self.sources_attempted,
            "sources_200": self.sources_200,
            "sources_304": self.sources_304,
            "sources_failed": self.sources_failed,
            "sources_skipped_adaptive": self.sources_skipped_adaptive,
            "raw_items_fetched": self.raw_items_fetched,
            "filtered_noise_count": self.filtered_noise_count,
            "accepted_count": self.accepted_count,
            "rejection_breakdown": dict(self.rejection_breakdown),
            "errors": list(self.errors[:25]),
        }


def validate_target_api_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError(f"Invalid --target-url: {url!r}")
    if scheme == "https" or (scheme == "http" and host in LOOPBACK_HOSTS):
        return cleaned
    raise ValueError("--target-url must use https:// (or http:// on loopback only)")


def load_verified_official_sources(
    verified_path: Path = DEFAULT_VERIFIED_SOURCES,
    *,
    max_sources: int = 20,
) -> list[OfficialSourceEntry]:
    """Select top verified official RSS/iCal/HTML sources prioritizing RSS/high-signal venues."""
    if not verified_path.is_file() or max_sources <= 0:
        return []
    raw = json.loads(verified_path.read_text(encoding="utf-8"))
    entries: list[OfficialSourceEntry] = []
    seen_urls: set[str] = set()
    for src in raw.get("sources") or ():
        if not isinstance(src, dict):
            continue
        url = str(src.get("final_url") or src.get("seed_url") or "").strip()
        if not url.startswith("https://") or url in seen_urls:
            continue
        prohibited, _ = is_prohibited_source(url=url)
        if prohibited:
            continue
        try:
            norm = validate_ssrf_url(url, require_https=True)
        except SourcePolicyError:
            continue
        seen_urls.add(norm)
        entries.append(
            OfficialSourceEntry(
                source_id=str(src.get("source_id") or "verified-source"),
                url=norm,
                publisher=str(src.get("publisher") or (urlsplit(norm).hostname or "official")),
                platform=str(src.get("platform") or "web"),
                priority=int(src.get("priority") or 60),
                tier=int(src.get("tier") or 4),
            )
        )

    # Prioritize RSS/iCal feeds first, then highest-priority museum/exhibition/venue pages
    def _sort_key(e: OfficialSourceEntry) -> tuple[int, int, int, str]:
        is_feed = 0 if e.platform in {"rss", "ical"} else 1
        return (is_feed, -e.priority, e.tier, e.source_id)

    entries.sort(key=_sort_key)
    return entries[:max_sources]


def _load_http_state(state_file: Path | None) -> dict[str, dict[str, str]]:
    if state_file is None or not state_file.is_file():
        return {}
    try:
        loaded = json.loads(state_file.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_http_state(state_file: Path | None, state: dict[str, dict[str, str]]) -> None:
    if state_file is None:
        return
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


async def poll_official_sources(
    sources: Sequence[OfficialSourceEntry],
    *,
    http_state: dict[str, dict[str, str]],
    precision_filter: NonRacePrecisionFilter,
    web_parser: WebEventParser,
    enable_llm: bool = False,
    max_concurrency: int = 12,
    timeout_seconds: float = 12.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[list[LiveDiscoveredEvent], OfficialPollSummary]:
    """Poll verified official RSS/iCal/HTML sources concurrently with conditional GET."""
    summary = OfficialPollSummary(sources_attempted=len(sources))
    if not sources:
        return [], summary

    sem = asyncio.Semaphore(max_concurrency)
    host_sems: dict[str, asyncio.Semaphore] = {}

    def _host_sem(url: str) -> asyncio.Semaphore:
        h = (urlsplit(url).hostname or "_").lower()
        s = host_sems.get(h)
        if s is None:
            s = asyncio.Semaphore(1)
            host_sems[h] = s
        return s

    async def _poll_one(
        client: httpx.AsyncClient, src: OfficialSourceEntry
    ) -> tuple[OfficialSourceEntry, int | None, str | None, str | None, dict[str, str], str | None]:
        async with sem, _host_sem(src.url):
            headers: dict[str, str] = {
                "User-Agent": USER_AGENT,
                "Accept": "application/rss+xml,application/atom+xml,text/calendar,text/html;q=0.9,*/*;q=0.8",
            }
            prev = http_state.get(src.url) or {}
            if prev.get("etag"):
                headers["If-None-Match"] = prev["etag"]
            if prev.get("last_modified"):
                headers["If-Modified-Since"] = prev["last_modified"]
            try:
                resp = await client.get(src.url, headers=headers)
            except httpx.HTTPError as exc:
                return src, None, None, None, {}, f"{src.source_id}:{type(exc).__name__}"

            cache_hdrs: dict[str, str] = {}
            if resp.headers.get("etag"):
                cache_hdrs["etag"] = resp.headers["etag"]
            if resp.headers.get("last-modified"):
                cache_hdrs["last_modified"] = resp.headers["last-modified"]
            if resp.status_code == 304:
                return src, 304, None, None, cache_hdrs, None
            if resp.status_code != 200:
                return src, resp.status_code, None, None, cache_hdrs, f"{src.source_id}:http_{resp.status_code}"
            return (
                src,
                200,
                resp.text,
                resp.headers.get("content-type", ""),
                cache_hdrs,
                None,
            )

    discovered: list[LiveDiscoveredEvent] = []
    seen_urls: set[str] = set()
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds, connect=8.0),
        follow_redirects=True,
        max_redirects=5,
        transport=transport,
    ) as client:
        results = await asyncio.gather(*(_poll_one(client, s) for s in sources))
        for src, status, body, ctype, cache_hdrs, err in results:
            if cache_hdrs:
                http_state.setdefault(src.url, {}).update(cache_hdrs)
            if status == 304:
                summary.sources_304 += 1
                continue
            if err is not None or status != 200 or body is None:
                summary.sources_failed += 1
                if err:
                    summary.errors.append(err)
                continue
            summary.sources_200 += 1
            try:
                parsed_events = web_parser.parse(body, src.url, content_type=ctype)
            except Exception as exc:  # noqa: BLE001
                summary.errors.append(f"{src.source_id}:parse_{type(exc).__name__}")
                continue

            for pev in parsed_events:
                summary.raw_items_fetched += 1
                title = (pev.title or "").strip()
                if not title:
                    summary.filtered_noise_count += 1
                    summary.rejection_breakdown["empty_title"] = (
                        summary.rejection_breakdown.get("empty_title", 0) + 1
                    )
                    continue

                item_url = pev.official_announcement_url or pev.source_url or src.url
                flt = await precision_filter.evaluate(
                    title,
                    pev.summary or "",
                    url=item_url,
                    organizer=pev.organizer or src.publisher,
                    enable_llm=enable_llm,
                    http_client=client,
                )
                if not flt.accepted:
                    summary.filtered_noise_count += 1
                    for r in flt.filter_reasons:
                        summary.rejection_breakdown[r] = summary.rejection_breakdown.get(r, 0) + 1
                    continue

                dedup_key = f"{item_url}|{title.lower()[:100]}"
                if dedup_key in seen_urls:
                    continue
                seen_urls.add(dedup_key)

                start_d = pev.start_date or flt.start_date
                end_d = pev.end_date or flt.end_date
                if end_d is not None and start_d is not None and end_d < start_d:
                    end_d = start_d

                discovered.append(
                    LiveDiscoveredEvent(
                        origin="official_poll",
                        source_id=src.source_id,
                        publisher=pev.organizer or src.publisher,
                        title=title[:240],
                        source_url=item_url if item_url.startswith("https://") else src.url,
                        official_announcement_url=sanitize_official_announcement_url(
                            item_url if item_url.startswith("https://") else src.url
                        ),
                        booking_url=pev.booking_url or flt.booking_url,
                        event_kind=flt.event_kind,
                        activity_category=flt.activity_category,
                        city=flt.city or pev.region,
                        venue=pev.venue,
                        start_date=start_d.isoformat() if start_d else None,
                        end_date=end_d.isoformat() if end_d else None,
                        booking_status=pev.booking_status.value,
                        lifecycle=pev.lifecycle.value,
                        confidence=flt.confidence,
                        summary=pev.summary,
                        published_at=pev.announced_at.isoformat() if pev.announced_at else None,
                        filter_reasons=flt.filter_reasons,
                        matched_f1_signals=flt.matched_f1_signals,
                        matched_activity_signals=flt.matched_activity_signals,
                    )
                )

    summary.accepted_count = len(discovered)
    return discovered, summary


@dataclass(frozen=True, slots=True)
class OfficialEventPageSpec:
    """First-party allowlisted official event page or listing hub to poll."""

    source_id: str
    url: str
    publisher: str
    page_kind: str = "direct"  # "direct" | "hub"
    article_path_prefix: str | None = None
    max_discovered_links: int = 6


# Curated first-party official F1 non-race pages (all on ALLOWLISTED_OFFICIAL_HOSTS,
# robots.txt Allow: /, zero WAF bypass). Titles, dates, venues & booking links are
# 100% parsed from live HTTP responses — never hardcoded.
DEFAULT_OFFICIAL_EVENT_PAGES: tuple[OfficialEventPageSpec, ...] = (
    OfficialEventPageSpec(
        source_id="f1arcade-london",
        url="https://www.f1arcade.com/uk/london",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-las-vegas",
        url="https://www.f1arcade.com/us/las-vegas",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-boston",
        url="https://www.f1arcade.com/us/boston",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-birmingham",
        url="https://www.f1arcade.com/uk/birmingham",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-washington-dc",
        url="https://www.f1arcade.com/us/washington-dc",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-philadelphia",
        url="https://www.f1arcade.com/us/philadelphia",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-denver",
        url="https://www.f1arcade.com/us/denver",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-uk-watch-parties",
        url="https://www.f1arcade.com/uk/watch-parties",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-us-watch-parties",
        url="https://www.f1arcade.com/us/watch-parties",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="f1arcade-es-watch-parties",
        url="https://www.f1arcade.com/es/watch-parties",
        publisher="F1 Arcade",
    ),
    OfficialEventPageSpec(
        source_id="formula1-official-latest",
        url="https://www.formula1.com/en/latest",
        publisher="Formula 1",
        page_kind="hub",
        article_path_prefix="/en/latest/article/",
        max_discovered_links=6,
    ),
    OfficialEventPageSpec(
        source_id="mercedes-official-news",
        url="https://www.mercedesamgf1.com/news",
        publisher="Mercedes-AMG PETRONAS F1 Team",
        page_kind="hub",
        article_path_prefix="/news/",
        max_discovered_links=4,
    ),
    OfficialEventPageSpec(
        source_id="astonmartin-official-news",
        url="https://www.astonmartinf1.com/en-GB/news",
        publisher="Aston Martin Aramco F1 Team",
        page_kind="hub",
        article_path_prefix="/en-GB/news/",
        max_discovered_links=4,
    ),
    OfficialEventPageSpec(
        source_id="haas-official-news",
        url="https://www.haasf1team.com/news",
        publisher="Haas F1 Team",
        page_kind="hub",
        article_path_prefix="/news/",
        max_discovered_links=4,
    ),
    OfficialEventPageSpec(
        source_id="racingbulls-official-news",
        url="https://www.visacashapprb.com/int-en/news",
        publisher="Visa Cash App Racing Bulls",
        page_kind="hub",
        article_path_prefix="/int-en/news/",
        max_discovered_links=4,
    ),
    OfficialEventPageSpec(
        source_id="silverstone-official-events",
        url="https://www.silverstone.co.uk/events",
        publisher="Silverstone",
        page_kind="hub",
        article_path_prefix="/events/",
        max_discovered_links=4,
    ),
)

_BOOKING_EXCLUDED_HOSTS: frozenset[str] = frozenset(
    {
        "facebook.com",
        "www.facebook.com",
        "instagram.com",
        "www.instagram.com",
        "twitter.com",
        "x.com",
        "www.x.com",
        "youtube.com",
        "www.youtube.com",
        "tiktok.com",
        "www.tiktok.com",
        "linkedin.com",
        "www.linkedin.com",
    }
)
_BOOKING_TRUSTED_HOSTS: tuple[str, ...] = (
    "opentable.com",
    "sevenrooms.com",
    "feverup.com",
    "eventbrite.com",
    "eventbrite.co.uk",
    "ticketmaster.com",
    "ticketmaster.co.uk",
    "universe.com",
    "dice.fm",
    "seetickets.com",
)
_BOOKING_PATH_DENY_FRAGMENTS: tuple[str, ...] = (
    "/_nuxt/",
    "/_next/",
    "/static/",
    "/assets/",
    ".css",
    ".js",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
    "policy",
    "privacy",
    "terms",
    "refund",
    "cookie",
    "faq",
    "contact",
    "careers",
    "gift-card",
    "/seasons/",
    "/hospitality/",
)
_HUB_NON_RACE_SLUG_TOKENS: tuple[str, ...] = (
    "launch",
    "livery",
    "exhibition",
    "fan-zone",
    "fan-festival",
    "fan-fest",
    "showrun",
    "pop-up",
    "popup",
    "arcade",
    "watch-party",
    "watch-parties",
    "unveil",
    "f1-the-show",
    "w50",
    "live-event",
    "experience",
)
_JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
_TITLE_TAG_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_HREF_RE = re.compile(r'href=["\']([^"\']+)["\']', re.I)
_P_TAG_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.I | re.S)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_ISO_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _clean_html_text(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html_lib.unescape(_HTML_TAG_RE.sub(" ", raw))
    return _WHITESPACE_RE.sub(" ", unescaped).strip()


def _extract_meta_content(html: str, *, prop: str | None = None, name: str | None = None) -> str:
    attr = f'property=["\']{re.escape(prop)}["\']' if prop else f'name=["\']{re.escape(name or "")}["\']'
    patterns = (
        re.compile(rf"<meta[^>]+{attr}[^>]+content=[\"']([^\"']+)[\"']", re.I),
        re.compile(rf"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+{attr}", re.I),
    )
    for pat in patterns:
        m = pat.search(html)
        if m:
            return _clean_html_text(m.group(1))
    return ""


def _extract_json_ld_objects(html: str) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for raw in _JSON_LD_RE.findall(html):
        text = raw.strip()
        if not text:
            continue
        try:
            parsed = json.loads(text)
        except ValueError:
            continue
        stack = parsed if isinstance(parsed, list) else [parsed]
        for item in stack:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                objects.extend(g for g in graph if isinstance(g, dict))
            else:
                objects.append(item)
    return objects


def _extract_clean_paragraphs(html: str, *, max_paragraphs: int = 6) -> list[str]:
    cleaned_html = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.I | re.S)
    out: list[str] = []
    for raw_p in _P_TAG_RE.findall(cleaned_html):
        txt = _clean_html_text(raw_p)
        if len(txt) < 35:
            continue
        lower = txt.lower()
        if any(skip in lower for skip in ("cookie", "sign in", "subscribe", "javascript", "all rights reserved")):
            continue
        out.append(txt)
        if len(out) >= max_paragraphs:
            break
    return out


def _parse_iso_date_prefix(raw: Any) -> date | None:
    if not isinstance(raw, str):
        return None
    m = _ISO_DATE_PREFIX_RE.match(raw.strip())
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _extract_booking_url(html: str, page_url: str) -> str | None:
    page_host = (urlsplit(page_url).hostname or "").lower()
    candidates: list[tuple[int, str]] = []
    seen: set[str] = set()
    for raw_href in _HREF_RE.findall(html):
        href = html_lib.unescape(raw_href).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        resolved = urljoin(page_url, href)
        if not resolved.startswith("https://") or resolved in seen:
            continue
        seen.add(resolved)
        parts = urlsplit(resolved)
        host = (parts.hostname or "").lower()
        path_lower = f"{parts.path}?{parts.query}".lower()
        if not host or host in _BOOKING_EXCLUDED_HOSTS:
            continue
        if any(deny in path_lower for deny in _BOOKING_PATH_DENY_FRAGMENTS):
            continue
        score = 0
        if host == page_host and ("/booking/" in path_lower or path_lower.rstrip("/").endswith("/book") or "/tickets" in path_lower):
            score = 3
        elif any(host == th or host.endswith(f".{th}") for th in _BOOKING_TRUSTED_HOSTS):
            score = 2
        elif host.startswith(("booking.", "tickets.", "ticketing.")) and is_official_non_aggregator_url(resolved):
            score = 1
        if score <= 0:
            continue
        try:
            norm = validate_ssrf_url(resolved, require_https=True)
        except SourcePolicyError:
            continue
        candidates.append((score, norm))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: -pair[0])
    return candidates[0][1]


def discover_hub_event_links(
    html: str,
    hub_url: str,
    *,
    path_prefix: str,
    max_links: int = 6,
) -> list[str]:
    """Discover same-host official article links whose slug contains non-race event keywords."""
    hub_host = (urlsplit(hub_url).hostname or "").lower()
    found: list[str] = []
    seen: set[str] = set()
    for raw_href in _HREF_RE.findall(html):
        href = html_lib.unescape(raw_href).strip()
        if not href:
            continue
        resolved = urljoin(hub_url, href)
        parts = urlsplit(resolved)
        if parts.scheme.lower() != "https" or (parts.hostname or "").lower() != hub_host:
            continue
        if not parts.path.startswith(path_prefix):
            continue
        clean_url = f"https://{parts.netloc}{parts.path}"
        if clean_url in seen:
            continue
        slug_lower = parts.path.lower()
        if not any(tok in slug_lower for tok in _HUB_NON_RACE_SLUG_TOKENS):
            continue
        try:
            norm = validate_ssrf_url(clean_url, require_https=True)
        except SourcePolicyError:
            continue
        seen.add(clean_url)
        found.append(norm)
        if len(found) >= max_links:
            break
    return found


_KNOWN_F1_DRIVERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Alex Albon", re.compile(r"\bAlex(?:ander)?\s+Albon\b", re.I)),
    ("Carlos Sainz", re.compile(r"\bCarlos\s+Sainz\b", re.I)),
    ("Lewis Hamilton", re.compile(r"\bLewis\s+Hamilton\b", re.I)),
    ("Charles Leclerc", re.compile(r"\bCharles\s+Leclerc\b", re.I)),
    ("Max Verstappen", re.compile(r"\bMax\s+Verstappen\b", re.I)),
    ("Lando Norris", re.compile(r"\bLando\s+Norris\b", re.I)),
    ("Oscar Piastri", re.compile(r"\bOscar\s+Piastri\b", re.I)),
    ("George Russell", re.compile(r"\bGeorge\s+Russell\b", re.I)),
    ("Kimi Antonelli", re.compile(r"\b(?:Andrea\s+)?Kimi\s+Antonelli\b", re.I)),
    ("Fernando Alonso", re.compile(r"\bFernando\s+Alonso\b", re.I)),
    ("Lance Stroll", re.compile(r"\bLance\s+Stroll\b", re.I)),
    ("Pierre Gasly", re.compile(r"\bPierre\s+Gasly\b", re.I)),
    ("Esteban Ocon", re.compile(r"\bEsteban\s+Ocon\b", re.I)),
    ("Ollie Bearman", re.compile(r"\b(?:Ollie|Oliver)\s+Bearman\b", re.I)),
    ("Liam Lawson", re.compile(r"\bLiam\s+Lawson\b", re.I)),
    ("Isack Hadjar", re.compile(r"\bIsack\s+Hadjar\b", re.I)),
    ("Gabriel Bortoleto", re.compile(r"\bGabriel\s+Bortoleto\b", re.I)),
    ("Nico Hulkenberg", re.compile(r"\bNico\s+H[uü]lkenberg\b", re.I)),
    ("Valtteri Bottas", re.compile(r"\bValtteri\s+Bottas\b", re.I)),
    ("Sergio Perez", re.compile(r"\bSergio\s+P[eé]rez\b", re.I)),
)


def extract_f1_drivers(text: str) -> tuple[str, ...]:
    """Extract explicitly mentioned F1 driver names from event text (never fabricated)."""
    if not text:
        return ()
    return tuple(name for name, pat in _KNOWN_F1_DRIVERS if pat.search(text))


def infer_booking_status(text: str, booking_url: str | None) -> str:
    """Infer booking status strictly from explicit page text cues + booking_url presence."""
    lower = (text or "").lower()
    if re.search(r"\b(?:sold\s+out|tickets?\s+sold\s+out|fully\s+booked)\b", lower):
        return "sold_out"
    if re.search(r"\b(?:join\s+(?:the\s+)?waitlist|waitlist\s+open)\b", lower):
        return "waitlist"
    if re.search(r"\b(?:booking\s+closed|registration\s+closed|sales\s+ended)\b", lower):
        return "closed"
    if re.search(r"\b(?:tickets?\s+(?:now\s+)?re-?opened|extra\s+tickets?\s+released)\b", lower):
        return "open"
    return "open" if booking_url else "unknown"


def _parse_iso_datetime_aware(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if "T" not in cleaned:
        return None
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except ValueError:
        return None


async def extract_official_event_from_html(
    html: str,
    page_url: str,
    *,
    source_id: str,
    publisher: str,
    precision_filter: NonRacePrecisionFilter,
    enable_llm: bool = False,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[LiveDiscoveredEvent | None, tuple[str, ...]]:
    """Extract a structured non-race F1 event from a live official HTML page (zero fabrication)."""
    ld_objects = _extract_json_ld_objects(html)

    ld_title: str | None = None
    ld_desc: str | None = None
    ld_venue: str | None = None
    ld_city: str | None = None
    ld_country: str | None = None
    ld_start: date | None = None
    ld_end: date | None = None
    ld_starts_at: str | None = None
    ld_pub_date: date | None = None
    ld_pub_iso: str | None = None
    ld_booking: str | None = None
    ld_poster: str | None = None
    ld_lat: float | None = None
    ld_lon: float | None = None
    has_ld_event = False
    has_ld_venue_business = False

    for obj in ld_objects:
        raw_type = obj.get("@type")
        types = raw_type if isinstance(raw_type, list) else ([raw_type] if isinstance(raw_type, str) else [])
        type_set = {str(t).lower() for t in types}
        if "event" in type_set:
            has_ld_event = True
            ld_title = ld_title or _clean_html_text(str(obj.get("name") or ""))
            ld_desc = ld_desc or _clean_html_text(str(obj.get("description") or ""))
            ld_start = ld_start or _parse_iso_date_prefix(obj.get("startDate"))
            ld_end = ld_end or _parse_iso_date_prefix(obj.get("endDate"))
            ld_starts_at = ld_starts_at or _parse_iso_datetime_aware(obj.get("startDate"))
            loc = obj.get("location")
            if isinstance(loc, dict):
                ld_venue = ld_venue or _clean_html_text(str(loc.get("name") or ""))
                addr = loc.get("address")
                if isinstance(addr, dict):
                    ld_city = ld_city or _clean_html_text(str(addr.get("addressLocality") or ""))
                    ld_country = ld_country or _clean_html_text(str(addr.get("addressCountry") or ""))
            offers = obj.get("offers")
            offer_obj = offers[0] if isinstance(offers, list) and offers else offers
            if isinstance(offer_obj, dict) and isinstance(offer_obj.get("url"), str):
                ld_booking = ld_booking or offer_obj["url"].strip()
        elif type_set & {"entertainmentbusiness", "localbusiness", "place", "sportsactivitylocation"}:
            has_ld_venue_business = True
            ld_venue = ld_venue or _clean_html_text(str(obj.get("name") or ""))
            addr = obj.get("address")
            if isinstance(addr, dict):
                ld_city = ld_city or _clean_html_text(str(addr.get("addressLocality") or ""))
                ld_country = ld_country or _clean_html_text(str(addr.get("addressCountry") or ""))
            geo = obj.get("geo")
            if isinstance(geo, dict):
                try:
                    lat_v = float(geo["latitude"])
                    lon_v = float(geo["longitude"])
                    if -90.0 <= lat_v <= 90.0 and -180.0 <= lon_v <= 180.0:
                        ld_lat, ld_lon = lat_v, lon_v
                except (KeyError, TypeError, ValueError):
                    pass
        elif type_set & {"newsarticle", "article"}:
            ld_title = ld_title or _clean_html_text(str(obj.get("headline") or ""))
            ld_desc = ld_desc or _clean_html_text(str(obj.get("description") or ""))
            raw_dp = obj.get("datePublished")
            if isinstance(raw_dp, str) and not ld_pub_date:
                ld_pub_date = _parse_iso_date_prefix(raw_dp)
                ld_pub_iso = raw_dp.strip()

        if not ld_poster:
            img = obj.get("image")
            if isinstance(img, str) and img.startswith("https://"):
                ld_poster = img.strip()
            elif isinstance(img, dict) and isinstance(img.get("url"), str) and img["url"].startswith("https://"):
                ld_poster = img["url"].strip()
            elif isinstance(img, list) and img and isinstance(img[0], str) and img[0].startswith("https://"):
                ld_poster = img[0].strip()

    og_title = _extract_meta_content(html, prop="og:title")
    og_desc = _extract_meta_content(html, prop="og:description") or _extract_meta_content(html, name="description")
    og_image = _extract_meta_content(html, prop="og:image")
    title_match = _TITLE_TAG_RE.search(html)
    html_title = _clean_html_text(title_match.group(1)) if title_match else ""

    title = (ld_title or og_title or html_title or "").strip()
    if not title:
        return None, ("empty_title",)
    # Trim trailing duplicate site suffix like " | F1® Arcade"
    title = re.sub(r"\s*\|\s*F1®?\s*Arcade$", "", title, flags=re.I).strip() or title

    paragraphs = _extract_clean_paragraphs(html, max_paragraphs=5)
    summary = (ld_desc or og_desc or (paragraphs[0] if paragraphs else "") or "").strip()
    filter_body = " ".join(part for part in (summary, *paragraphs[:4]) if part)

    flt = await precision_filter.evaluate(
        title,
        filter_body,
        url=page_url,
        organizer=publisher,
        published_date=ld_pub_date,
        enable_llm=enable_llm,
        http_client=http_client,
    )
    if not flt.accepted:
        return None, flt.filter_reasons

    # Prefer JSON-LD startDate; otherwise explicit date extracted from article/event body.
    # For evergreen venue pages (EntertainmentBusiness/LocalBusiness with no Event JSON-LD),
    # keep start_date/end_date honestly None rather than grabbing holiday/promo copy dates.
    if has_ld_venue_business and not has_ld_event:
        start_d = None
        end_d = None
    else:
        start_d = ld_start or flt.start_date
        end_d = ld_end or flt.end_date
        if end_d is not None and start_d is not None and end_d < start_d:
            end_d = start_d

    booking_url = ld_booking if (ld_booking and ld_booking.startswith("https://")) else _extract_booking_url(html, page_url)
    poster_url = ld_poster or (og_image if og_image.startswith("https://") else None)
    city = ld_city or flt.city
    booking_status = infer_booking_status(f"{title} {filter_body}", booking_url)
    drivers = extract_f1_drivers(f"{title} {filter_body}")
    lifecycle = "cancelled" if re.search(r"\b(?:event\s+cancelled|cancelled\s+due\s+to)\b", f"{title} {summary}", re.I) else (
        "postponed" if re.search(r"\b(?:event\s+postponed|postponed\s+to)\b", f"{title} {summary}", re.I) else "scheduled"
    )
    if lifecycle == "cancelled":
        booking_url = None
        booking_status = "closed"

    return (
        LiveDiscoveredEvent(
            origin="official_poll",
            source_id=source_id,
            publisher=publisher,
            title=title[:240],
            source_url=page_url,
            official_announcement_url=sanitize_official_announcement_url(page_url),
            booking_url=booking_url,
            event_kind=flt.event_kind,
            activity_category=flt.activity_category,
            city=city,
            country=ld_country or None,
            venue=ld_venue or None,
            start_date=start_d.isoformat() if start_d else None,
            end_date=end_d.isoformat() if end_d else None,
            starts_at=ld_starts_at,
            drivers=drivers,
            booking_status=booking_status,
            lifecycle=lifecycle,
            confidence=max(flt.confidence, 0.85),
            summary=summary[:1000] if summary else None,
            published_at=ld_pub_iso,
            filter_reasons=flt.filter_reasons,
            matched_f1_signals=flt.matched_f1_signals,
            matched_activity_signals=flt.matched_activity_signals,
            latitude=ld_lat,
            longitude=ld_lon,
            poster_url=poster_url,
        ),
        (),
    )


async def poll_official_event_pages(
    pages: Sequence[OfficialEventPageSpec],
    *,
    http_state: dict[str, dict[str, str]],
    precision_filter: NonRacePrecisionFilter,
    scheduler: AdaptiveScheduler | None = None,
    enable_llm: bool = False,
    max_concurrency: int = 6,
    timeout_seconds: float = 12.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[list[LiveDiscoveredEvent], OfficialPollSummary]:
    """Poll first-party allowlisted official HTML event pages & hubs with conditional GET."""
    summary = OfficialPollSummary(sources_attempted=len(pages))
    if not pages:
        return [], summary

    sem = asyncio.Semaphore(max_concurrency)

    async def _fetch_conditional(
        client: httpx.AsyncClient, url: str
    ) -> tuple[int | None, str | None, str, dict[str, str], str | None, float | None]:
        prohibited, reason = is_prohibited_source(url=url)
        if prohibited:
            return None, None, url, {}, f"prohibited:{reason}", None
        try:
            norm = validate_ssrf_url(url, require_https=True)
        except SourcePolicyError as exc:
            return None, None, url, {}, f"ssrf:{exc}", None
        if not is_official_non_aggregator_url(norm):
            return None, None, norm, {}, "non_allowlisted_host", None

        async with sem:
            headers = {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            }
            prev = http_state.get(norm) or {}
            if prev.get("etag"):
                headers["If-None-Match"] = prev["etag"]
            if prev.get("last_modified"):
                headers["If-Modified-Since"] = prev["last_modified"]
            try:
                resp = await client.get(norm, headers=headers)
            except httpx.HTTPError as exc:
                return None, None, norm, {}, type(exc).__name__, None

            cache_hdrs: dict[str, str] = {}
            if resp.headers.get("etag"):
                cache_hdrs["etag"] = resp.headers["etag"]
            if resp.headers.get("last-modified"):
                cache_hdrs["last_modified"] = resp.headers["last-modified"]
            final_url = str(resp.url) if str(resp.url).startswith("https://") else norm
            retry_after = _parse_retry_after_seconds(resp.headers.get("retry-after"), max_delay=86400.0)
            if resp.status_code == 304:
                return 304, None, final_url, cache_hdrs, None, None
            if resp.status_code == 429:
                return 429, None, final_url, cache_hdrs, "rate_limited_429", retry_after
            if resp.status_code != 200:
                return resp.status_code, None, final_url, cache_hdrs, f"http_{resp.status_code}", retry_after
            return 200, resp.text, final_url, cache_hdrs, None, None

    discovered: list[LiveDiscoveredEvent] = []
    seen_urls: set[str] = set()

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds, connect=8.0),
        follow_redirects=True,
        max_redirects=5,
        transport=transport,
    ) as client:
        for spec in pages:
            spec_host = (urlsplit(spec.url).hostname or "").lower()
            if scheduler is not None:
                due, _skip_reason = scheduler.is_source_due(spec.source_id, host=spec_host)
                if not due:
                    summary.sources_skipped_adaptive += 1
                    continue

            status, body, final_url, cache_hdrs, err, retry_after = await _fetch_conditional(client, spec.url)
            if cache_hdrs:
                http_state.setdefault(spec.url, {}).update(cache_hdrs)
            if status == 304:
                summary.sources_304 += 1
                if scheduler is not None:
                    scheduler.record_poll_result(spec.source_id, host=spec_host, status="not_modified")
                continue
            if status == 429:
                summary.sources_failed += 1
                summary.errors.append(f"{spec.source_id}:rate_limited_429")
                if scheduler is not None:
                    scheduler.record_rate_limit_429(
                        spec.source_id, host=spec_host, retry_after_seconds=retry_after
                    )
                continue
            if err is not None or status != 200 or body is None:
                summary.sources_failed += 1
                if err:
                    summary.errors.append(f"{spec.source_id}:{err}")
                if scheduler is not None:
                    scheduler.record_poll_result(
                        spec.source_id, host=spec_host, status="failed", error_code=err or "http_error"
                    )
                continue
            summary.sources_200 += 1

            if spec.page_kind == "hub":
                hub_found = 0
                article_urls = discover_hub_event_links(
                    body,
                    final_url,
                    path_prefix=spec.article_path_prefix or "/",
                    max_links=spec.max_discovered_links,
                )
                for art_url in article_urls:
                    if art_url in seen_urls:
                        continue
                    a_status, a_body, a_final, a_cache, a_err, a_ra = await _fetch_conditional(client, art_url)
                    if a_cache:
                        http_state.setdefault(art_url, {}).update(a_cache)
                    if a_status == 304:
                        summary.sources_304 += 1
                        continue
                    if a_status == 429:
                        summary.sources_failed += 1
                        summary.errors.append(f"{spec.source_id}:rate_limited_429")
                        if scheduler is not None:
                            scheduler.record_rate_limit_429(
                                spec.source_id, host=spec_host, retry_after_seconds=a_ra
                            )
                        break
                    if a_err is not None or a_status != 200 or a_body is None:
                        summary.sources_failed += 1
                        if a_err:
                            summary.errors.append(f"{spec.source_id}:{a_err}")
                        continue
                    summary.raw_items_fetched += 1
                    ev, rej = await extract_official_event_from_html(
                        a_body,
                        a_final,
                        source_id=spec.source_id,
                        publisher=spec.publisher,
                        precision_filter=precision_filter,
                        enable_llm=enable_llm,
                        http_client=client,
                    )
                    if ev is None:
                        summary.filtered_noise_count += 1
                        for r in rej:
                            summary.rejection_breakdown[r] = summary.rejection_breakdown.get(r, 0) + 1
                        continue
                    seen_urls.add(a_final)
                    discovered.append(ev)
                    hub_found += 1
                if scheduler is not None:
                    scheduler.record_poll_result(
                        spec.source_id,
                        host=spec_host,
                        status="success" if hub_found > 0 else "not_modified",
                        events_found=hub_found,
                    )
                continue

            # Direct official event/venue page
            summary.raw_items_fetched += 1
            ev, rej = await extract_official_event_from_html(
                body,
                final_url,
                source_id=spec.source_id,
                publisher=spec.publisher,
                precision_filter=precision_filter,
                enable_llm=enable_llm,
                http_client=client,
            )
            if ev is None:
                summary.filtered_noise_count += 1
                for r in rej:
                    summary.rejection_breakdown[r] = summary.rejection_breakdown.get(r, 0) + 1
                if scheduler is not None:
                    scheduler.record_poll_result(spec.source_id, host=spec_host, status="not_modified")
                continue
            if ev.source_url not in seen_urls:
                seen_urls.add(ev.source_url)
                discovered.append(ev)
            if scheduler is not None:
                scheduler.record_poll_result(
                    spec.source_id,
                    host=spec_host,
                    status="success",
                    events_found=1,
                    imminent_booking=ev.booking_status in {"open", "waitlist"},
                )

    summary.accepted_count = len(discovered)
    return discovered, summary


async def refresh_imminent_watchlist(
    target_url: str,
    *,
    http_state: dict[str, dict[str, str]],
    precision_filter: NonRacePrecisionFilter,
    web_parser: WebEventParser,
    max_watchlist: int = 10,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[list[LiveDiscoveredEvent], dict[str, Any]]:
    """Query target Paddock API for imminent/undated/active-booking events and re-check URLs."""
    today = datetime.now(UTC).date()
    horizon = today + timedelta(days=30)
    stats: dict[str, Any] = {
        "watchlist_candidates": 0,
        "refreshed_200": 0,
        "refreshed_304": 0,
        "refreshed_failed": 0,
        "updates_extracted": 0,
    }
    updates: list[LiveDiscoveredEvent] = []

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(12.0, connect=8.0),
        follow_redirects=True,
        max_redirects=5,
        transport=transport,
    ) as client:
        try:
            resp = await client.get(f"{target_url}/v1/events", params={"limit": 50})
            if resp.status_code != 200:
                stats["api_error"] = f"http_{resp.status_code}"
                return [], stats
            items = resp.json().get("items") or []
        except (httpx.HTTPError, ValueError) as exc:
            stats["api_error"] = type(exc).__name__
            return [], stats

        watch_urls: list[tuple[str, str, str]] = []
        for ev in items:
            if not isinstance(ev, dict) or ev.get("kind") == "race_weekend":
                continue
            lifecycle = str(ev.get("lifecycle") or "scheduled")
            if lifecycle in {"cancelled", "completed"}:
                continue
            raw_sd = ev.get("start_date")
            is_imminent = raw_sd is None
            if isinstance(raw_sd, str):
                try:
                    sd = date.fromisoformat(raw_sd)
                    is_imminent = today - timedelta(days=1) <= sd <= horizon
                except ValueError:
                    is_imminent = True
            b_status = str(ev.get("booking_status") or "unknown")
            if not (is_imminent or b_status in {"announced", "open", "waitlist"}):
                continue
            ann = ev.get("official_announcement_url") or ev.get("booking_url")
            if not isinstance(ann, str) or not ann.startswith("https://"):
                continue
            try:
                norm = validate_ssrf_url(ann, require_https=True)
            except SourcePolicyError:
                continue
            watch_urls.append((str(ev.get("id") or ""), str(ev.get("title") or ""), norm))
            if len(watch_urls) >= max_watchlist:
                break

        stats["watchlist_candidates"] = len(watch_urls)
        for ev_id, ev_title, url in watch_urls:
            headers = {"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"}
            prev = http_state.get(url) or {}
            if prev.get("etag"):
                headers["If-None-Match"] = prev["etag"]
            if prev.get("last_modified"):
                headers["If-Modified-Since"] = prev["last_modified"]
            try:
                page = await client.get(url, headers=headers)
            except httpx.HTTPError:
                stats["refreshed_failed"] += 1
                continue
            if page.headers.get("etag"):
                http_state.setdefault(url, {})["etag"] = page.headers["etag"]
            if page.headers.get("last-modified"):
                http_state.setdefault(url, {})["last_modified"] = page.headers["last-modified"]
            if page.status_code == 304:
                stats["refreshed_304"] += 1
                continue
            if page.status_code != 200:
                stats["refreshed_failed"] += 1
                continue
            stats["refreshed_200"] += 1
            try:
                parsed = web_parser.parse(page.text, url, content_type=page.headers.get("content-type", ""))
            except Exception:  # noqa: BLE001
                continue
            for pev in parsed[:1]:
                title = (pev.title or ev_title).strip()
                flt = precision_filter.evaluate_stage1(title, pev.summary or "", url=url)
                if not flt.accepted:
                    continue
                updates.append(
                    LiveDiscoveredEvent(
                        origin="watchlist_refresh",
                        source_id=f"watchlist-{ev_id[:12]}",
                        publisher=pev.organizer or (urlsplit(url).hostname or "official"),
                        title=title[:240],
                        source_url=url,
                        official_announcement_url=sanitize_official_announcement_url(url),
                        booking_url=pev.booking_url or flt.booking_url,
                        event_kind=flt.event_kind,
                        activity_category=flt.activity_category,
                        city=flt.city or pev.region,
                        venue=pev.venue,
                        start_date=(pev.start_date or flt.start_date).isoformat()
                        if (pev.start_date or flt.start_date)
                        else None,
                        end_date=(pev.end_date or flt.end_date).isoformat()
                        if (pev.end_date or flt.end_date)
                        else None,
                        booking_status=pev.booking_status.value,
                        lifecycle=pev.lifecycle.value,
                        confidence=flt.confidence,
                        summary=pev.summary,
                        published_at=None,
                        filter_reasons=flt.filter_reasons,
                    )
                )
        stats["updates_extracted"] = len(updates)
    return updates, stats


def _parse_retry_after_seconds(header_val: str | None, *, max_delay: float = 5.0) -> float | None:
    if not header_val:
        return None
    raw = header_val.strip()
    if not raw:
        return None
    try:
        secs = float(raw)
        if secs >= 0:
            return min(max_delay, secs)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        delta = (dt.astimezone(UTC) - datetime.now(UTC)).total_seconds()
        return min(max_delay, max(0.0, delta))
    except (TypeError, ValueError, OverflowError):
        return None


async def _post_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str],
    max_attempts: int = 3,
    base_backoff_seconds: float = 0.5,
    max_backoff_seconds: float = 5.0,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tuple[httpx.Response | None, str | None, int]:
    """POST JSON with bounded exponential backoff on 429/5xx/transient timeouts."""
    attempts_used = 0
    last_error: str | None = None
    last_response: httpx.Response | None = None

    for attempt in range(max(1, max_attempts)):
        attempts_used = attempt + 1
        try:
            resp = await client.post(url, json=payload, headers=headers)
            last_response = resp
        except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
            last_error = type(exc).__name__
            if attempt + 1 < max_attempts:
                delay = min(max_backoff_seconds, base_backoff_seconds * (2**attempt))
                await sleep_fn(delay)
                continue
            return None, last_error, attempts_used
        except httpx.HTTPError as exc:
            return None, type(exc).__name__, attempts_used

        if resp.status_code in RETRYABLE_HTTP_STATUSES and attempt + 1 < max_attempts:
            retry_after = _parse_retry_after_seconds(
                resp.headers.get("retry-after"), max_delay=max_backoff_seconds
            )
            delay = (
                retry_after
                if retry_after is not None
                else min(max_backoff_seconds, base_backoff_seconds * (2**attempt))
            )
            await sleep_fn(delay)
            continue

        return resp, None, attempts_used

    return last_response, last_error, attempts_used


async def push_to_paddock_api(
    *,
    target_url: str,
    bearer_token: str,
    producer_source_id: str,
    events: Sequence[LiveDiscoveredEvent],
    started_at: datetime,
    finished_at: datetime,
    total_raw_fetched: int,
    acquisition_error_code: str | None = None,
    unchanged_skipped: int = 0,
    max_retries: int = 3,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Submit observations with 429/5xx retries and emit a zero-event-capable heartbeat."""
    new_count = 0
    updated_count = 0
    needs_review_count = 0
    unchanged_count = 0
    retry_count = 0
    obs_errors: list[str] = []
    receipts: list[dict[str, Any]] = []

    headers_base = {
        "Authorization": f"Bearer {bearer_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=8.0),
        follow_redirects=False,
        transport=transport,
    ) as client:
        for ev in events:
            payload, idem_key = ev.to_observation_payload(
                producer_source_id=producer_source_id,
                observed_at=finished_at,
            )
            resp, err, attempts = await _post_json_with_retry(
                client,
                f"{target_url}/v1/observations",
                payload=payload,
                headers={**headers_base, "Idempotency-Key": idem_key},
                max_attempts=max_retries,
                sleep_fn=sleep_fn,
            )
            retry_count += max(0, attempts - 1)
            if err is not None or resp is None:
                obs_errors.append(f"{payload['external_key']}:{err or 'transport_error'}")
                continue
            if resp.status_code in {200, 201, 202}:
                body = resp.json()
                state = str(body.get("state") or "")
                if state == "applied":
                    new_count += 1
                elif state == "needs_review":
                    needs_review_count += 1
                else:
                    unchanged_count += 1
                receipts.append(
                    {
                        "external_key": payload["external_key"],
                        "observation_id": body.get("observation_id"),
                        "state": state,
                        "event_id": body.get("event_id"),
                    }
                )
            else:
                obs_errors.append(f"{payload['external_key']}:http_{resp.status_code}")

        run_id = f"radar-{uuid.uuid4().hex[:16]}"
        duration_ms = max(0, int((finished_at - started_at).total_seconds() * 1000))
        effective_unchanged = unchanged_count + max(0, unchanged_skipped)
        error_code: str | None = None
        if acquisition_error_code:
            run_status = "failed"
            error_code = acquisition_error_code
        elif obs_errors:
            run_status = "failed"
            error_code = "observation_delivery_error"
        elif not events:
            run_status = "not_modified"
        else:
            run_status = "success"
        run_payload: dict[str, Any] = {
            "source_id": producer_source_id,
            "status": run_status,
            "started_at": started_at.astimezone(UTC).isoformat(),
            "finished_at": finished_at.astimezone(UTC).isoformat(),
            "fetched_count": total_raw_fetched,
            "new_events_count": new_count,
            "updated_events_count": updated_count,
            "unchanged_count": effective_unchanged,
            "duration_ms": duration_ms,
            "checkpoint": {
                "run_id": run_id,
                "submitted": len(receipts),
                "needs_review_count": needs_review_count,
                "unchanged_skipped": max(0, unchanged_skipped),
                "retries": retry_count,
                "errors": len(obs_errors),
            },
        }
        if error_code is not None:
            run_payload["error_code"] = error_code
        run_idem = f"radar-run-{run_id}"
        heartbeat: dict[str, Any] = {"run_id": run_id, "status": "not_sent"}
        hb_resp, hb_err, hb_attempts = await _post_json_with_retry(
            client,
            f"{target_url}/v1/producer-runs",
            payload=run_payload,
            headers={**headers_base, "Idempotency-Key": run_idem},
            max_attempts=max_retries,
            sleep_fn=sleep_fn,
        )
        retry_count += max(0, hb_attempts - 1)
        if hb_err is not None or hb_resp is None:
            heartbeat["status"] = f"error:{hb_err or 'transport_error'}"
        else:
            heartbeat["http_status"] = hb_resp.status_code
            if hb_resp.status_code in {200, 201, 202}:
                heartbeat["status"] = "accepted"
                heartbeat["receipt"] = hb_resp.json()
            else:
                heartbeat["status"] = "rejected"

    return {
        "source_id": producer_source_id,
        "attempted_count": len(events),
        "submitted_count": len(receipts),
        "failed_count": len(obs_errors),
        "new_events_count": new_count,
        "updated_events_count": updated_count,
        "needs_review_count": needs_review_count,
        "unchanged_count": unchanged_count,
        "retry_count": retry_count,
        "observation_errors": obs_errors[:25],
        "receipts": receipts,
        "heartbeat": heartbeat,
    }


def _from_active_event(ev: ActiveDiscoveredEvent) -> LiveDiscoveredEvent:
    flt = ev.filter_result
    return LiveDiscoveredEvent(
        origin="active_search",
        source_id=f"active-{ev.search_provider}-{ev.query_id}",
        publisher=ev.publisher,
        title=ev.title,
        source_url=ev.source_url,
        official_announcement_url=sanitize_official_announcement_url(ev.source_url),
        booking_url=ev.booking_url or flt.booking_url,
        event_kind=flt.event_kind,
        activity_category=flt.activity_category,
        city=flt.city,
        venue=ev.venue,
        start_date=flt.start_date.isoformat() if flt.start_date else None,
        end_date=flt.end_date.isoformat() if flt.end_date else None,
        booking_status="unknown",
        lifecycle="scheduled",
        confidence=flt.confidence,
        summary=ev.summary,
        published_at=ev.published_at,
        filter_reasons=flt.filter_reasons,
        matched_f1_signals=flt.matched_f1_signals,
        matched_activity_signals=flt.matched_activity_signals,
        corroborating_urls=ev.corroborating_urls,
        article_count=ev.article_count,
    )


async def run_live_radar_cycle(
    *,
    dry_run: bool = True,
    max_sources: int = 16,
    include_active_search: bool = True,
    target_url: str | None = None,
    bearer_token: str | None = None,
    producer_source_id: str = DEFAULT_PRODUCER_SOURCE_ID,
    official_source_id: str = DEFAULT_OFFICIAL_SOURCE_ID,
    verified_sources_path: Path = DEFAULT_VERIFIED_SOURCES,
    official_event_pages: Sequence[OfficialEventPageSpec] | None = None,
    state_file: Path | None = None,
    state_db: Path | None = None,
    enable_llm: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Execute one full live radar cycle and return a structured evidence report dict."""
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()

    resolved_news_sid = producer_source_id.strip() or DEFAULT_PRODUCER_SOURCE_ID
    resolved_official_sid = official_source_id.strip() or DEFAULT_OFFICIAL_SOURCE_ID

    validated_target: str | None = None
    if target_url:
        validated_target = validate_target_api_url(target_url)

    http_state = _load_http_state(state_file)
    precision_filter = NonRacePrecisionFilter()
    web_parser = WebEventParser()
    scheduler: AdaptiveScheduler | None = AdaptiveScheduler(state_db) if state_db is not None else None
    change_tracker: ChangeTracker | None = ChangeTracker(state_db) if state_db is not None else None

    try:
        all_events: list[LiveDiscoveredEvent] = []
        seen_global: set[str] = set()

        def _append_unique(items: Sequence[LiveDiscoveredEvent]) -> None:
            for ev in items:
                key = f"{ev.title.lower()[:100]}|{urlsplit(ev.source_url).netloc.lower()}"
                if key in seen_global or ev.source_url in seen_global:
                    continue
                seen_global.add(key)
                seen_global.add(ev.source_url)
                all_events.append(ev)

        # (a) Active News-RSS unknown-event search
        active_summary: ActiveSearchRunSummary | None = None
        if include_active_search:
            collector = ActiveNewsRssCollector(
                precision_filter=precision_filter,
                enable_llm=enable_llm,
                transport=transport,
            )
            active_items, active_summary = await collector.collect()
            _append_unique([_from_active_event(it) for it in active_items])

        # (b) Official verified RSS/JSON-LD/HTML source polling
        official_sources = load_verified_official_sources(
            verified_sources_path, max_sources=max_sources
        )
        official_items, official_summary = await poll_official_sources(
            official_sources,
            http_state=http_state,
            precision_filter=precision_filter,
            web_parser=web_parser,
            enable_llm=enable_llm,
            transport=transport,
        )
        _append_unique(official_items)

        # (b2) First-party official HTML event pages & hub discovery (allowlisted hosts only)
        resolved_official_pages: Sequence[OfficialEventPageSpec]
        if official_event_pages is not None:
            resolved_official_pages = official_event_pages
        elif verified_sources_path == DEFAULT_VERIFIED_SOURCES:
            resolved_official_pages = DEFAULT_OFFICIAL_EVENT_PAGES
        else:
            resolved_official_pages = ()

        page_items, official_pages_summary = await poll_official_event_pages(
            resolved_official_pages,
            http_state=http_state,
            precision_filter=precision_filter,
            scheduler=scheduler,
            enable_llm=enable_llm,
            transport=transport,
        )
        _append_unique(page_items)

        # (c) Imminent-event watchlist refresh
        watchlist_stats: dict[str, Any] = {"skipped": True}
        if validated_target:
            watch_items, watchlist_stats = await refresh_imminent_watchlist(
                validated_target,
                http_state=http_state,
                precision_filter=precision_filter,
                web_parser=web_parser,
                transport=transport,
            )
            _append_unique(watch_items)

        _save_http_state(state_file, http_state)

        # (c2) Continuous Change-Tracking diff evaluation (preserves external_key, skips no-ops)
        change_stats: dict[str, Any] = {
            "enabled": change_tracker is not None,
            "new_events": 0,
            "revisions": 0,
            "unchanged_skipped": 0,
        }
        evaluated_events: list[LiveDiscoveredEvent] = []
        unchanged_skipped_urls: set[str] = set()
        if change_tracker is not None:
            for ev in all_events:
                decision = change_tracker.evaluate_event(
                    canonical_key=ev.source_url,
                    default_external_key=ev.default_external_key(),
                    source_url=ev.source_url,
                    title=ev.title,
                    state=ev.to_tracked_state(),
                )
                tagged = replace(
                    ev,
                    external_key_override=decision.external_key,
                    change_action=decision.action,
                )
                evaluated_events.append(tagged)
                if decision.action == "new":
                    change_stats["new_events"] += 1
                elif decision.action == "revision":
                    change_stats["revisions"] += 1
                else:
                    change_stats["unchanged_skipped"] += 1
                    unchanged_skipped_urls.add(ev.source_url)
            all_events = evaluated_events
            change_stats.update(change_tracker.snapshot_summary())

        scheduler_stats: dict[str, Any] = (
            {"enabled": True, **scheduler.snapshot_summary()}
            if scheduler is not None
            else {"enabled": False}
        )

        finished_at = datetime.now(UTC)
        active_raw = active_summary.raw_items_fetched if active_summary else 0
        official_raw = official_summary.raw_items_fetched + official_pages_summary.raw_items_fetched
        total_raw = active_raw + official_raw
        total_noise = (
            (active_summary.filtered_noise_count if active_summary else 0)
            + official_summary.filtered_noise_count
            + official_pages_summary.filtered_noise_count
        )

        # Detect total lane acquisition failure (never mask broken scraping as green not_modified)
        news_acq_err: str | None = None
        if active_summary is not None and active_summary.feeds_succeeded == 0 and active_summary.feeds_failed > 0:
            news_acq_err = "all_news_feeds_failed"

        official_acq_err: str | None = None
        off_ok = (
            official_summary.sources_200
            + official_summary.sources_304
            + official_pages_summary.sources_200
            + official_pages_summary.sources_304
            + official_pages_summary.sources_skipped_adaptive
        )
        off_fail = official_summary.sources_failed + official_pages_summary.sources_failed
        if (official_sources or resolved_official_pages) and off_ok == 0 and off_fail > 0:
            official_acq_err = "all_official_sources_failed"

        # (d) Lane-routed delivery & per-lane heartbeats when pushing live
        delivery: dict[str, Any] = {"mode": "dry_run", "pushed": False}
        if validated_target and not dry_run:
            if not bearer_token or not bearer_token.strip():
                raise RuntimeError("Missing producer bearer token for live push (set --token-env secret)")
            token_clean = bearer_token.strip()
            submittable = [
                ev for ev in all_events if ev.source_url not in unchanged_skipped_urls
            ]
            official_lane_events = [
                ev
                for ev in submittable
                if ev.origin in {"official_poll", "watchlist_refresh"}
                and is_official_non_aggregator_url(ev.source_url)
            ]
            news_lane_events = [ev for ev in submittable if ev not in official_lane_events]

            lanes: list[tuple[str, list[LiveDiscoveredEvent], int, str | None, int]] = []
            if include_active_search or news_lane_events or resolved_news_sid == resolved_official_sid:
                lanes.append((resolved_news_sid, news_lane_events, active_raw, news_acq_err, 0))
            if (official_sources or resolved_official_pages or official_lane_events) and resolved_official_sid != resolved_news_sid:
                lanes.append(
                    (
                        resolved_official_sid,
                        official_lane_events,
                        official_raw,
                        official_acq_err,
                        change_stats["unchanged_skipped"],
                    )
                )
            if not lanes:
                lanes.append((resolved_news_sid, [], total_raw, news_acq_err, 0))

            lane_results: dict[str, dict[str, Any]] = {}
            for lane_sid, lane_events, lane_raw, lane_acq_err, lane_skipped in lanes:
                lane_results[lane_sid] = await push_to_paddock_api(
                    target_url=validated_target,
                    bearer_token=token_clean,
                    producer_source_id=lane_sid,
                    events=lane_events,
                    started_at=started_at,
                    finished_at=finished_at,
                    total_raw_fetched=lane_raw,
                    acquisition_error_code=lane_acq_err,
                    unchanged_skipped=lane_skipped,
                    transport=transport,
                )

            primary = next(iter(lane_results.values()))
            delivery = {
                "mode": "live_push",
                "pushed": True,
                "attempted_count": sum(r["attempted_count"] for r in lane_results.values()),
                "submitted_count": sum(r["submitted_count"] for r in lane_results.values()),
                "failed_count": sum(r["failed_count"] for r in lane_results.values()),
                "new_events_count": sum(r["new_events_count"] for r in lane_results.values()),
                "updated_events_count": sum(r["updated_events_count"] for r in lane_results.values()),
                "needs_review_count": sum(r["needs_review_count"] for r in lane_results.values()),
                "unchanged_count": sum(r["unchanged_count"] for r in lane_results.values()),
                "retry_count": sum(r["retry_count"] for r in lane_results.values()),
                "observation_errors": [
                    err for r in lane_results.values() for err in r["observation_errors"]
                ][:25],
                "heartbeat": primary["heartbeat"],
                "lanes": lane_results,
            }

        elapsed = max(0.001, time.perf_counter() - t0)
        return {
            "schema_version": "paddock-live-radar-cycle-v2",
            "dry_run": dry_run,
            "started_at": started_at.isoformat().replace("+00:00", "Z"),
            "finished_at": finished_at.isoformat().replace("+00:00", "Z"),
            "elapsed_seconds": round(elapsed, 3),
            "totals": {
                "raw_items_fetched": total_raw,
                "filtered_noise_rejected": total_noise,
                "unique_verified_non_race_events": len(all_events),
            },
            "active_search": active_summary.to_dict() if active_summary else {"enabled": False},
            "official_poll": official_summary.to_dict(),
            "official_pages": official_pages_summary.to_dict(),
            "adaptive_scheduler": scheduler_stats,
            "change_tracker": change_stats,
            "watchlist_refresh": watchlist_stats,
            "delivery": delivery,
            "discovered_events": [ev.to_dict() for ev in all_events],
        }
    finally:
        if scheduler is not None:
            scheduler.close()
        if change_tracker is not None:
            change_tracker.close()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one Paddock v2 live non-race intelligence cycle.")
    parser.add_argument("--dry-run", action="store_true", help="Read-only public GETs; zero POST writes.")
    parser.add_argument("--max-sources", type=int, default=16, help="Max verified official sources to poll.")
    parser.add_argument(
        "--include-active-search",
        action="store_true",
        help="Run live Google News RSS + Bing News RSS active unknown-event search.",
    )
    parser.add_argument(
        "--target-url",
        default=os.environ.get("PADDOCK_API_BASE_URL", "").strip() or None,
        help="Optional Paddock API base URL for watchlist refresh and live push.",
    )
    parser.add_argument(
        "--token-env",
        default="PADDOCK_PRODUCER_TOKEN",
        help="Environment variable name holding Bearer token for live push (never logged).",
    )
    parser.add_argument(
        "--source-id",
        default=resolve_default_source_id(
            "PADDOCK_OPEN_WEB_SOURCE_ID", DEFAULT_PRODUCER_SOURCE_ID
        ),
        help="Producer source_id used for active news-RSS search observations/heartbeats.",
    )
    parser.add_argument(
        "--official-source-id",
        default=resolve_default_source_id(
            "PADDOCK_OFFICIAL_WEB_SOURCE_ID", DEFAULT_OFFICIAL_SOURCE_ID
        ),
        help="Producer source_id used for verified first-party official-host polls/heartbeats.",
    )
    parser.add_argument(
        "--verified-sources",
        type=Path,
        default=DEFAULT_VERIFIED_SOURCES,
        help="Path to verified-active-sources.json.",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=None,
        help="Optional JSON file persisting ETag/Last-Modified conditional-GET cache.",
    )
    parser.add_argument(
        "--state-db",
        type=Path,
        default=None,
        help="Optional SQLite DB persisting adaptive polling intervals, 429 backoffs & event change-tracking snapshots.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional output path for structured JSON run report.",
    )
    parser.add_argument(
        "--enable-llm",
        action="store_true",
        default=os.environ.get("PADDOCK_ENABLE_LLM_FILTER", "").strip().lower() in {"1", "true"},
        help="Enable optional Stage 2 LLM filter when API key env var is set.",
    )
    return parser.parse_args(argv)


_FATAL_DELIVERY_STATUSES = frozenset({401, 403, 404})
_FATAL_ERROR_SUFFIXES = (":http_401", ":http_403", ":http_404")


def evaluate_delivery_exit_code(report: dict[str, Any]) -> tuple[int, list[str]]:
    """Return (exit_code, failure_reasons) for a completed live radar cycle report.

    In non-dry-run live-push mode, returns exit code 1 if:
      - any lane's POST /v1/producer-runs heartbeat fails (non-2xx / not accepted), OR
      - observations were attempted (>0) and all failed, OR
      - any 401/403/404 auth or routing error occurred.
    """
    if report.get("dry_run"):
        return 0, []
    delivery = report.get("delivery") or {}
    if delivery.get("mode") != "live_push":
        return 0, []

    lanes_raw = delivery.get("lanes")
    lanes: dict[str, dict[str, Any]] = (
        lanes_raw
        if isinstance(lanes_raw, dict) and lanes_raw
        else {"default": delivery}
    )

    reasons: list[str] = []
    for lane_id, lane in lanes.items():
        hb = lane.get("heartbeat") or {}
        hb_status = hb.get("status")
        hb_http = hb.get("http_status")
        if hb_http in _FATAL_DELIVERY_STATUSES:
            reasons.append(f"auth_or_routing_error:{lane_id}:heartbeat_http_{hb_http}")
        if hb_status != "accepted" or hb_http not in {200, 201, 202}:
            reasons.append(f"heartbeat_failed:{lane_id}:{hb_status or hb_http}")

        obs_errors = [str(e) for e in (lane.get("observation_errors") or ())]
        for err in obs_errors:
            if any(err.endswith(suf) for suf in _FATAL_ERROR_SUFFIXES):
                reasons.append(f"auth_or_routing_error:{lane_id}:{err}")
                break

        attempted = int(
            lane.get("attempted_count", int(lane.get("submitted_count", 0)) + len(obs_errors))
        )
        failed = int(lane.get("failed_count", len(obs_errors)))
        if attempted > 0 and failed >= attempted:
            reasons.append(f"all_observations_failed:{lane_id}:{failed}/{attempted}")

    return (1 if reasons else 0), reasons


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    token = os.environ.get(args.token_env, "").strip() or None

    if not args.dry_run and args.target_url and not token:
        print(
            json.dumps(
                {
                    "error": "missing_producer_token",
                    "message": (
                        f"Environment variable {args.token_env!r} is not configured for live push. "
                        "Configure repository secret or pass --dry-run."
                    ),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2

    report = asyncio.run(
        run_live_radar_cycle(
            dry_run=bool(args.dry_run),
            max_sources=max(0, int(args.max_sources)),
            include_active_search=bool(args.include_active_search),
            target_url=args.target_url,
            bearer_token=token,
            producer_source_id=str(args.source_id or "").strip() or DEFAULT_PRODUCER_SOURCE_ID,
            official_source_id=str(args.official_source_id or "").strip()
            or DEFAULT_OFFICIAL_SOURCE_ID,
            verified_sources_path=args.verified_sources,
            state_file=args.state_file,
            state_db=args.state_db,
            enable_llm=bool(args.enable_llm),
        )
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.report_json is not None:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(rendered + "\n", encoding="utf-8")

    exit_code, failure_reasons = evaluate_delivery_exit_code(report)
    summary_out = {
        "dry_run": report["dry_run"],
        "elapsed_seconds": report["elapsed_seconds"],
        "totals": report["totals"],
        "active_search": report["active_search"],
        "official_poll": report["official_poll"],
        "delivery": report["delivery"],
        "delivery_failures": failure_reasons,
    }
    print(json.dumps(summary_out, indent=2, ensure_ascii=False))
    if exit_code != 0:
        print(
            json.dumps({"error": "delivery_failed", "reasons": failure_reasons}, indent=2),
            file=sys.stderr,
        )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
