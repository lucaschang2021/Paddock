"""Three-Line Global Source Discovery: Line A (Instagram), Line B (Official/Circuits/Museums),
Line C (Open Web Search, Sponsors, Ticketing, RSS/iCal/Sitemaps) & Candidate Registry Builder.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote_plus, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from scrapling.parser import Selector

from acquirers.discovery.growth_engine import (
    BROWSER_DYNAMIC_ENABLED,
    CandidateSourceRecord,
    SourcePolicyError,
    check_dns_ssrf,
    is_prohibited_source,
    make_source_id,
    validate_ssrf_url,
)
from acquirers.discovery.non_race_filter import NonRaceFilterResult, NonRacePrecisionFilter
from acquirers.discovery.rss_ical_discovery import (
    is_f1_relevant_text,
    parse_rss_atom_feed,
)

_SEARCH_OUTBOUND_SKIP_HOSTS: frozenset[str] = frozenset(
    {
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "www.googletagmanager.com",
        "www.google-analytics.com",
        "schema.org",
        "www.w3.org",
        "onetrust.com",
        "www.onetrust.com",
        "cookiepedia.co.uk",
        "policies.google.com",
    }
)


@dataclass(frozen=True, slots=True)
class OpenWebSearchQuery:
    """Structured open-web search query template for Line C global event discovery."""

    query_id: str
    query: str
    region: str
    target_categories: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OutboundCandidateLink:
    """An outbound organizer/ticketing/social link extracted from an HTML page."""

    url: str
    anchor_text: str
    platform_hint: str


def build_global_search_queries() -> tuple[OpenWebSearchQuery, ...]:
    """Generate Line C global search queries covering all 7 WP-5 non-race categories."""
    return (
        OpenWebSearchQuery(
            query_id="q-driver-appearances-global",
            query=(
                '"Formula 1" ("driver appearance" OR "meet and greet" OR "fan forum") 2026 OR 2027'
            ),
            region="global",
            target_categories=("driver_appearance",),
        ),
        OpenWebSearchQuery(
            query_id="q-team-fanzones-gp",
            query=(
                '"F1 Fan Zone" OR "Fan Festival" '
                '("Silverstone" OR "Yas Marina" OR "Singapore" OR "Melbourne" OR "Las Vegas")'
            ),
            region="global",
            target_categories=("team_fan_event",),
        ),
        OpenWebSearchQuery(
            query_id="q-sponsor-activations",
            query=(
                '("PUMA" OR "TAG Heuer" OR "Heineken" OR "LEGO" OR "Pirelli" OR "KitKat") '
                '"Formula 1" ("activation" OR "experience" OR "pop-up")'
            ),
            region="global",
            target_categories=("sponsor_activation",),
        ),
        OpenWebSearchQuery(
            query_id="q-f1-popup-stores",
            query=(
                '"Formula 1" ("pop-up store" OR "capsule collection" OR "merch drop") '
                '("London" OR "Miami" OR "Tokyo" OR "Shanghai")'
            ),
            region="global",
            target_categories=("popup_store",),
        ),
        OpenWebSearchQuery(
            query_id="q-f1-exhibition-tour",
            query='"F1 Exhibition" OR "Formula 1 Exhibition" tickets dates 2026 2027',
            region="global",
            target_categories=("f1_exhibition",),
        ),
        OpenWebSearchQuery(
            query_id="q-f1-arcade-watchparty",
            query=(
                '"F1 Arcade" ("Watch Party" OR "Grand Prix" OR "London" OR "Boston" '
                'OR "Washington" OR "Denver" OR "Las Vegas")'
            ),
            region="uk_us",
            target_categories=("f1_arcade_event",),
        ),
        OpenWebSearchQuery(
            query_id="q-motorsport-museums-collab",
            query=(
                '("motorsport museum" OR "Silverstone Museum" OR "Petersen" '
                'OR "Ferrari Museum") "Formula 1" exhibition'
            ),
            region="global",
            target_categories=("themed_exhibition_collab",),
        ),
        OpenWebSearchQuery(
            query_id="q-f1-showrun-global",
            query='"Formula 1" ("Showrun" OR "Show Run" OR "Fan Festival" OR "Pop-Up")',
            region="global",
            target_categories=("team_fan_event", "popup_store"),
        ),
        OpenWebSearchQuery(
            query_id="q-zh-f1-popup-carnival",
            query='F1 (快闪 OR 快闪店 OR 车迷嘉年华 OR 车迷活动 OR 联名首发)',
            region="zh",
            target_categories=("popup_store", "team_fan_event"),
        ),
        OpenWebSearchQuery(
            query_id="q-zh-f1-exhibition-watchparty",
            query='F1 (展览 OR 主题展 OR 观赛派对 OR 车手见面会)',
            region="zh",
            target_categories=("f1_exhibition", "driver_appearance"),
        ),
        OpenWebSearchQuery(
            query_id="q-jp-f1-events",
            query='F1 (展示 OR ポップアップ OR ファンイベント OR ファンフェスティバル)',
            region="jp",
            target_categories=("f1_exhibition", "team_fan_event", "popup_store"),
        ),
        OpenWebSearchQuery(
            query_id="q-it-f1-events",
            query='"Formula 1" (mostra OR "fan zone" OR "fan festival" OR pop-up OR Milano)',
            region="it",
            target_categories=("f1_exhibition", "team_fan_event"),
        ),
        OpenWebSearchQuery(
            query_id="q-de-f1-events",
            query='"Formel 1" (Ausstellung OR "Fan Zone" OR Pop-up OR Showrun)',
            region="de",
            target_categories=("f1_exhibition", "team_fan_event"),
        ),
        OpenWebSearchQuery(
            query_id="q-es-f1-events",
            query='"Formula 1" (exposicion OR "fan zone" OR "watch party" OR Madrid)',
            region="es",
            target_categories=("f1_exhibition", "team_fan_event", "f1_arcade_event"),
        ),
    )


_ACTIVE_SEARCH_UA = "PaddockRadarDiscoveryBot/2.0 (+https://github.com/lucaschang2021/Paddock)"

_ALLOWLISTED_ENRICH_HOST_SUFFIXES: tuple[str, ...] = (
    "formula1.com",
    "fia.com",
    "f1exhibition.com",
    "f1arcade.com",
    "f1experiences.com",
    "williamsf1.com",
    "mclaren.com",
    "mercedesamgf1.com",
    "redbullracing.com",
    "redbull.com",
    "ferrari.com",
    "astonmartinf1.com",
    "alpinef1.com",
    "haasf1team.com",
    "silverstonemuseum.co.uk",
    "silverstone.co.uk",
    "yasmarinacircuit.com",
    "singaporegp.sg",
    "f1lasvegasgp.com",
    "grandprix.com.au",
    "suzukacircuit.jp",
    "petersen.org",
    "goodwood.com",
    "eventbrite.com",
    "eventbrite.co.uk",
    "feverup.com",
    "universe.com",
    "dice.fm",
)


@dataclass(frozen=True, slots=True)
class ActiveDiscoveredEvent:
    """Verified non-race F1 activity discovered via live active open-web RSS search."""

    title: str
    source_url: str
    publisher: str
    query_id: str
    search_provider: str  # "google_news_rss" | "bing_news_rss"
    published_at: str | None
    summary: str | None
    filter_result: NonRaceFilterResult
    venue: str | None = None
    booking_url: str | None = None
    json_ld_enriched: bool = False
    corroborating_urls: tuple[str, ...] = ()
    article_count: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "source_url": self.source_url,
            "publisher": self.publisher,
            "query_id": self.query_id,
            "search_provider": self.search_provider,
            "published_at": self.published_at,
            "summary": self.summary,
            "venue": self.venue,
            "booking_url": self.booking_url or self.filter_result.booking_url,
            "json_ld_enriched": self.json_ld_enriched,
            "corroborating_urls": list(self.corroborating_urls),
            "article_count": self.article_count,
            "filter": self.filter_result.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class ActiveSearchRunSummary:
    """Telemetry summary for one live active open-web RSS search cycle."""

    started_at: str
    finished_at: str
    elapsed_seconds: float
    queries_executed: int
    feeds_succeeded: int
    feeds_failed: int
    raw_items_fetched: int
    filtered_noise_count: int
    duplicates_dropped: int
    accepted_count: int
    json_ld_enriched_count: int
    rejection_breakdown: dict[str, int] = field(default_factory=dict)
    feed_errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "queries_executed": self.queries_executed,
            "feeds_succeeded": self.feeds_succeeded,
            "feeds_failed": self.feeds_failed,
            "raw_items_fetched": self.raw_items_fetched,
            "filtered_noise_count": self.filtered_noise_count,
            "duplicates_dropped": self.duplicates_dropped,
            "accepted_count": self.accepted_count,
            "json_ld_enriched_count": self.json_ld_enriched_count,
            "rejection_breakdown": dict(self.rejection_breakdown),
            "feed_errors": list(self.feed_errors),
        }


def build_google_news_rss_url(
    query: str, *, region: str = "global", recency_days: int | None = 30
) -> str:
    """Construct a $0 public Google News RSS search URL with optional recency operator."""
    q_text = query.strip()
    if recency_days is not None and recency_days > 0 and "when:" not in q_text.lower():
        q_text = f"{q_text} when:{recency_days}d"
    encoded = quote_plus(q_text)
    locale_map = {
        "zh": "hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
        "jp": "hl=ja&gl=JP&ceid=JP:ja",
        "it": "hl=it&gl=IT&ceid=IT:it",
        "de": "hl=de&gl=DE&ceid=DE:de",
        "es": "hl=es&gl=ES&ceid=ES:es",
    }
    locale = locale_map.get(region, "hl=en-US&gl=US&ceid=US:en")
    return f"https://news.google.com/rss/search?q={encoded}&{locale}"


def _parse_rss_pub_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip()
    try:
        return parsedate_to_datetime(cleaned).astimezone(UTC).date()
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).astimezone(UTC).date()
    except ValueError:
        return None


_SEMANTIC_SIGNATURE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("f1-exhibition", re.compile(r"\b(?:f1®?|formula\s*(?:1|one)®?)\s+exhibition\b|F1展览", re.IGNORECASE)),
    ("williams-w50", re.compile(r"\b(?:w50\s+live|williams\s+f1\s+50th)\b", re.IGNORECASE)),
    ("williams-fanzone", re.compile(r"\bwilliams\b.*\bfan\s*zone\b", re.IGNORECASE)),
    ("f1-live-festival", re.compile(r"\b(?:f1\s+live|all\s+22\s+drivers.*fan\s+festival)\b", re.IGNORECASE)),
    ("red-bull-showrun", re.compile(r"\bred\s+bull\b.*\bshow\s*run\b", re.IGNORECASE)),
    ("f1-arcade", re.compile(r"\bf1\s+arcade\b", re.IGNORECASE)),
    ("silverstone-ascari", re.compile(r"\bsilverstone\s+museum\b.*\bascari\b", re.IGNORECASE)),
    ("tommy-cadillac-popup", re.compile(r"tommy\s+hilfiger.*cadillac|凯迪拉克.*快闪", re.IGNORECASE)),
    ("shanghai-sports-museum", re.compile(r"上海体育博物馆.*F1", re.IGNORECASE)),
    ("melbourne-fed-square", re.compile(r"\bfed(?:eration)?\s+square\b", re.IGNORECASE)),
    ("puma-popup", re.compile(r"\bpuma\b.*(?:pop-?up|快闪)", re.IGNORECASE)),
    ("lego-f1", re.compile(r"\blego\b.*(?:f1|formula\s+1)", re.IGNORECASE)),
)

_SEMANTIC_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "this", "that", "from", "into", "over", "will",
        "comes", "coming", "returns", "return", "brings", "bringing", "opens", "open",
        "announces", "announced", "official", "formula", "grand", "prix", "event",
        "events", "new", "more", "your", "here", "what", "when", "where", "guide",
        "tickets", "dates", "free", "live", "fans", "fan", "all",
    }
)


def compute_semantic_event_cluster_key(
    title: str,
    *,
    city: str | None,
    activity_category: str,
) -> str:
    """Compute a deterministic semantic cluster key to collapse multi-article duplicates."""
    city_part = (city or "global").strip().lower()
    for sig, pat in _SEMANTIC_SIGNATURE_RULES:
        if pat.search(title):
            return f"{city_part}|{sig}"
    tokens = [
        tok
        for tok in re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", title.lower())
        if tok not in _SEMANTIC_STOPWORDS
    ]
    core = "-".join(sorted(dict.fromkeys(tokens))[:3]) or title.lower()[:40]
    return f"{city_part}|{activity_category}|{core}"


def deduplicate_semantic_events(
    events: Sequence[ActiveDiscoveredEvent],
) -> tuple[list[ActiveDiscoveredEvent], int]:
    """Collapse duplicate articles covering the same real-world event, preserving corroboration."""
    clusters: dict[str, list[ActiveDiscoveredEvent]] = {}
    order: list[str] = []
    for ev in events:
        key = compute_semantic_event_cluster_key(
            ev.title,
            city=ev.filter_result.city,
            activity_category=ev.filter_result.activity_category,
        )
        if key not in clusters:
            clusters[key] = []
            order.append(key)
        clusters[key].append(ev)

    merged: list[ActiveDiscoveredEvent] = []
    dropped = 0
    for key in order:
        group = clusters[key]
        if len(group) == 1:
            merged.append(group[0])
            continue
        dropped += len(group) - 1
        # Rank best representative: non-aggregator > dated > venue > confidence
        ranked = sorted(
            group,
            key=lambda e: (
                0 if "news.google.com" in e.source_url else 1,
                1 if e.filter_result.start_date is not None else 0,
                1 if e.venue else 0,
                e.filter_result.confidence,
            ),
            reverse=True,
        )
        best = ranked[0]
        corroborating = tuple(
            dict.fromkeys(e.source_url for e in ranked[1:] if e.source_url != best.source_url)
        )
        best_venue = best.venue or next((e.venue for e in ranked if e.venue), None)
        best_booking = best.booking_url or next((e.booking_url for e in ranked if e.booking_url), None)
        merged.append(
            replace(
                best,
                venue=best_venue,
                booking_url=best_booking,
                corroborating_urls=corroborating,
                article_count=len(group),
            )
        )
    return merged, dropped


def build_bing_news_rss_url(query: str, *, region: str = "global") -> str:
    """Construct a $0 public Bing News RSS search URL for EN or ZH queries."""
    encoded = quote_plus(query.strip())
    if region == "zh":
        return f"https://www.bing.com/news/search?q={encoded}&format=rss&setlang=zh-CN&cc=CN"
    return f"https://www.bing.com/news/search?q={encoded}&format=rss&setlang=en-US"


def _unwrap_search_redirect_url(raw_url: str) -> str:
    """Extract real target HTTPS URL from Bing News apiclick wrappers when present."""
    cleaned = raw_url.strip()
    parsed = urlsplit(cleaned)
    host = (parsed.hostname or "").lower()
    if host.endswith("bing.com") and "apiclick" in parsed.path.lower():
        qs = parse_qs(parsed.query)
        target = (qs.get("url") or qs.get("r") or [""])[0].strip()
        if target.startswith("https://"):
            return target
    return cleaned


def _split_google_news_title(raw_title: str) -> tuple[str, str | None]:
    """Split Google News RSS 'Headline - Publisher' into (clean_title, publisher)."""
    if " - " in raw_title:
        head, tail = raw_title.rsplit(" - ", 1)
        if len(head.strip()) >= 8 and 1 <= len(tail.strip()) <= 80:
            return head.strip(), tail.strip()
    return raw_title.strip(), None


def _is_allowlisted_enrich_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if not host:
        return False
    return any(host == s or host.endswith(f".{s}") for s in _ALLOWLISTED_ENRICH_HOST_SUFFIXES)


def _extract_json_ld_event_enrichment(html: str, url: str) -> tuple[str | None, str | None]:
    """Extract (venue, booking_url) from schema.org/Event JSON-LD on allowlisted official pages."""
    sel = Selector(html, url=url)
    for script in sel.css('script[type="application/ld+json"]'):
        raw_json = "".join(str(t) for t in script.css("::text").getall()).strip()
        if not raw_json:
            continue
        try:
            loaded = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        queue: list[Any] = loaded if isinstance(loaded, list) else [loaded]
        while queue:
            node = queue.pop(0)
            if isinstance(node, list):
                queue.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            graph = node.get("@graph")
            if isinstance(graph, list):
                queue.extend(graph)
            raw_type = node.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            if not any(isinstance(t, str) and "event" in t.lower() for t in types):
                continue
            venue: str | None = None
            loc = node.get("location")
            if isinstance(loc, dict) and loc.get("name"):
                venue = " ".join(str(loc["name"]).split())[:200]
            elif isinstance(loc, str) and loc.strip():
                venue = " ".join(loc.split())[:200]
            booking_url: str | None = None
            offers = node.get("offers")
            offer = offers[0] if isinstance(offers, list) and offers else offers
            if isinstance(offer, dict) and offer.get("url"):
                cand_b = urljoin(url, str(offer["url"]).strip())
                if cand_b.startswith("https://") and len(cand_b) <= 2048:
                    booking_url = cand_b
            if venue or booking_url:
                return venue, booking_url
    return None, None


class ActiveNewsRssCollector:
    """Live $0 active unknown-event search over Google News RSS & Bing News RSS."""

    def __init__(
        self,
        *,
        precision_filter: NonRacePrecisionFilter | None = None,
        providers: tuple[str, ...] = ("google_news_rss", "bing_news_rss"),
        max_concurrency: int = 8,
        request_timeout_seconds: float = 12.0,
        recency_days: int | None = 30,
        max_article_age_days: int | None = 45,
        as_of_date: date | None = None,
        enrich_allowlisted_json_ld: bool = True,
        max_json_ld_fetches: int = 8,
        allow_fake_ip_tun: bool = True,
        enable_llm: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._filter = precision_filter or NonRacePrecisionFilter()
        self._providers = providers
        self._max_concurrency = max_concurrency
        self._timeout = request_timeout_seconds
        self._recency_days = recency_days
        self._max_article_age_days = max_article_age_days
        self._as_of_date = as_of_date
        self._enrich_json_ld = enrich_allowlisted_json_ld
        self._max_json_ld_fetches = max_json_ld_fetches
        self._allow_fake_ip_tun = allow_fake_ip_tun
        self._enable_llm = enable_llm
        self._transport = transport
        self._robots_cache: dict[str, RobotFileParser | None] = {}

    async def _robots_allows(self, client: httpx.AsyncClient, url: str) -> bool:
        parsed = urlsplit(url)
        origin = urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), "", "", ""))
        if origin not in self._robots_cache:
            robots_url = f"{origin}/robots.txt"
            try:
                resp = await client.get(
                    robots_url,
                    headers={"User-Agent": _ACTIVE_SEARCH_UA, "Accept": "text/plain,*/*"},
                )
                if resp.status_code in {401, 403, 429} or resp.status_code >= 500:
                    self._robots_cache[origin] = None
                    return False
                if resp.status_code in {404, 410}:
                    rp = RobotFileParser()
                    rp.parse(["User-agent: *", "Allow: /"])
                    self._robots_cache[origin] = rp
                else:
                    rp = RobotFileParser()
                    rp.set_url(robots_url)
                    rp.parse(resp.text.splitlines())
                    self._robots_cache[origin] = rp
            except httpx.HTTPError:
                self._robots_cache[origin] = None
                return False
        cached = self._robots_cache[origin]
        return cached is not None and cached.can_fetch(_ACTIVE_SEARCH_UA, url)

    async def _try_enrich_json_ld(
        self, client: httpx.AsyncClient, url: str
    ) -> tuple[str | None, str | None]:
        if not _is_allowlisted_enrich_host(url):
            return None, None
        try:
            norm = validate_ssrf_url(url, require_https=True)
        except SourcePolicyError:
            return None, None
        host = (urlsplit(norm).hostname or "").lower()
        dns_ok, _ = await asyncio.to_thread(
            check_dns_ssrf, host, allow_fake_ip_tun=self._allow_fake_ip_tun
        )
        if not dns_ok:
            return None, None
        if not await self._robots_allows(client, norm):
            return None, None
        try:
            resp = await client.get(
                norm,
                headers={"User-Agent": _ACTIVE_SEARCH_UA, "Accept": "text/html,*/*;q=0.8"},
            )
            if resp.status_code != 200:
                return None, None
            return _extract_json_ld_event_enrichment(resp.text, str(resp.url))
        except httpx.HTTPError:
            return None, None

    async def collect(
        self,
        queries: Sequence[OpenWebSearchQuery] | None = None,
        *,
        max_items_per_feed: int = 20,
    ) -> tuple[list[ActiveDiscoveredEvent], ActiveSearchRunSummary]:
        """Fetch live search RSS feeds, apply 2-stage NonRacePrecisionFilter, deduplicate."""
        active_queries = tuple(queries) if queries is not None else build_global_search_queries()
        started_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        t0 = time.perf_counter()

        tasks_spec: list[tuple[OpenWebSearchQuery, str, str]] = []
        for q in active_queries:
            if "google_news_rss" in self._providers:
                tasks_spec.append(
                    (
                        q,
                        "google_news_rss",
                        build_google_news_rss_url(
                            q.query, region=q.region, recency_days=self._recency_days
                        ),
                    )
                )
            if "bing_news_rss" in self._providers:
                tasks_spec.append(
                    (q, "bing_news_rss", build_bing_news_rss_url(q.query, region=q.region))
                )

        sem = asyncio.Semaphore(self._max_concurrency)
        host_sems: dict[str, asyncio.Semaphore] = {}

        def _host_sem(url: str) -> asyncio.Semaphore:
            h = (urlsplit(url).hostname or "_").lower()
            s = host_sems.get(h)
            if s is None:
                s = asyncio.Semaphore(2)
                host_sems[h] = s
            return s

        async def _fetch_feed(
            client: httpx.AsyncClient,
            q: OpenWebSearchQuery,
            provider: str,
            feed_url: str,
        ) -> tuple[OpenWebSearchQuery, str, list[Any], str | None]:
            async with sem, _host_sem(feed_url):
                try:
                    resp = await client.get(
                        feed_url,
                        headers={
                            "User-Agent": _ACTIVE_SEARCH_UA,
                            "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
                        },
                    )
                    if resp.status_code != 200:
                        return q, provider, [], f"{provider}:{q.query_id}:http_{resp.status_code}"
                    parsed = parse_rss_atom_feed(resp.text, str(resp.url))
                    return q, provider, list(parsed.items[:max_items_per_feed]), None
                except (httpx.HTTPError, ValueError) as exc:
                    return q, provider, [], f"{provider}:{q.query_id}:{type(exc).__name__}"

        timeout = httpx.Timeout(self._timeout, connect=8.0)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            max_redirects=5,
            transport=self._transport,
        ) as client:
            feed_results = await asyncio.gather(
                *(_fetch_feed(client, q, prov, url) for q, prov, url in tasks_spec)
            )

            feeds_succeeded = 0
            feeds_failed = 0
            feed_errors: list[str] = []
            raw_items_fetched = 0
            filtered_noise_count = 0
            duplicates_dropped = 0
            rejection_breakdown: dict[str, int] = {}
            seen_keys: set[str] = set()
            accepted: list[ActiveDiscoveredEvent] = []
            json_ld_fetches = 0
            json_ld_enriched_count = 0

            for q, provider, items, err in feed_results:
                if err is not None:
                    feeds_failed += 1
                    feed_errors.append(err)
                    continue
                feeds_succeeded += 1
                for item in items:
                    raw_items_fetched += 1
                    unwrapped = _unwrap_search_redirect_url(item.url)
                    prohibited, _ = is_prohibited_source(url=unwrapped)
                    if prohibited:
                        filtered_noise_count += 1
                        rejection_breakdown["prohibited_domain"] = (
                            rejection_breakdown.get("prohibited_domain", 0) + 1
                        )
                        continue
                    try:
                        norm_url = validate_ssrf_url(unwrapped, require_https=False)
                    except SourcePolicyError as exc:
                        filtered_noise_count += 1
                        rejection_breakdown[exc.code] = rejection_breakdown.get(exc.code, 0) + 1
                        continue

                    clean_title, inferred_pub = _split_google_news_title(item.title)
                    dedup_key = f"{clean_title.lower()[:120]}|{urlsplit(norm_url).netloc.lower()}"
                    if dedup_key in seen_keys or norm_url in seen_keys:
                        duplicates_dropped += 1
                        continue

                    pub_date = _parse_rss_pub_date(item.published_at)
                    effective_as_of = self._as_of_date or datetime.now(UTC).date()
                    flt = await self._filter.evaluate(
                        clean_title,
                        item.summary or "",
                        url=norm_url,
                        organizer=inferred_pub or "",
                        published_date=pub_date,
                        as_of_date=effective_as_of,
                        max_article_age_days=self._max_article_age_days,
                        enable_llm=self._enable_llm,
                        http_client=client,
                    )
                    if not flt.accepted:
                        filtered_noise_count += 1
                        for r in flt.filter_reasons:
                            rejection_breakdown[r] = rejection_breakdown.get(r, 0) + 1
                        continue

                    seen_keys.add(dedup_key)
                    seen_keys.add(norm_url)

                    venue: str | None = None
                    booking_url: str | None = flt.booking_url
                    enriched = False
                    if (
                        self._enrich_json_ld
                        and json_ld_fetches < self._max_json_ld_fetches
                        and _is_allowlisted_enrich_host(norm_url)
                    ):
                        json_ld_fetches += 1
                        v_ld, b_ld = await self._try_enrich_json_ld(client, norm_url)
                        if v_ld or b_ld:
                            venue = v_ld
                            booking_url = b_ld or booking_url
                            enriched = True
                            json_ld_enriched_count += 1

                    accepted.append(
                        ActiveDiscoveredEvent(
                            title=clean_title[:240],
                            source_url=norm_url,
                            publisher=inferred_pub or (urlsplit(norm_url).hostname or provider),
                            query_id=q.query_id,
                            search_provider=provider,
                            published_at=item.published_at,
                            summary=item.summary,
                            filter_result=flt,
                            venue=venue,
                            booking_url=booking_url,
                            json_ld_enriched=enriched,
                        )
                    )

        accepted, semantic_dups = deduplicate_semantic_events(accepted)
        duplicates_dropped += semantic_dups
        finished_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        summary = ActiveSearchRunSummary(
            started_at=started_iso,
            finished_at=finished_iso,
            elapsed_seconds=max(0.001, time.perf_counter() - t0),
            queries_executed=len(tasks_spec),
            feeds_succeeded=feeds_succeeded,
            feeds_failed=feeds_failed,
            raw_items_fetched=raw_items_fetched,
            filtered_noise_count=filtered_noise_count,
            duplicates_dropped=duplicates_dropped,
            accepted_count=len(accepted),
            json_ld_enriched_count=json_ld_enriched_count,
            rejection_breakdown=rejection_breakdown,
            feed_errors=tuple(feed_errors),
        )
        return accepted, summary


def extract_outbound_organizer_links(html: str, source_url: str) -> list[OutboundCandidateLink]:
    """Extract outbound organizer, ticketing, and social links while enforcing hard denylist."""
    if not html.strip():
        return []
    sel = Selector(html, url=source_url)
    source_host = (urlsplit(source_url).hostname or "").lower()
    seen: set[str] = set()
    results: list[OutboundCandidateLink] = []

    for anchor in sel.css("a[href]"):
        href = str(anchor.attrib.get("href", "")).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        joined = urljoin(source_url, href)
        prohibited, _ = is_prohibited_source(url=joined)
        if prohibited:
            continue
        try:
            norm = validate_ssrf_url(joined, require_https=False)
        except SourcePolicyError:
            continue

        parsed = urlsplit(norm)
        host = (parsed.hostname or "").lower()
        if host in _SEARCH_OUTBOUND_SKIP_HOSTS:
            continue
        if host == source_host and not any(
            tok in parsed.path.lower() for tok in (".ics", "/rss", "/feed", "sitemap")
        ):
            continue
        if norm in seen:
            continue

        text = " ".join(str(t) for t in anchor.css("::text").getall())
        clean_text = " ".join(text.split())[:120]
        lowered_all = f"{norm} {clean_text}".lower()

        platform_hint = "web"
        if "instagram.com" in host:
            platform_hint = "instagram"
        elif any(
            t in host
            for t in ("eventbrite.", "feverup.", "universe.com", "dice.fm", "ticketmaster.")
        ):
            platform_hint = "ticketing"
        elif parsed.path.lower().endswith(".ics"):
            platform_hint = "ical"
        elif any(tok in parsed.path.lower() for tok in ("/feed", "/rss", "atom.xml")):
            platform_hint = "rss"

        if platform_hint in {"ticketing", "ical", "rss"} or is_f1_relevant_text(lowered_all):
            seen.add(norm)
            results.append(
                OutboundCandidateLink(
                    url=norm,
                    anchor_text=clean_text,
                    platform_hint=platform_hint,
                )
            )
    return results


def _seed(
    cid: str,
    url: str,
    publisher: str,
    line: str,
    tier: int,
    cats: list[str],
    *,
    platform: str = "web",
    handle: str | None = None,
    notes: str | None = None,
) -> CandidateSourceRecord:
    return CandidateSourceRecord(
        candidate_id=make_source_id(cid, prefix="src")
        if not cid.startswith(("ig-", "line"))
        else cid[:64],
        url=url,
        handle=handle,
        platform=platform,
        discovery_line=line,
        publisher=publisher,
        tier=tier,
        activity_categories=cats,
        notes=notes,
    )


def build_global_candidate_seeds() -> list[CandidateSourceRecord]:
    """Assemble >=100 distinct, real global F1 non-race & ecosystem candidate sources.

    Covers:
    - Line A: 16 high-signal Instagram non-team/sponsor/venue/organizer handles
    - Line B: 68 official websites (all 24 F1 GP circuits, 11 F1 teams, F1 Exhibition,
              F1 Arcade, 14 motorsport museums, official portals)
    - Line C: 24 open-web sponsor microsites, public ticketing platforms & RSS/iCal/sitemap feeds
    Total: 108 distinct candidate sources, 0 Xiaohongshu / WeChat entries.
    """
    la = "line_a_instagram"
    lb = "line_b_official_ecosystem"
    lc = "line_c_open_discovery"

    seeds: list[CandidateSourceRecord] = [
        # =====================================================================
        # LINE A: Instagram Ecosystem High-Signal Non-Team / Venue / Sponsor (16)
        # =====================================================================
        _seed(
            "ig-f1arcade",
            "https://www.instagram.com/f1arcade/",
            "F1 Arcade Official",
            la,
            5,
            ["f1_arcade_event", "team_fan_event"],
            platform="instagram",
            handle="@f1arcade",
        ),
        _seed(
            "ig-f1exhibition",
            "https://www.instagram.com/f1exhibition/",
            "F1 Exhibition Official",
            la,
            2,
            ["f1_exhibition"],
            platform="instagram",
            handle="@f1exhibition",
        ),
        _seed(
            "ig-silverstonemuseum",
            "https://www.instagram.com/silverstonemuseum/",
            "Silverstone Museum",
            la,
            3,
            ["themed_exhibition_collab", "sponsor_activation"],
            platform="instagram",
            handle="@silverstonemuseum",
        ),
        _seed(
            "ig-tagheuer",
            "https://www.instagram.com/tagheuer/",
            "TAG Heuer (Official F1 Timekeeper)",
            la,
            4,
            ["sponsor_activation", "popup_store"],
            platform="instagram",
            handle="@tagheuer",
        ),
        _seed(
            "ig-heineken",
            "https://www.instagram.com/heineken/",
            "Heineken F1 Activations",
            la,
            4,
            ["sponsor_activation", "team_fan_event"],
            platform="instagram",
            handle="@heineken",
        ),
        _seed(
            "ig-pirelli-motorsport",
            "https://www.instagram.com/pirelli_motorsport/",
            "Pirelli Motorsport",
            la,
            4,
            ["sponsor_activation", "themed_exhibition_collab"],
            platform="instagram",
            handle="@pirelli_motorsport",
        ),
        _seed(
            "ig-lego",
            "https://www.instagram.com/lego/",
            "LEGO × Formula 1",
            la,
            4,
            ["sponsor_activation", "themed_exhibition_collab"],
            platform="instagram",
            handle="@lego",
        ),
        _seed(
            "ig-pumamotorsport",
            "https://www.instagram.com/pumamotorsport/",
            "PUMA Motorsport",
            la,
            4,
            ["popup_store", "sponsor_activation"],
            platform="instagram",
            handle="@pumamotorsport",
        ),
        _seed(
            "ig-adidasoriginals",
            "https://www.instagram.com/adidasoriginals/",
            "adidas Originals × Mercedes-AMG F1",
            la,
            4,
            ["popup_store", "themed_exhibition_collab"],
            platform="instagram",
            handle="@adidasoriginals",
        ),
        _seed(
            "ig-hotwheelsofficial",
            "https://www.instagram.com/hotwheelsofficial/",
            "Hot Wheels × Formula 1",
            la,
            4,
            ["themed_exhibition_collab", "popup_store"],
            platform="instagram",
            handle="@hotwheelsofficial",
        ),
        _seed(
            "ig-kitkat",
            "https://www.instagram.com/kitkat/",
            "KitKat × Formula 1",
            la,
            4,
            ["sponsor_activation"],
            platform="instagram",
            handle="@kitkat",
        ),
        _seed(
            "ig-yasmarinacircuit",
            "https://www.instagram.com/yasmarinacircuit/",
            "Yas Marina Circuit",
            la,
            3,
            ["team_fan_event", "driver_appearance"],
            platform="instagram",
            handle="@yasmarinacircuit",
        ),
        _seed(
            "ig-f1nightrace",
            "https://www.instagram.com/f1nightrace/",
            "Formula 1 Singapore Airlines Singapore GP",
            la,
            3,
            ["team_fan_event", "driver_appearance"],
            platform="instagram",
            handle="@f1nightrace",
        ),
        _seed(
            "ig-f1lasvegas",
            "https://www.instagram.com/f1lasvegas/",
            "Las Vegas Grand Prix & Plaza",
            la,
            3,
            ["team_fan_event", "f1_exhibition", "popup_store"],
            platform="instagram",
            handle="@f1lasvegas",
        ),
        _seed(
            "ig-williamsracing",
            "https://www.instagram.com/williamsracing/",
            "Atlassian Williams Racing",
            la,
            4,
            ["f1_exhibition", "team_fan_event", "driver_appearance"],
            platform="instagram",
            handle="@williamsracing",
        ),
        _seed(
            "ig-mclaren",
            "https://www.instagram.com/mclaren/",
            "McLaren Racing",
            la,
            4,
            ["driver_appearance", "team_fan_event"],
            platform="instagram",
            handle="@mclaren",
        ),
        # =====================================================================
        # LINE B1: All 24 F1 Grand Prix Host Circuits & Promoters (24)
        # =====================================================================
        _seed(
            "gp-melbourne-albertpark",
            "https://www.grandprix.com.au/",
            "Australian Grand Prix Corporation (Melbourne)",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-shanghai-international",
            "https://www.formula1.com/en/racing/2026/china",
            "Formula 1 Chinese Grand Prix Official Hub",
            lb,
            2,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-suzuka-circuit",
            "https://www.suzukacircuit.jp/en/",
            "Suzuka Circuit (Honda Mobilityland)",
            lb,
            3,
            ["team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "gp-bahrain-sakhir",
            "https://www.bahraingp.com/",
            "Bahrain International Circuit (Sakhir)",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-jeddah-corniche",
            "https://www.saudiarabiangp.com/en",
            "Saudi Arabian Grand Prix (Jeddah Corniche)",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "gp-miami-autodrome",
            "https://f1miamigp.com/",
            "Formula 1 Miami Grand Prix (Miami Gardens)",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "gp-imola-autodromo",
            "https://www.autodromoimola.it/en/",
            "Autodromo Internazionale Enzo e Dino Ferrari (Imola)",
            lb,
            3,
            ["team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "gp-monaco-acm",
            "https://acm.mc/en/",
            "Automobile Club de Monaco (ACM)",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-barcelona-catalunya",
            "https://www.circuitcat.com/en/",
            "Circuit de Barcelona-Catalunya",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-montreal-gillesvilleneuve",
            "https://gpcanada.ca/en/",
            "Formula 1 Grand Prix du Canada (Montreal)",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-spielberg-redbullring",
            "https://www.redbullring.com/en/",
            "Red Bull Ring (Spielberg)",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "gp-silverstone-circuit",
            "https://www.silverstone.co.uk/",
            "Silverstone Circuit Ltd",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-spa-francorchamps",
            "https://www.spagrandprix.com/en/",
            "Spa Grand Prix (Circuit de Spa-Francorchamps)",
            lb,
            3,
            ["team_fan_event"],
        ),
        _seed(
            "gp-hungaroring-budapest",
            "https://hungaroring.hu/site/en",
            "Hungaroring Sport Zrt. (Budapest)",
            lb,
            3,
            ["team_fan_event"],
        ),
        _seed(
            "gp-zandvoort-dutchgp",
            "https://dutchgp.com/en/",
            "Formula 1 Heineken Dutch Grand Prix (Zandvoort)",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "gp-monza-autodromo",
            "https://www.monzanet.it/en/",
            "Autodromo Nazionale Monza",
            lb,
            3,
            ["team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "gp-baku-city-circuit",
            "https://www.bakucitycircuit.com/",
            "Baku City Circuit",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-singapore-marina-bay",
            "https://singaporegp.sg/en/",
            "Singapore GP Pte Ltd (Marina Bay)",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-austin-cota",
            "https://circuitoftheamericas.com/",
            "Circuit of The Americas (Austin)",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "gp-mexico-city-ahr",
            "https://www.mexicogp.mx/en/",
            "Formula 1 Gran Premio de la Ciudad de Mexico",
            lb,
            3,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "gp-interlagos-saopaulo",
            "https://f1saopaulo.com.br/en/",
            "Formula 1 Grande Premio de Sao Paulo (Interlagos)",
            lb,
            3,
            ["team_fan_event"],
        ),
        _seed(
            "gp-las-vegas-strip",
            "https://www.f1lasvegasgp.com/",
            "Las Vegas Grand Prix & Grand Prix Plaza",
            lb,
            3,
            ["team_fan_event", "f1_exhibition", "popup_store"],
        ),
        _seed(
            "gp-lusail-qatar",
            "https://www.lcsc.qa/en",
            "Lusail International Circuit (Qatar)",
            lb,
            3,
            ["team_fan_event"],
        ),
        _seed(
            "gp-abu-dhabi-yasmarina",
            "https://www.yasmarinacircuit.com/en/formula1",
            "Yas Marina Circuit (Ethara)",
            lb,
            3,
            ["team_fan_event", "driver_appearance", "sponsor_activation"],
        ),
        # =====================================================================
        # LINE B2: Official F1, All 11 Constructors, F1 Exhibition & F1 Arcade (18)
        # =====================================================================
        _seed(
            "f1-official-latest",
            "https://www.formula1.com/en/latest/all",
            "Formula One World Championship Limited",
            lb,
            2,
            ["team_fan_event", "driver_appearance", "f1_exhibition"],
        ),
        _seed(
            "fia-formula1-news",
            "https://www.fia.com/news",
            "Federation Internationale de l'Automobile (FIA)",
            lb,
            1,
            ["team_fan_event", "other"],
        ),
        _seed(
            "f1-exhibition-main",
            "https://f1exhibition.com/",
            "Formula 1 Exhibition / Round Room Live",
            lb,
            2,
            ["f1_exhibition"],
        ),
        _seed(
            "f1-arcade-uk",
            "https://f1arcade.com/uk/watch-parties",
            "F1 Arcade UK (London & Birmingham)",
            lb,
            5,
            ["f1_arcade_event"],
        ),
        _seed(
            "f1-arcade-us",
            "https://f1arcade.com/us",
            "F1 Arcade US (Boston, DC, Denver, Philly, Vegas)",
            lb,
            5,
            ["f1_arcade_event"],
        ),
        _seed(
            "team-williams-w50live",
            "https://www.williamsf1.com/w50live",
            "Atlassian Williams F1 Team (W50 Live)",
            lb,
            4,
            ["f1_exhibition", "team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-williams-news",
            "https://www.williamsf1.com/posts",
            "Atlassian Williams F1 Team News",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-mclaren-club",
            "https://www.mclaren.com/racing/mclaren-racing-club/2026/mclaren-hq-events/",
            "McLaren Racing Club",
            lb,
            4,
            ["driver_appearance", "team_fan_event"],
        ),
        _seed(
            "team-mclaren-store",
            "https://www.mclarenstore.com/",
            "McLaren Official Team Store",
            lb,
            4,
            ["popup_store", "themed_exhibition_collab"],
        ),
        _seed(
            "team-mercedes-home",
            "https://www.mercedesamgf1.com/",
            "Mercedes-AMG PETRONAS F1 Team",
            lb,
            4,
            ["team_fan_event", "popup_store"],
        ),
        _seed(
            "team-mercedes-shop",
            "https://shop.mercedesamgf1.com/",
            "Mercedes-AMG PETRONAS Official Store",
            lb,
            4,
            ["popup_store", "themed_exhibition_collab"],
        ),
        _seed(
            "team-redbull-racing",
            "https://www.redbullracing.com/int-en",
            "Oracle Red Bull Racing",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-ferrari-museums",
            "https://www.ferrari.com/en-EN/museums",
            "Ferrari Museums (Maranello & Modena)",
            lb,
            4,
            ["themed_exhibition_collab", "f1_exhibition"],
        ),
        _seed(
            "team-astonmartin-f1",
            "https://www.astonmartinf1.com/en-GB",
            "Aston Martin Aramco F1 Team",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-alpine-f1",
            "https://www.alpinef1.com/",
            "BWT Alpine Formula One Team",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-haas-f1",
            "https://www.haasf1team.com/",
            "MoneyGram Haas F1 Team",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "team-audi-sauber",
            "https://www.sauber-group.com/",
            "Audi Revolut F1 / Sauber Motorsport",
            lb,
            4,
            ["team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "team-racing-bulls",
            "https://www.visacashapprb.com/int-en",
            "Visa Cash App Racing Bulls F1 Team",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        # =====================================================================
        # LINE B3: Motorsport Museums & Heritage Exhibition Venues (16)
        # =====================================================================
        _seed(
            "museum-silverstone-whatson",
            "https://www.silverstonemuseum.co.uk/whats-on/",
            "Silverstone Museum (Silverstone Heritage)",
            lb,
            3,
            ["themed_exhibition_collab", "sponsor_activation"],
        ),
        _seed(
            "museum-silverstone-home",
            "https://www.silverstonemuseum.co.uk/",
            "Silverstone Museum Official",
            lb,
            3,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-petersen-la",
            "https://www.petersen.org/exhibitions",
            "Petersen Automotive Museum (Los Angeles)",
            lb,
            5,
            ["themed_exhibition_collab", "f1_exhibition"],
        ),
        _seed(
            "museum-beaulieu-national",
            "https://www.beaulieu.co.uk/events/",
            "National Motor Museum Beaulieu",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-louwman-hague",
            "https://www.louwmanmuseum.nl/en/",
            "Louwman Museum (The Hague)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-brooklands-uk",
            "https://www.brooklandsmuseum.com/whats-on",
            "Brooklands Museum (Weybridge, UK)",
            lb,
            5,
            ["themed_exhibition_collab", "team_fan_event"],
        ),
        _seed(
            "museum-barber-alabama",
            "https://www.barbermuseum.org/",
            "Barber Vintage Motorsports Museum",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-henryford-michigan",
            "https://www.thehenryford.org/visit/henry-ford-museum/",
            "The Henry Ford Museum (Driven to Win)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-autoworld-brussels",
            "https://www.autoworld.be/en",
            "Autoworld Brussels (Formula 1 Exhibitions)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-ims-indianapolis",
            "https://www.indianapolismotorspeedway.com/at-the-track/museum",
            "Indianapolis Motor Speedway Museum",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-sinsheim-technik",
            "https://sinsheim.technik-museum.de/en/",
            "Technik Museum Sinsheim (Formula 1 Hall)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-nicolis-verona",
            "https://www.museonicolis.com/en/",
            "Museo Nicolis (Verona)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-haynes-somerset",
            "https://www.haynesmuseum.org/",
            "Haynes Motor Museum (Somerset, UK)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-mulhouse-auto",
            "https://www.musee-national-automobile.fr/en/",
            "Musee National de l'Automobile (Mulhouse)",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-porsche-stuttgart",
            "https://www.porsche.com/international/aboutporsche/porschemuseum/",
            "Porsche Museum Stuttgart",
            lb,
            5,
            ["themed_exhibition_collab"],
        ),
        _seed(
            "museum-mercedes-stuttgart",
            "https://www.mercedes-benz.com/en/art-and-culture/museum/",
            "Mercedes-Benz Museum Stuttgart (Silver Arrows)",
            lb,
            4,
            ["themed_exhibition_collab"],
        ),
        # =====================================================================
        # LINE B4: Additional F1 Ecosystem & Regional Experiences (10)
        # =====================================================================
        _seed(
            "eco-cadillac-f1",
            "https://www.cadillacf1team.com/",
            "Cadillac Formula 1 Team",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "eco-f1-authentics",
            "https://www.f1authentics.com/",
            "F1 Authentics (Memento Exclusives)",
            lb,
            4,
            ["popup_store", "themed_exhibition_collab"],
        ),
        _seed(
            "eco-f1-experiences",
            "https://f1experiences.com/",
            "F1 Experiences Official",
            lb,
            2,
            ["driver_appearance", "team_fan_event"],
        ),
        _seed(
            "eco-motorsport-tickets",
            "https://motorsporttickets.com/en/f1",
            "Motorsport Tickets Official",
            lb,
            5,
            ["team_fan_event"],
        ),
        _seed(
            "eco-f1-academy",
            "https://www.f1academy.com/",
            "F1 Academy Official",
            lb,
            2,
            ["driver_appearance", "team_fan_event"],
        ),
        _seed(
            "eco-goodwood-festival",
            "https://www.goodwood.com/motorsport/festival-of-speed/",
            "Goodwood Festival of Speed (F1 Paddock)",
            lb,
            5,
            ["driver_appearance", "team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "eco-silverstone-fest",
            "https://www.silverstone.co.uk/events/silverstone-festival",
            "Silverstone Festival",
            lb,
            3,
            ["team_fan_event", "themed_exhibition_collab"],
        ),
        _seed(
            "eco-yasalam-abudhabi",
            "https://www.yasalam.ae/",
            "Yasalam Abu Dhabi GP Citywide Fan Activations",
            lb,
            3,
            ["team_fan_event", "sponsor_activation"],
        ),
        _seed(
            "eco-f1-store-official",
            "https://f1store.formula1.com/en/",
            "Official Formula 1 Store (Fanatics)",
            lb,
            2,
            ["popup_store"],
        ),
        _seed(
            "eco-mclaren-woking-hq",
            "https://www.mclaren.com/racing/",
            "McLaren Racing Official",
            lb,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        # =====================================================================
        # LINE C: Sponsors, Merch Drops, Ticketing & Direct RSS/iCal/Sitemap (24)
        # =====================================================================
        _seed(
            "sp-puma-newsroom",
            "https://about.puma.com/en/newsroom",
            "PUMA SE Newsroom (F1 Licensing)",
            lc,
            4,
            ["sponsor_activation", "popup_store"],
        ),
        _seed(
            "sp-adidas-newsroom",
            "https://news.adidas.com/",
            "adidas Newsroom (Mercedes-AMG / Audi F1)",
            lc,
            4,
            ["popup_store", "themed_exhibition_collab"],
        ),
        _seed(
            "sp-lego-aboutus",
            "https://www.lego.com/aboutus",
            "The LEGO Group (Formula 1 Partnership)",
            lc,
            4,
            ["sponsor_activation", "themed_exhibition_collab"],
        ),
        _seed(
            "sp-tagheuer-f1",
            "https://www.tagheuer.com/us/en/",
            "TAG Heuer (Official F1 Timekeeper)",
            lc,
            4,
            ["sponsor_activation", "popup_store"],
        ),
        _seed(
            "sp-heineken-global",
            "https://www.theheinekencompany.com/newsroom",
            "Heineken Company Newsroom",
            lc,
            4,
            ["sponsor_activation", "team_fan_event"],
        ),
        _seed(
            "sp-pirelli-motorsport",
            "https://www.pirelli.com/tyres/en-ww/motorsport/f1/home",
            "Pirelli Formula 1 Motorsport",
            lc,
            4,
            ["sponsor_activation", "themed_exhibition_collab"],
        ),
        _seed(
            "sp-hilton-newsroom",
            "https://stories.hilton.com/",
            "Hilton Stories (McLaren F1 Partner)",
            lc,
            4,
            ["sponsor_activation", "team_fan_event"],
        ),
        _seed(
            "sp-mattel-hotwheels",
            "https://corporate.mattel.com/news",
            "Mattel Newsroom (Hot Wheels × F1)",
            lc,
            4,
            ["themed_exhibition_collab", "popup_store"],
        ),
        _seed(
            "sp-castore-f1",
            "https://castore.com/",
            "Castore Sportswear (F1 Team Drops)",
            lc,
            5,
            ["popup_store"],
        ),
        _seed(
            "sp-fuelforfans",
            "https://www.fuelforfans.com/",
            "Fuel For Fans (Official F1 Merch)",
            lc,
            5,
            ["popup_store"],
        ),
        _seed(
            "sp-cmc-motorsports",
            "https://www.cmcmotorsports.com/",
            "CMC Motorsports (US F1 Pop-up & Merch)",
            lc,
            5,
            ["popup_store"],
        ),
        _seed(
            "sp-redbull-f1-tag",
            "https://www.redbull.com/int-en/tags/f1",
            "Red Bull F1 Showruns & Fan Events",
            lc,
            4,
            ["team_fan_event", "driver_appearance"],
        ),
        _seed(
            "tkt-eventbrite-london-f1",
            "https://www.eventbrite.co.uk/d/united-kingdom--london/f1/",
            "Eventbrite London F1 Watch Parties & Popups",
            lc,
            5,
            ["f1_arcade_event", "team_fan_event"],
        ),
        _seed(
            "tkt-fever-london",
            "https://feverup.com/en/london",
            "Fever London Experiences (F1 Exhibition / Popups)",
            lc,
            5,
            ["f1_exhibition", "popup_store"],
        ),
        _seed(
            "tkt-universe-events",
            "https://www.universe.com/",
            "Universe Ticketing (Williams W50 / Fan Drops)",
            lc,
            5,
            ["f1_exhibition", "team_fan_event"],
        ),
        _seed(
            "tkt-dice-london",
            "https://dice.fm/",
            "DICE Ticketing (Live Fan Events)",
            lc,
            5,
            ["team_fan_event", "f1_arcade_event"],
        ),
        _seed(
            "rss-motorsport-f1",
            "https://www.motorsport.com/rss/f1/news/",
            "Motorsport.com F1 RSS Feed",
            lc,
            5,
            ["team_fan_event", "driver_appearance"],
            platform="rss",
        ),
        _seed(
            "rss-autosport-f1",
            "https://www.autosport.com/rss/f1/news/",
            "Autosport F1 RSS Feed",
            lc,
            5,
            ["team_fan_event", "driver_appearance"],
            platform="rss",
        ),
        _seed(
            "rss-therace-feed",
            "https://www.the-race.com/feed/",
            "The Race Official RSS Feed",
            lc,
            5,
            ["team_fan_event", "driver_appearance"],
            platform="rss",
        ),
        _seed(
            "rss-racefans-feed",
            "https://www.racefans.net/feed/",
            "RaceFans F1 RSS Feed",
            lc,
            5,
            ["team_fan_event", "driver_appearance"],
            platform="rss",
        ),
        _seed(
            "rss-planetf1-feed",
            "https://www.planetf1.com/feed/",
            "PlanetF1 RSS Feed",
            lc,
            5,
            ["team_fan_event", "driver_appearance"],
            platform="rss",
        ),
        _seed(
            "rss-f1destinations-feed",
            "https://f1destinations.com/feed/",
            "F1Destinations Fan Guide & Fan Zone RSS Feed",
            lc,
            5,
            ["team_fan_event", "popup_store"],
            platform="rss",
        ),
        _seed(
            "rss-grandprix247-feed",
            "https://www.grandprix247.com/feed/",
            "GrandPrix247 F1 RSS Feed",
            lc,
            5,
            ["team_fan_event", "sponsor_activation"],
            platform="rss",
        ),
        _seed(
            "sm-silverstone-museum",
            "https://www.silverstonemuseum.co.uk/sitemap.xml",
            "Silverstone Museum XML Sitemap",
            lc,
            3,
            ["themed_exhibition_collab", "sponsor_activation"],
            platform="sitemap",
        ),
    ]

    # Enforce hard denylist & SSRF validation across every seed at construction time
    validated: list[CandidateSourceRecord] = []
    seen_ids: set[str] = set()
    seen_keys: set[str] = set()
    for item in seeds:
        prohibited, reason = is_prohibited_source(
            url=item.url, handle=item.handle, label=item.publisher
        )
        if prohibited:
            raise SourcePolicyError(
                f"Seed {item.candidate_id} violated hard denylist: {reason}",
                code="denylist_prohibited_platform",
            )
        validate_ssrf_url(item.url, require_https=True)
        if item.candidate_id in seen_ids:
            raise ValueError(f"Duplicate candidate_id in seeds: {item.candidate_id}")
        seen_ids.add(item.candidate_id)
        dedup_key = f"{item.platform}:{item.handle or item.url}"
        if dedup_key in seen_keys:
            raise ValueError(f"Duplicate candidate key in seeds: {dedup_key}")
        seen_keys.add(dedup_key)
        validated.append(item)

    return validated


def build_candidate_registry_payload(
    candidates: list[CandidateSourceRecord],
    *,
    summary_stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the JSON payload for docs/backend/sources/global-candidate-registry-100.json."""
    by_line: dict[str, int] = {}
    by_status: dict[str, int] = {}
    covered_categories: set[str] = set()
    for cand in candidates:
        by_line[cand.discovery_line] = by_line.get(cand.discovery_line, 0) + 1
        by_status[cand.verification_status] = by_status.get(cand.verification_status, 0) + 1
        covered_categories.update(cand.activity_categories)

    return {
        "schema_version": "paddock-global-candidate-registry-v1.2",
        "sprint": "Sprint 003",
        "work_package": "WP-3",
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "governance_policy": {
            "browser_dynamic_enabled": BROWSER_DYNAMIC_ENABLED,
            "robots_mode": "respect",
            "bypass_prohibited": True,
            "hard_denylist_domains": [
                "mp.weixin.qq.com",
                "weixin.qq.com",
                "wechat.com",
                "wx.qq.com",
                "weixin.sogou.com",
            ],
            "unverified_promotion_blocked": True,
        },
        "summary": {
            "total_candidates": len(candidates),
            "by_discovery_line": by_line,
            "by_verification_status": by_status,
            "covered_activity_categories": sorted(covered_categories),
            "verification_run": summary_stats or {},
        },
        "search_queries": [
            {
                "query_id": q.query_id,
                "query": q.query,
                "region": q.region,
                "target_categories": list(q.target_categories),
            }
            for q in build_global_search_queries()
        ],
        "candidates": [c.to_dict() for c in candidates],
    }


def write_discovery_artifacts(
    *,
    candidates: list[CandidateSourceRecord],
    promoted: list[dict[str, Any]],
    summary_stats: dict[str, Any],
    registry_path: Path,
    verified_path: Path,
) -> None:
    """Write global-candidate-registry-100.json and verified-active-sources.json."""
    registry_payload = build_candidate_registry_payload(candidates, summary_stats=summary_stats)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(registry_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    activities: list[dict[str, Any]] = []
    for cand in candidates:
        if cand.verification_status == "verified":
            for act in cand.discovered_activities:
                activities.append(
                    {
                        "title": act.title,
                        "source_id": cand.promoted_source_id or cand.candidate_id,
                        "source_url": act.source_url,
                        "activity_category": act.activity_category,
                        "organizer": act.organizer,
                        "discovered_at": act.discovered_at,
                        "evidence_type": act.evidence_type,
                        "summary": act.summary,
                        "start_date": act.start_date,
                        "location": act.location,
                    }
                )

    verified_payload = {
        "schema_version": "paddock-verified-active-sources-v1.2",
        "sprint": "Sprint 003",
        "work_package": "WP-3",
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "governance_policy": {
            "browser_dynamic_enabled": False,
            "robots_mode": "respect",
            "stability_passes_required": 2,
            "min_quality_score": 0.25,
            "hard_denylist_enforced": True,
        },
        "summary": {
            "verified_active_count": len(promoted),
            "discovered_activities_count": len(activities),
            "verification_run": summary_stats,
        },
        "sources": promoted,
        "discovered_activities": activities,
    }
    verified_path.parent.mkdir(parents=True, exist_ok=True)
    verified_path.write_text(
        json.dumps(verified_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


async def run_live_global_discovery(
    *,
    registry_path: Path,
    verified_path: Path,
    allow_fake_ip_tun: bool = True,
    max_concurrency: int = 24,
) -> dict[str, Any]:
    """Run live 2-pass concurrent verification on all global seeds & newly discovered feeds."""
    from acquirers.discovery.async_verifier import AsyncSourceVerifier
    from acquirers.discovery.growth_engine import SourcePolicyError, promote_verified_candidate

    seeds = build_global_candidate_seeds()
    verifier = AsyncSourceVerifier(
        max_concurrency=max_concurrency,
        max_per_host=1,
        request_timeout_seconds=12.0,
        inter_pass_delay_seconds=0.25,
        max_crawl_delay_seconds=1.5,
        allow_fake_ip_tun=allow_fake_ip_tun,
    )
    verified_candidates, summary = await verifier.verify_candidates_with_summary(seeds)

    # Also auto-register any newly discovered RSS/iCal feeds found on verified pages (self-growth!)
    existing_urls = {c.url for c in verified_candidates}
    existing_cids = {c.candidate_id for c in verified_candidates}
    discovered_feed_seeds: list[CandidateSourceRecord] = []

    def _unique_cid(base: str, prefix: str) -> str:
        cid = make_source_id(base, prefix=prefix)
        if cid not in existing_cids:
            existing_cids.add(cid)
            return cid
        idx = 2
        while True:
            cand_id = make_source_id(f"{base}-{idx}", prefix=prefix)
            if cand_id not in existing_cids:
                existing_cids.add(cand_id)
                return cand_id
            idx += 1

    for cand in verified_candidates:
        if cand.verification_status != "verified":
            continue
        for feed_url in cand.feed_urls[:2]:
            if feed_url in existing_urls or "/comments/feed" in feed_url.lower():
                continue
            prohibited, _ = is_prohibited_source(url=feed_url)
            if prohibited:
                continue
            try:
                norm_feed = validate_ssrf_url(feed_url, require_https=True)
            except SourcePolicyError:
                continue
            existing_urls.add(norm_feed)
            discovered_feed_seeds.append(
                CandidateSourceRecord(
                    candidate_id=_unique_cid(f"{cand.candidate_id}-rss", "feed"),
                    url=norm_feed,
                    platform="rss",
                    discovery_line="line_c_open_discovery",
                    publisher=f"{cand.publisher} (Discovered RSS/Atom)",
                    tier=cand.tier,
                    activity_categories=list(cand.activity_categories),
                    discovered_from_event_id=cand.candidate_id,
                    discovered_organizer=cand.publisher,
                )
            )
        for ical_url in cand.ical_urls[:2]:
            if ical_url in existing_urls:
                continue
            prohibited, _ = is_prohibited_source(url=ical_url)
            if prohibited:
                continue
            try:
                norm_ical = validate_ssrf_url(ical_url, require_https=True)
            except SourcePolicyError:
                continue
            existing_urls.add(norm_ical)
            discovered_feed_seeds.append(
                CandidateSourceRecord(
                    candidate_id=_unique_cid(f"{cand.candidate_id}-ics", "ical"),
                    url=norm_ical,
                    platform="ical",
                    discovery_line="line_c_open_discovery",
                    publisher=f"{cand.publisher} (Discovered iCal)",
                    tier=cand.tier,
                    activity_categories=list(cand.activity_categories),
                    discovered_from_event_id=cand.candidate_id,
                    discovered_organizer=cand.publisher,
                )
            )

    if discovered_feed_seeds:
        feed_results, feed_summary = await verifier.verify_candidates_with_summary(
            discovered_feed_seeds
        )
        verified_candidates.extend(feed_results)
        # Recompute aggregate summary stats cleanly
        combined_wall = round(summary.wall_clock_seconds + feed_summary.wall_clock_seconds, 3)
        combined_seq = round(
            summary.sequential_estimated_seconds + feed_summary.sequential_estimated_seconds, 3
        )
        summary_dict = {
            "started_at": summary.started_at,
            "finished_at": feed_summary.finished_at,
            "wall_clock_seconds": combined_wall,
            "sequential_estimated_seconds": combined_seq,
            "speedup_factor": round(combined_seq / max(combined_wall, 0.001), 2),
            "total_candidates": len(verified_candidates),
            "probed_http_count": sum(
                1 for c in verified_candidates if c.verification_status != "adapter_required"
            ),
            "verified_count": sum(
                1 for c in verified_candidates if c.verification_status == "verified"
            ),
            "waf_blocked_count": sum(
                1 for c in verified_candidates if c.verification_status == "waf_blocked"
            ),
            "robots_disallowed_count": sum(
                1 for c in verified_candidates if c.verification_status == "robots_disallowed"
            ),
            "rejected_count": sum(
                1 for c in verified_candidates if c.verification_status == "rejected"
            ),
            "adapter_required_count": sum(
                1 for c in verified_candidates if c.verification_status == "adapter_required"
            ),
            "feed_endpoints_discovered": sum(len(c.feed_urls) for c in verified_candidates),
            "ical_endpoints_discovered": sum(len(c.ical_urls) for c in verified_candidates),
            "sitemap_endpoints_discovered": sum(len(c.sitemap_urls) for c in verified_candidates),
            "activities_discovered": sum(len(c.discovered_activities) for c in verified_candidates),
            "auto_discovered_feed_candidates": len(discovered_feed_seeds),
        }
    else:
        summary_dict = summary.to_dict()

    promoted_dicts: list[dict[str, Any]] = []
    for cand in verified_candidates:
        if cand.verification_status != "verified":
            continue
        try:
            prom = promote_verified_candidate(cand)
        except SourcePolicyError as exc:
            cand.verification_status = "rejected"
            cand.rejection_reason = exc.code
            continue
        cand.promoted_source_id = prom.source_id
        promoted_dicts.append(prom.to_dict())

    write_discovery_artifacts(
        candidates=verified_candidates,
        promoted=promoted_dicts,
        summary_stats=summary_dict,
        registry_path=registry_path,
        verified_path=verified_path,
    )
    return {
        "summary": summary_dict,
        "promoted_count": len(promoted_dicts),
    }


if __name__ == "__main__":
    import asyncio

    repo_root = Path(__file__).resolve().parents[3]
    out = asyncio.run(
        run_live_global_discovery(
            registry_path=repo_root
            / "docs"
            / "backend"
            / "sources"
            / "global-candidate-registry-100.json",
            verified_path=repo_root
            / "docs"
            / "backend"
            / "sources"
            / "verified-active-sources.json",
            allow_fake_ip_tun=True,
        )
    )
    print(json.dumps(out, indent=2))
