"""Multi-strategy web event parser (JSON-LD, iCal/VEVENT, RSS/Atom, OpenGraph, Scrapling CSS)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import defusedxml.ElementTree as DefusedET  # type: ignore[import-untyped]
from scrapling.parser import Selector

from acquirers.instagram.base import assert_allowed_platform_url
from acquirers.multimodal.social_post_parser import (
    BookingStatus,
    classify_activity,
    detect_booking_status,
    extract_date_window,
    extract_drivers,
    extract_location_and_region,
    norm_ws,
)
from paddock_service.intelligence import ActivityCategory, EventKind, EventLifecycle

ICAL_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
ICAL_DATETIME_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z)?$")


@dataclass(frozen=True, slots=True)
class ParsedWebEvent:
    """Structured event candidate extracted from a web page, feed, or iCal resource."""

    strategy: str
    source_url: str
    raw_sha256: str
    title: str | None = None
    activity_category: ActivityCategory = ActivityCategory.OTHER
    kind: EventKind = EventKind.OTHER
    organizer: str | None = None
    region: str | None = None
    venue: str | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    time_zone: str | None = None
    drivers: tuple[str, ...] = ()
    official_announcement_url: str | None = None
    booking_url: str | None = None
    booking_channel: str | None = None
    booking_status: BookingStatus = BookingStatus.UNKNOWN
    lifecycle: EventLifecycle = EventLifecycle.SCHEDULED
    poster_url: str | None = None
    summary: str | None = None
    announced_at: datetime | None = None


def _sha256_text(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _parse_flexible_datetime(
    raw: str | None, *, tz_hint: str | None = None
) -> tuple[date | None, datetime | None, str | None]:
    if not raw:
        return None, None, tz_hint
    cleaned = raw.strip()
    if not cleaned:
        return None, None, tz_hint

    m_ical_dt = ICAL_DATETIME_RE.fullmatch(cleaned)
    if m_ical_dt:
        y, mo, d, hh, mm, ss, z = m_ical_dt.groups()
        tz: ZoneInfo | Any = UTC
        resolved_tz = tz_hint or ("UTC" if z else None)
        if z:
            tz = UTC
        elif tz_hint:
            try:
                tz = ZoneInfo(tz_hint)
            except ZoneInfoNotFoundError:
                tz = UTC
        dt = datetime(int(y), int(mo), int(d), int(hh), int(mm), int(ss), tzinfo=tz).astimezone(UTC)
        return dt.date(), dt, resolved_tz

    m_ical_d = ICAL_DATE_RE.fullmatch(cleaned)
    if m_ical_d:
        y, mo, d = m_ical_d.groups()
        return date(int(y), int(mo), int(d)), None, tz_hint

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return date.fromisoformat(cleaned), None, tz_hint

    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            if tz_hint:
                try:
                    dt = dt.replace(tzinfo=ZoneInfo(tz_hint))
                except ZoneInfoNotFoundError:
                    dt = dt.replace(tzinfo=UTC)
            else:
                dt = dt.replace(tzinfo=UTC)
        utc_dt = dt.astimezone(UTC)
        return utc_dt.date(), utc_dt, tz_hint or "UTC"
    except ValueError:
        pass

    try:
        dt_rfc = parsedate_to_datetime(cleaned)
        if dt_rfc.tzinfo is None:
            dt_rfc = dt_rfc.replace(tzinfo=UTC)
        utc_dt = dt_rfc.astimezone(UTC)
        return utc_dt.date(), utc_dt, tz_hint or "UTC"
    except (TypeError, ValueError):
        return None, None, tz_hint


def _schema_availability_to_booking_status(avail: str | None) -> BookingStatus:
    if not avail:
        return BookingStatus.UNKNOWN
    lowered = avail.lower()
    if "soldout" in lowered or "outofstock" in lowered:
        return BookingStatus.SOLD_OUT
    if "instock" in lowered or "limitedavailability" in lowered:
        return BookingStatus.OPEN
    if "preorder" in lowered or "presale" in lowered:
        return BookingStatus.ANNOUNCED
    if "discontinued" in lowered:
        return BookingStatus.CLOSED
    return BookingStatus.UNKNOWN


def _schema_event_status_to_lifecycle(status: str | None) -> EventLifecycle:
    if not status:
        return EventLifecycle.SCHEDULED
    lowered = status.lower()
    if "cancelled" in lowered or "canceled" in lowered:
        return EventLifecycle.CANCELLED
    if "postponed" in lowered or "rescheduled" in lowered:
        return EventLifecycle.POSTPONED
    return EventLifecycle.SCHEDULED


def _unfold_ical_lines(ics_text: str) -> list[str]:
    normalized = ics_text.replace("\r\n", "\n").replace("\r", "\n")
    unfolded: list[str] = []
    for line in normalized.split("\n"):
        if (line.startswith(" ") or line.startswith("\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _unescape_ical_value(val: str) -> str:
    return (
        val.replace("\\n", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


class WebEventParser:
    """Web event parser using JSON-LD, iCal/VEVENT, RSS/Atom, OpenGraph, and Scrapling CSS."""

    def parse_json_ld(self, html: str, source_url: str) -> list[ParsedWebEvent]:
        assert_allowed_platform_url(source_url)
        sel = Selector(html, url=source_url)
        scripts = sel.css('script[type="application/ld+json"]')
        raw_sha = _sha256_text(html)
        results: list[ParsedWebEvent] = []

        def _collect_event_nodes(node: Any) -> list[Mapping[str, Any]]:
            found: list[Mapping[str, Any]] = []
            if isinstance(node, list):
                for item in node:
                    found.extend(_collect_event_nodes(item))
            elif isinstance(node, Mapping):
                raw_type = node.get("@type")
                types = raw_type if isinstance(raw_type, list) else [raw_type]
                if any(isinstance(t, str) and "event" in t.lower() for t in types):
                    found.append(node)
                graph = node.get("@graph")
                if graph is not None:
                    found.extend(_collect_event_nodes(graph))
            return found

        for script in scripts:
            raw_json = norm_ws(" ".join(str(x) for x in script.css("::text").getall()))
            if not raw_json:
                continue
            try:
                loaded = json.loads(raw_json)
            except json.JSONDecodeError:
                continue
            for ev in _collect_event_nodes(loaded):
                title = norm_ws(str(ev.get("name") or "")) or None
                desc = norm_ws(str(ev.get("description") or "")) or None
                combined_text = " ".join(p for p in (title, desc) if p)

                start_d, starts_at, tz = _parse_flexible_datetime(
                    str(ev.get("startDate")) if ev.get("startDate") else None
                )
                end_d, ends_at, _ = _parse_flexible_datetime(
                    str(ev.get("endDate")) if ev.get("endDate") else None
                )

                loc_raw = ev.get("location")
                venue: str | None = None
                region: str | None = None
                location_str: str | None = None
                if isinstance(loc_raw, Mapping):
                    venue_name = norm_ws(str(loc_raw.get("name") or "")) or None
                    addr = loc_raw.get("address")
                    addr_parts: list[str] = []
                    if isinstance(addr, Mapping):
                        for k in (
                            "streetAddress",
                            "addressLocality",
                            "addressRegion",
                            "addressCountry",
                        ):
                            v = addr.get(k)
                            if v:
                                addr_parts.append(norm_ws(str(v)))
                        loc_city = norm_ws(str(addr.get("addressLocality") or ""))
                        loc_country = norm_ws(str(addr.get("addressCountry") or ""))
                        if loc_city and loc_country:
                            region = f"{loc_city}, {loc_country}"
                        elif loc_city or loc_country:
                            region = loc_city or loc_country
                    elif isinstance(addr, str) and addr.strip():
                        addr_parts.append(norm_ws(addr))
                    venue = venue_name
                    location_str = ", ".join(p for p in [venue_name, *addr_parts] if p) or None
                elif isinstance(loc_raw, str) and loc_raw.strip():
                    location_str = norm_ws(loc_raw)
                    venue, region = extract_location_and_region(location_str, None)

                if location_str and (venue is None or region is None):
                    ext_venue, ext_region = extract_location_and_region(location_str, None)
                    venue = venue or ext_venue
                    region = region or ext_region

                org_raw = ev.get("organizer")
                organizer: str | None = None
                if isinstance(org_raw, Mapping) and org_raw.get("name"):
                    organizer = norm_ws(str(org_raw["name"]))
                elif isinstance(org_raw, str) and org_raw.strip():
                    organizer = norm_ws(org_raw)

                offers = ev.get("offers")
                offer_obj: Mapping[str, Any] | None = None
                if isinstance(offers, list) and offers and isinstance(offers[0], Mapping):
                    offer_obj = offers[0]
                elif isinstance(offers, Mapping):
                    offer_obj = offers

                booking_url: str | None = None
                booking_status = BookingStatus.UNKNOWN
                if offer_obj is not None:
                    if offer_obj.get("url"):
                        booking_url = assert_allowed_platform_url(
                            urljoin(source_url, str(offer_obj["url"]))
                        )
                    booking_status = _schema_availability_to_booking_status(
                        str(offer_obj.get("availability") or "")
                    )
                if booking_status is BookingStatus.UNKNOWN and combined_text:
                    booking_status = detect_booking_status(combined_text)

                poster_raw = ev.get("image")
                poster_url: str | None = None
                if isinstance(poster_raw, list) and poster_raw:
                    poster_url = assert_allowed_platform_url(
                        urljoin(source_url, str(poster_raw[0]))
                    )
                elif isinstance(poster_raw, str) and poster_raw.strip():
                    poster_url = assert_allowed_platform_url(
                        urljoin(source_url, poster_raw.strip())
                    )

                ev_url = (
                    assert_allowed_platform_url(urljoin(source_url, str(ev["url"])))
                    if ev.get("url")
                    else source_url
                )
                kind, cat = classify_activity(combined_text)
                results.append(
                    ParsedWebEvent(
                        strategy="json_ld",
                        source_url=source_url,
                        raw_sha256=raw_sha,
                        title=title,
                        activity_category=cat,
                        kind=kind,
                        organizer=organizer,
                        region=region,
                        venue=venue,
                        location=location_str,
                        start_date=start_d,
                        end_date=end_d or start_d,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        time_zone=tz,
                        drivers=extract_drivers(combined_text),
                        official_announcement_url=ev_url,
                        booking_url=booking_url,
                        booking_status=booking_status,
                        lifecycle=_schema_event_status_to_lifecycle(
                            str(ev.get("eventStatus") or "")
                        ),
                        poster_url=poster_url,
                        summary=desc,
                    )
                )
        return results

    def parse_ical(self, ics_text: str, source_url: str) -> list[ParsedWebEvent]:
        assert_allowed_platform_url(source_url)
        lines = _unfold_ical_lines(ics_text)
        raw_sha = _sha256_text(ics_text)
        events: list[ParsedWebEvent] = []
        in_event = False
        props: dict[str, tuple[str, dict[str, str]]] = {}

        for line in lines:
            upper = line.strip().upper()
            if upper == "BEGIN:VEVENT":
                in_event = True
                props = {}
                continue
            if upper == "END:VEVENT" and in_event:
                in_event = False
                title = _unescape_ical_value(props["SUMMARY"][0]) if "SUMMARY" in props else None
                desc = (
                    _unescape_ical_value(props["DESCRIPTION"][0])
                    if "DESCRIPTION" in props
                    else None
                )
                loc_val = (
                    _unescape_ical_value(props["LOCATION"][0]) if "LOCATION" in props else None
                )
                tz_hint = props["DTSTART"][1].get("TZID") if "DTSTART" in props else None
                start_d, starts_at, tz = _parse_flexible_datetime(
                    props["DTSTART"][0] if "DTSTART" in props else None,
                    tz_hint=tz_hint,
                )
                end_d, ends_at, _ = _parse_flexible_datetime(
                    props["DTEND"][0] if "DTEND" in props else None,
                    tz_hint=props["DTEND"][1].get("TZID") if "DTEND" in props else tz_hint,
                )
                ev_url = (
                    assert_allowed_platform_url(urljoin(source_url, props["URL"][0].strip()))
                    if "URL" in props and props["URL"][0].strip()
                    else None
                )
                org_raw = props["ORGANIZER"][0] if "ORGANIZER" in props else None
                organizer: str | None = None
                if org_raw:
                    organizer = props["ORGANIZER"][1].get("CN") or org_raw.replace("mailto:", "")
                    organizer = _unescape_ical_value(organizer) or None

                status_raw = props["STATUS"][0].upper() if "STATUS" in props else ""
                lifecycle = EventLifecycle.SCHEDULED
                if "CANCELLED" in status_raw:
                    lifecycle = EventLifecycle.CANCELLED

                venue, region = extract_location_and_region(loc_val or "", loc_val)
                combined = " ".join(p for p in (title, desc) if p)
                kind, cat = classify_activity(combined)
                events.append(
                    ParsedWebEvent(
                        strategy="ical_vevent",
                        source_url=source_url,
                        raw_sha256=raw_sha,
                        title=title,
                        activity_category=cat,
                        kind=kind,
                        organizer=organizer,
                        region=region,
                        venue=venue,
                        location=loc_val,
                        start_date=start_d,
                        end_date=end_d or start_d,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        time_zone=tz,
                        drivers=extract_drivers(combined),
                        official_announcement_url=ev_url or source_url,
                        booking_url=ev_url,
                        booking_status=detect_booking_status(combined),
                        lifecycle=lifecycle,
                        summary=desc,
                    )
                )
                continue

            if in_event and ":" in line:
                key_part, val_part = line.split(":", 1)
                key_segments = key_part.split(";")
                prop_name = key_segments[0].strip().upper()
                params: dict[str, str] = {}
                for seg in key_segments[1:]:
                    if "=" in seg:
                        pk, pv = seg.split("=", 1)
                        params[pk.strip().upper()] = pv.strip().strip('"')
                props[prop_name] = (val_part.strip(), params)

        return events

    def parse_rss_or_atom(self, xml_text: str, source_url: str) -> list[ParsedWebEvent]:
        assert_allowed_platform_url(source_url)
        raw_sha = _sha256_text(xml_text)
        root = DefusedET.fromstring(xml_text)
        events: list[ParsedWebEvent] = []

        # RSS 2.0 <channel><item>
        for item in root.findall(".//item"):
            title = norm_ws(item.findtext("title") or "") or None
            link_raw = (item.findtext("link") or "").strip()
            link = (
                assert_allowed_platform_url(urljoin(source_url, link_raw))
                if link_raw
                else source_url
            )
            desc = norm_ws(re.sub(r"<[^>]+>", " ", item.findtext("description") or "")) or None
            pub_raw = item.findtext("pubDate")
            _, pub_dt, _ = _parse_flexible_datetime(pub_raw)
            combined = " ".join(p for p in (title, desc) if p)
            dw = extract_date_window(combined)
            venue, region = extract_location_and_region(combined, None)
            kind, cat = classify_activity(combined)
            events.append(
                ParsedWebEvent(
                    strategy="rss_atom",
                    source_url=source_url,
                    raw_sha256=raw_sha,
                    title=title,
                    activity_category=cat,
                    kind=kind,
                    organizer=norm_ws(item.findtext("author") or "") or None,
                    region=region,
                    venue=venue,
                    location=f"{venue}, {region}" if venue and region else (venue or region),
                    start_date=dw.start_date,
                    end_date=dw.end_date,
                    starts_at=dw.starts_at,
                    ends_at=dw.ends_at,
                    time_zone=dw.time_zone,
                    drivers=extract_drivers(combined),
                    official_announcement_url=link,
                    booking_status=detect_booking_status(combined),
                    summary=desc,
                    announced_at=pub_dt,
                )
            )

        # Atom <entry>
        atom_ns = "{http://www.w3.org/2005/Atom}"
        entries = root.findall(f".//{atom_ns}entry") or root.findall(".//entry")
        for entry in entries:
            title_el = entry.find(f"{atom_ns}title")
            if title_el is None:
                title_el = entry.find("title")
            title = norm_ws("".join(title_el.itertext())) if title_el is not None else None

            link_el = entry.find(f"{atom_ns}link")
            if link_el is None:
                link_el = entry.find("link")
            href = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
            link = assert_allowed_platform_url(urljoin(source_url, href)) if href else source_url

            sum_el = entry.find(f"{atom_ns}summary")
            if sum_el is None:
                sum_el = entry.find(f"{atom_ns}content")
            if sum_el is None:
                sum_el = entry.find("summary")
            desc = (
                norm_ws(re.sub(r"<[^>]+>", " ", "".join(sum_el.itertext())))
                if sum_el is not None
                else None
            )
            upd_el = entry.find(f"{atom_ns}published")
            if upd_el is None:
                upd_el = entry.find(f"{atom_ns}updated")
            _, pub_dt, _ = _parse_flexible_datetime(
                "".join(upd_el.itertext()) if upd_el is not None else None
            )

            combined = " ".join(p for p in (title, desc) if p)
            dw = extract_date_window(combined)
            venue, region = extract_location_and_region(combined, None)
            kind, cat = classify_activity(combined)
            events.append(
                ParsedWebEvent(
                    strategy="rss_atom",
                    source_url=source_url,
                    raw_sha256=raw_sha,
                    title=title,
                    activity_category=cat,
                    kind=kind,
                    region=region,
                    venue=venue,
                    location=f"{venue}, {region}" if venue and region else (venue or region),
                    start_date=dw.start_date,
                    end_date=dw.end_date,
                    starts_at=dw.starts_at,
                    ends_at=dw.ends_at,
                    time_zone=dw.time_zone,
                    drivers=extract_drivers(combined),
                    official_announcement_url=link,
                    booking_status=detect_booking_status(combined),
                    summary=desc,
                    announced_at=pub_dt,
                )
            )
        return events

    def parse_opengraph(self, html: str, source_url: str) -> ParsedWebEvent | None:
        assert_allowed_platform_url(source_url)
        sel = Selector(html, url=source_url)
        raw_sha = _sha256_text(html)

        def _meta(prop: str) -> str | None:
            nodes = sel.css(f'meta[property="{prop}"]') or sel.css(f'meta[name="{prop}"]')
            if not nodes:
                return None
            val = norm_ws(str(nodes[0].attrib.get("content", "")))
            return val or None

        title = _meta("og:title")
        desc = _meta("og:description") or _meta("description")
        poster = _meta("og:image:secure_url") or _meta("og:image")
        og_url = _meta("og:url")
        site_name = _meta("og:site_name")
        pub_time = _meta("article:published_time")

        if not title and not desc:
            return None

        combined = " ".join(p for p in (title, desc) if p)
        dw = extract_date_window(combined)
        venue, region = extract_location_and_region(combined, None)
        kind, cat = classify_activity(combined)
        _, announced_dt, _ = _parse_flexible_datetime(pub_time)

        return ParsedWebEvent(
            strategy="opengraph",
            source_url=source_url,
            raw_sha256=raw_sha,
            title=title,
            activity_category=cat,
            kind=kind,
            organizer=site_name,
            region=region,
            venue=venue,
            location=f"{venue}, {region}" if venue and region else (venue or region),
            start_date=dw.start_date,
            end_date=dw.end_date,
            starts_at=dw.starts_at,
            ends_at=dw.ends_at,
            time_zone=dw.time_zone,
            drivers=extract_drivers(combined),
            official_announcement_url=(
                assert_allowed_platform_url(urljoin(source_url, og_url)) if og_url else source_url
            ),
            booking_status=detect_booking_status(combined),
            poster_url=(
                assert_allowed_platform_url(urljoin(source_url, poster)) if poster else None
            ),
            summary=desc,
            announced_at=announced_dt,
        )

    def parse_scrapling_css(
        self,
        html: str,
        source_url: str,
        *,
        selectors: Mapping[str, str] | None = None,
    ) -> ParsedWebEvent | None:
        assert_allowed_platform_url(source_url)
        sel = Selector(html, url=source_url)
        raw_sha = _sha256_text(html)
        css_map = dict(selectors or {})

        def _text_first(query: str) -> str | None:
            nodes = sel.css(query)
            if not nodes:
                return None
            txt = norm_ws(" ".join(str(x) for x in nodes[0].css("::text").getall()))
            return txt or None

        title = _text_first(css_map.get("title", "h1"))
        date_text = _text_first(css_map["date"]) if "date" in css_map else _text_first("time")
        venue_text = (
            _text_first(css_map["venue"])
            if "venue" in css_map
            else _text_first('[itemprop="location"], .venue, .location')
        )
        desc_text = (
            _text_first(css_map["summary"])
            if "summary" in css_map
            else _text_first("main p, article p, .event-description")
        )
        org_text = _text_first(css_map["organizer"]) if "organizer" in css_map else None

        booking_url: str | None = None
        booking_sel = css_map.get("booking_url", 'a[href*="book"], a[href*="ticket"], a.book-now')
        b_nodes = sel.css(booking_sel)
        if b_nodes and b_nodes[0].attrib.get("href"):
            booking_url = assert_allowed_platform_url(
                urljoin(source_url, str(b_nodes[0].attrib["href"]))
            )

        if not any((title, date_text, venue_text, desc_text, booking_url)):
            return None

        combined = " ".join(p for p in (title, date_text, venue_text, desc_text) if p)
        dw = extract_date_window(combined)
        venue, region = extract_location_and_region(combined, venue_text)
        kind, cat = classify_activity(combined)

        return ParsedWebEvent(
            strategy="scrapling_css",
            source_url=source_url,
            raw_sha256=raw_sha,
            title=title,
            activity_category=cat,
            kind=kind,
            organizer=org_text,
            region=region,
            venue=venue or venue_text,
            location=venue_text or (f"{venue}, {region}" if venue and region else region),
            start_date=dw.start_date,
            end_date=dw.end_date,
            starts_at=dw.starts_at,
            ends_at=dw.ends_at,
            time_zone=dw.time_zone,
            drivers=extract_drivers(combined),
            official_announcement_url=source_url,
            booking_url=booking_url,
            booking_status=detect_booking_status(combined),
            summary=desc_text,
        )

    def parse(
        self,
        content: str,
        source_url: str,
        *,
        content_type: str | None = None,
        css_selectors: Mapping[str, str] | None = None,
    ) -> list[ParsedWebEvent]:
        """Parse web/feed content using all applicable strategies in deterministic order."""
        assert_allowed_platform_url(source_url)
        stripped = content.lstrip()
        ctype = (content_type or "").lower()

        if "text/calendar" in ctype or stripped.startswith("BEGIN:VCALENDAR"):
            return self.parse_ical(content, source_url)
        if (
            "application/rss+xml" in ctype
            or "application/atom+xml" in ctype
            or stripped.startswith("<?xml")
            or stripped.startswith("<rss")
            or stripped.startswith("<feed")
        ):
            return self.parse_rss_or_atom(content, source_url)

        results: list[ParsedWebEvent] = []
        results.extend(self.parse_json_ld(content, source_url))
        og = self.parse_opengraph(content, source_url)
        if og is not None:
            results.append(og)
        css_res = self.parse_scrapling_css(content, source_url, selectors=css_selectors)
        if css_res is not None:
            results.append(css_res)
        return results
