"""Verbatim projection from canonical EventRevision to iOS 26 DropEvent.swift Codable JSON."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from paddock_service.intelligence import EventLifecycle, TeamLivery, booking_entry
from paddock_service.models import EventRevisionModel, ObservationModel
from paddock_service.schemas import IOSDropEventWire, IOSEventSourceWire

IOSTeam = Literal["mercedes", "ferrari", "mclaren", "redbull"]
IOSCategory = Literal["popup", "merchDrop", "watchParty"]

TEAM_DEFAULT_HEX: dict[str, str] = {
    "mercedes": "00D2BE",
    "ferrari": "DC0000",
    "mclaren": "FF8000",
    "redbull": "3671C6",
    "f1_official": "E10600",
}


def format_ios_iso8601(dt: datetime) -> str:
    """Format as whole-second UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`) for Swift `.iso8601`."""
    return dt.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def map_ios_team(rev: EventRevisionModel) -> IOSTeam:
    """Safely project constructor/official team onto `{mercedes, ferrari, mclaren, redbull}`."""
    if rev.team == "mercedes":
        return "mercedes"
    if rev.team == "ferrari":
        return "ferrari"
    if rev.team == "mclaren":
        return "mclaren"
    if rev.team == "redbull":
        return "redbull"

    haystack = " ".join(
        part for part in (rev.title, rev.organizer or "", rev.summary or "") if part
    ).casefold()
    if any(
        k in haystack for k in ("ferrari", "maranello", "modena", "monza", "tifosi", "scuderia")
    ):
        return "ferrari"
    if any(k in haystack for k in ("mclaren", "papaya", "woking", "lando", "piastri")):
        return "mclaren"
    if any(k in haystack for k in ("red bull", "redbull", "verstappen", "milton keynes", "rb")):
        return "redbull"
    if any(k in haystack for k in ("mercedes", "silver arrows", "petronas", "brackley")):
        return "mercedes"
    if (rev.accent_hex or "").upper() in ("E10600", "DC0000"):
        return "ferrari"
    return "mercedes"


def map_ios_category(rev: EventRevisionModel) -> IOSCategory:
    """Safely project canonical kind + activity_category onto `{popup, merchDrop, watchParty}`."""
    if rev.kind == "merch_drop":
        return "merchDrop"
    if rev.kind == "watch_party" or rev.activity_category in (
        "f1_arcade_event",
        "race_weekend",
    ):
        return "watchParty"
    if rev.activity_category == "themed_exhibition_collab" and any(
        token in (rev.title + " " + (rev.summary or "")).casefold()
        for token in ("drop", "merch", "collection", "collab", "kit", "apparel", "lego", "puma")
    ):
        return "merchDrop"
    return "popup"


def project_ios_drop_event(
    rev: EventRevisionModel,
    supporting_observations: Sequence[ObservationModel],
    *,
    preserve_null_team: bool = False,
) -> IOSDropEventWire:
    """Project a published EventRevision and its observations into IOSDropEventWire."""
    projected_team: TeamLivery | None
    if preserve_null_team:
        projected_team = TeamLivery(rev.team) if rev.team else None
        fallback_hex = TEAM_DEFAULT_HEX.get(rev.team or "", "77777D")
    else:
        safe_team = map_ios_team(rev)
        projected_team = TeamLivery(safe_team)
        fallback_hex = TEAM_DEFAULT_HEX.get(rev.team or "", TEAM_DEFAULT_HEX[safe_team])

    ios_category = map_ios_category(rev)
    accent = rev.accent_hex.upper() if rev.accent_hex else fallback_hex
    entry = booking_entry(
        rev.lifecycle, rev.booking_status, rev.booking_url, rev.official_announcement_url
    )
    channel = rev.booking_channel or ""
    booking_channel = entry or (
        "预约渠道待公布" if not channel or "://" in channel else channel
    )
    location = (
        rev.location
        or ", ".join(part for part in (rev.venue, rev.region) if part)
        or "地点待公布"
    )
    if rev.summary:
        summary = rev.summary
    else:
        parts = [f"{rev.title} · 主办方：{rev.organizer or 'Formula 1'}"]
        if rev.drivers:
            parts.append(f"车手：{', '.join(rev.drivers)}")
        if rev.booking_status and rev.booking_status != "unknown":
            parts.append(f"预约状态：{rev.booking_status}")
        summary = " · ".join(parts)

    cover_title = rev.cover_title or rev.title[:120]
    edition = rev.edition or "PADDOCK"
    tz_id = rev.time_zone or "GMT"

    ordered_obs = sorted(supporting_observations, key=lambda o: (o.observed_at, str(o.id)))
    earliest_observed = ordered_obs[0].observed_at if ordered_obs else rev.published_at
    announced_dt = rev.announced_at or earliest_observed

    seen_sources: dict[str, ObservationModel] = {}
    for obs in ordered_obs:
        prev = seen_sources.get(obs.source_id)
        if prev is None or obs.observed_at >= prev.observed_at:
            seen_sources[obs.source_id] = obs

    attributions = [
        IOSEventSourceWire(
            sourceID=obs.source_id,
            sourceURL=obs.source_url,
            observedAt=format_ios_iso8601(obs.observed_at),
        )
        for obs in sorted(seen_sources.values(), key=lambda o: o.observed_at, reverse=True)
    ]

    return IOSDropEventWire(
        id=rev.event_id,
        title=rev.title,
        team=projected_team,
        category=ios_category,
        location=location,
        bookingStartTime=format_ios_iso8601(rev.booking_at) if rev.booking_at else None,
        bookingChannel=booking_channel,
        posterURL=rev.poster_url or "",
        accentHex=accent,
        summary=summary,
        coverTitle=cover_title,
        edition=edition,
        timeZoneID=tz_id,
        announcedAt=format_ios_iso8601(announced_dt),
        revision=rev.revision,
        publishedLifecycle=EventLifecycle(rev.lifecycle),
        startDate=rev.start_date.isoformat() if rev.start_date else None,
        endDate=rev.end_date.isoformat() if rev.end_date else None,
        startsAt=format_ios_iso8601(rev.starts_at) if rev.starts_at else None,
        endsAt=format_ios_iso8601(rev.ends_at) if rev.ends_at else None,
        attributions=attributions,
    )
