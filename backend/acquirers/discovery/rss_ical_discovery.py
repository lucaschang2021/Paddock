"""RSS/Atom, iCal (.ics), and Sitemap discovery & parsing (Line B / Line C)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

from scrapling.parser import Selector

from acquirers.discovery.non_race_filter import is_verified_f1_non_race

_FEED_MIME_TYPES: frozenset[str] = frozenset(
    {
        "application/rss+xml",
        "application/atom+xml",
        "application/feed+json",
        "text/xml",
        "application/xml",
    }
)
_ICAL_MIME_TYPES: frozenset[str] = frozenset({"text/calendar", "application/ics"})
_UNSAFE_XML_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

F1_ACTIVITY_KEYWORDS: tuple[str, ...] = (
    "formula 1",
    "formula one",
    "f1",
    "grand prix",
    "fan zone",
    "fanzone",
    "fan festival",
    "pop-up",
    "popup",
    "pop up",
    "exhibition",
    "museum",
    "arcade",
    "watch party",
    "driver appearance",
    "meet and greet",
    "q&a",
    "activation",
    "showcase",
    "simulator",
    "paddock",
    "merch",
    "capsule",
    "collection",
    "motorsport",
    "racing",
)

SITEMAP_EVENT_KEYWORDS: tuple[str, ...] = (
    "event",
    "events",
    "whats-on",
    "whatson",
    "calendar",
    "fanzone",
    "fan-zone",
    "f1",
    "formula-1",
    "formula1",
    "grand-prix",
    "exhibition",
    "museum",
    "arcade",
    "watch-part",
    "popup",
    "pop-up",
    "experience",
    "experiences",
    "news",
    "press",
    "tickets",
)


@dataclass(frozen=True, slots=True)
class DiscoveredEndpoint:
    """A feed, iCal calendar, or sitemap endpoint discovered from HTML."""

    url: str
    kind: str  # "rss" | "atom" | "json_feed" | "ical" | "sitemap"
    title: str | None = None
    discovered_from: str = ""


@dataclass(frozen=True, slots=True)
class FeedItem:
    """A single normalized entry from an RSS or Atom feed."""

    title: str
    url: str
    published_at: str | None = None
    summary: str | None = None
    is_f1_relevant: bool = False


@dataclass(frozen=True, slots=True)
class FeedParseResult:
    """Parsed RSS/Atom feed summary."""

    feed_type: str  # "rss" | "atom"
    feed_title: str | None
    items: tuple[FeedItem, ...]
    f1_relevant_count: int


@dataclass(frozen=True, slots=True)
class ICalEvent:
    """A single normalized VEVENT from an iCalendar (.ics) payload."""

    uid: str
    summary: str
    dtstart: str | None = None
    dtend: str | None = None
    location: str | None = None
    url: str | None = None
    description: str | None = None
    status: str | None = None
    is_f1_relevant: bool = False


@dataclass(frozen=True, slots=True)
class ICalParseResult:
    """Parsed iCalendar feed result."""

    calendar_name: str | None
    events: tuple[ICalEvent, ...]
    f1_relevant_count: int


@dataclass(frozen=True, slots=True)
class EndpointDiscoveryBundle:
    """Aggregated feed, calendar, and sitemap endpoints extracted from a page."""

    rss_atom_feeds: tuple[str, ...] = ()
    ical_urls: tuple[str, ...] = ()
    sitemap_urls: tuple[str, ...] = ()
    endpoints: tuple[DiscoveredEndpoint, ...] = field(default=())


def _normalize_discovered_url(raw_url: str, base_url: str) -> str | None:
    candidate = raw_url.strip()
    if not candidate:
        return None
    if candidate.lower().startswith("webcal://"):
        candidate = "https://" + candidate[9:]
    joined = urljoin(base_url, candidate)
    parsed = urlsplit(joined)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    clean = urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path or "/",
            parsed.query,
            "",
        )
    )
    return clean if len(clean) <= 2048 else None


def is_f1_relevant_text(text: str) -> bool:
    """Return True if text represents a genuine non-race Formula 1 public activity."""
    return is_verified_f1_non_race(text)


def detect_feed_links(html: str, base_url: str) -> EndpointDiscoveryBundle:
    """Detect RSS/Atom feeds, iCal (.ics) links, and sitemap URLs in static HTML."""
    if not html.strip():
        return EndpointDiscoveryBundle()

    sel = Selector(html, url=base_url)
    seen: set[tuple[str, str]] = set()
    endpoints: list[DiscoveredEndpoint] = []

    def _add(url: str | None, kind: str, title: str | None = None) -> None:
        if url is None:
            return
        key = (kind, url)
        if key in seen:
            return
        seen.add(key)
        endpoints.append(
            DiscoveredEndpoint(url=url, kind=kind, title=title, discovered_from=base_url)
        )

    for link in sel.css('link[rel~="alternate"]'):
        mime = str(link.attrib.get("type", "")).split(";", 1)[0].strip().lower()
        href = str(link.attrib.get("href", "")).strip()
        title = str(link.attrib.get("title", "")).strip() or None
        norm = _normalize_discovered_url(href, base_url)
        if norm is None:
            continue
        if "/comments/feed" in norm.lower():
            continue
        if mime in _ICAL_MIME_TYPES or norm.lower().endswith(".ics"):
            _add(norm, "ical", title)
        elif mime == "application/atom+xml":
            _add(norm, "atom", title)
        elif mime == "application/feed+json":
            _add(norm, "json_feed", title)
        elif mime in _FEED_MIME_TYPES or any(
            tok in norm.lower() for tok in ("/feed", "/rss", "rss.xml", "atom.xml")
        ):
            _add(norm, "rss", title)

    for link in sel.css('link[rel~="sitemap"]'):
        href = str(link.attrib.get("href", "")).strip()
        _add(_normalize_discovered_url(href, base_url), "sitemap", "sitemap")

    for anchor in sel.css("a[href]"):
        href = str(anchor.attrib.get("href", "")).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        lower_href = href.lower()
        norm = _normalize_discovered_url(href, base_url)
        if norm is None:
            continue
        text_parts = [str(t) for t in anchor.css("::text").getall()]
        title = " ".join(" ".join(text_parts).split())[:120] or None
        if lower_href.startswith("webcal://") or ".ics" in lower_href.split("?", 1)[0]:
            _add(norm, "ical", title)
        elif lower_href.endswith(("sitemap.xml", "sitemap_index.xml")):
            _add(norm, "sitemap", title)
        elif any(
            lower_href.endswith(suffix)
            for suffix in ("/rss", "/rss.xml", "/feed", "/feed.xml", "/atom.xml")
        ):
            _add(norm, "rss", title)

    rss_atom = tuple(e.url for e in endpoints if e.kind in {"rss", "atom", "json_feed"})
    ical = tuple(e.url for e in endpoints if e.kind == "ical")
    sitemaps = tuple(e.url for e in endpoints if e.kind == "sitemap")
    return EndpointDiscoveryBundle(
        rss_atom_feeds=rss_atom,
        ical_urls=ical,
        sitemap_urls=sitemaps,
        endpoints=tuple(endpoints),
    )


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def _safe_parse_xml(xml_text: str) -> ET.Element:
    if _UNSAFE_XML_RE.search(xml_text):
        raise ValueError("Unsafe XML DOCTYPE/ENTITY declaration rejected")
    return ET.fromstring(xml_text.strip())


def parse_rss_atom_feed(xml_text: str, source_url: str) -> FeedParseResult:
    """Parse RSS 2.0 or Atom feed XML safely into normalized FeedItem entries."""
    root = _safe_parse_xml(xml_text)
    root_name = _strip_ns(root.tag)
    items: list[FeedItem] = []

    if root_name == "rss" or root.find("channel") is not None:
        feed_type = "rss"
        channel_el = root.find("channel")
        channel = channel_el if channel_el is not None else root
        title_el = next((c for c in channel if _strip_ns(c.tag) == "title"), None)
        feed_title = (title_el.text or "").strip() if title_el is not None else None
        for node in channel:
            if _strip_ns(node.tag) != "item":
                continue
            title = ""
            link = ""
            pub = None
            desc = None
            for child in node:
                cname = _strip_ns(child.tag)
                text_val = (child.text or "").strip()
                if cname == "title" and text_val:
                    title = text_val
                elif cname == "link" and text_val:
                    link = _normalize_discovered_url(text_val, source_url) or text_val
                elif cname in {"pubdate", "date", "published"} and text_val:
                    pub = text_val
                elif cname in {"description", "encoded", "summary"} and text_val and desc is None:
                    desc = re.sub(r"<[^>]+>", " ", text_val)
                    desc = " ".join(desc.split())[:400]
            if title or link:
                relevant = is_f1_relevant_text(f"{title} {desc or ''}")
                items.append(
                    FeedItem(
                        title=title or link,
                        url=link or source_url,
                        published_at=pub,
                        summary=desc,
                        is_f1_relevant=relevant,
                    )
                )
    elif root_name == "feed":
        feed_type = "atom"
        title_el = next((c for c in root if _strip_ns(c.tag) == "title"), None)
        feed_title = (title_el.text or "").strip() if title_el is not None else None
        for entry in root:
            if _strip_ns(entry.tag) != "entry":
                continue
            title = ""
            link = ""
            pub = None
            desc = None
            for child in entry:
                cname = _strip_ns(child.tag)
                if cname == "title":
                    title = (child.text or "").strip()
                elif cname == "link":
                    href = str(child.attrib.get("href", "")).strip()
                    rel = str(child.attrib.get("rel", "alternate")).strip().lower()
                    if href and (not link or rel == "alternate"):
                        link = _normalize_discovered_url(href, source_url) or href
                elif cname in {"published", "updated"} and child.text and pub is None:
                    pub = child.text.strip()
                elif cname in {"summary", "content"} and child.text and desc is None:
                    desc = " ".join(re.sub(r"<[^>]+>", " ", child.text).split())[:400]
            if title or link:
                relevant = is_f1_relevant_text(f"{title} {desc or ''}")
                items.append(
                    FeedItem(
                        title=title or link,
                        url=link or source_url,
                        published_at=pub,
                        summary=desc,
                        is_f1_relevant=relevant,
                    )
                )
    else:
        raise ValueError(f"Unsupported XML feed root tag: {root.tag!r}")

    rel_count = sum(1 for item in items if item.is_f1_relevant)
    return FeedParseResult(
        feed_type=feed_type,
        feed_title=feed_title,
        items=tuple(items),
        f1_relevant_count=rel_count,
    )


def _unfold_ical_lines(ics_text: str) -> list[str]:
    raw_lines = ics_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    unfolded: list[str] = []
    for line in raw_lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _unescape_ical_text(value: str) -> str:
    return (
        value.replace("\\n", " ")
        .replace("\\N", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _parse_ical_dt(raw: str) -> str | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if fmt == "%Y%m%d":
                return dt.date().isoformat()
            return dt.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
    return cleaned


def parse_ical_calendar(ics_text: str, source_url: str) -> ICalParseResult:
    """Parse RFC 5545 iCalendar text into normalized VEVENT entries."""
    lines = _unfold_ical_lines(ics_text)
    if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in lines):
        raise ValueError("Payload is not a valid VCALENDAR document")

    calendar_name: str | None = None
    events: list[ICalEvent] = []
    current: dict[str, str] | None = None

    for line in lines:
        stripped = line.strip()
        upper = stripped.upper()
        if upper == "BEGIN:VEVENT":
            current = {}
            continue
        if upper == "END:VEVENT":
            if current is not None:
                summary = _unescape_ical_text(current.get("SUMMARY", ""))
                location = _unescape_ical_text(current.get("LOCATION", "")) or None
                description = _unescape_ical_text(current.get("DESCRIPTION", "")) or None
                ev_url = _normalize_discovered_url(current.get("URL", ""), source_url)
                uid = current.get("UID", "") or f"ical-{len(events) + 1}"
                if summary:
                    relevant = is_f1_relevant_text(
                        f"{summary} {location or ''} {description or ''}"
                    )
                    events.append(
                        ICalEvent(
                            uid=uid,
                            summary=summary,
                            dtstart=_parse_ical_dt(current.get("DTSTART", "")),
                            dtend=_parse_ical_dt(current.get("DTEND", "")),
                            location=location,
                            url=ev_url,
                            description=description[:400] if description else None,
                            status=current.get("STATUS") or None,
                            is_f1_relevant=relevant,
                        )
                    )
            current = None
            continue
        if ":" not in stripped:
            continue
        key_part, val = stripped.split(":", 1)
        prop_name = key_part.split(";", 1)[0].strip().upper()
        if current is None:
            if prop_name == "X-WR-CALNAME" and val.strip():
                calendar_name = _unescape_ical_text(val)
        else:
            current[prop_name] = val

    rel_count = sum(1 for ev in events if ev.is_f1_relevant)
    return ICalParseResult(
        calendar_name=calendar_name,
        events=tuple(events),
        f1_relevant_count=rel_count,
    )


def parse_sitemap_xml(
    xml_text: str,
    base_url: str,
    *,
    keywords: tuple[str, ...] = SITEMAP_EVENT_KEYWORDS,
    limit: int = 50,
) -> list[str]:
    """Extract event/activity-relevant URLs from a sitemap.xml or sitemap index."""
    root = _safe_parse_xml(xml_text)
    urls: list[str] = []
    seen: set[str] = set()
    for elem in root.iter():
        if _strip_ns(elem.tag) != "loc" or not elem.text:
            continue
        norm = _normalize_discovered_url(elem.text, base_url)
        if norm is None or norm in seen:
            continue
        lowered = norm.lower()
        if keywords and not any(kw in lowered for kw in keywords):
            continue
        seen.add(norm)
        urls.append(norm)
        if len(urls) >= limit:
            break
    return urls
