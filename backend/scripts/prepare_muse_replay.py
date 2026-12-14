"""Offline import of a redacted Muse event snapshot and a separate editorial review.

No HTTP, credentials, producer receipts, outbox updates or revision counters.
The stable event ID spans posts. A post URL alone is not an event identity.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from paddock_service.intelligence import validate_https_url
from scripts.check_muse_publication import validate_permalink
from scripts.social_sources import validate_source


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Snapshot(Input):
    event_id: str = Field(pattern=r"^evt-[A-Za-z0-9_-]{1,72}$")
    source_platform: Literal[
        "instagram", "official", "xiaohongshu", "douyin", "threads"
    ] = "instagram"
    event_name: str = Field(min_length=1, max_length=300)
    event_type: str
    source_account: str = Field(pattern=r"^@?[A-Za-z0-9_.]{1,30}$")
    organizer: str | None
    country: str | None
    city: str | None
    venue: str | None
    post_url: str
    post_published_at: AwareDatetime | None
    start_datetime: AwareDatetime | None
    end_datetime: AwareDatetime | None
    timezone: str
    first_seen_at: AwareDatetime
    last_checked_at: AwareDatetime
    drivers: list[str]
    confidence: Literal["high", "medium", "low"]
    verification_status: Literal["verified", "unverified"]
    booking_status: str | None
    booking_url: str | None
    change_summary: str | None = None


class Review(Input):
    """Dates and scope come from a separately checked public announcement."""

    event_id: str
    post_url: str
    announcement: str
    first_day: date
    last_day: date
    time_scope: Literal["whole_event", "session_only"]
    booking_status: Literal["unknown", "closed", "sold_out"] = "unknown"


def prepare(snapshot: Snapshot, review: Review | None) -> dict[str, Any] | None:
    if (snapshot.verification_status != "verified" or snapshot.confidence == "low"
            or review is None):
        return None
    if (review.event_id, review.post_url) != (snapshot.event_id, snapshot.post_url):
        raise ValueError("Review and source revision do not match")
    if snapshot.source_platform == "official":
        if snapshot.post_url != review.announcement:
            raise ValueError("the reviewed organizer page must be the source")
    elif (
        snapshot.source_platform == "instagram"
        and "source_platform" not in snapshot.model_fields_set
    ):
        # Legacy Instagram sender. Preserve its historical permalink contract.
        validate_permalink(snapshot.post_url)
    elif validate_source(snapshot.source_platform, snapshot.post_url) != snapshot.post_url:
        raise ValueError("review the canonical social permalink before issuing a ticket")
    validate_https_url(review.announcement)
    zone = ZoneInfo(snapshot.timezone)
    if snapshot.first_seen_at > snapshot.last_checked_at or review.last_day < review.first_day:
        raise ValueError("Invalid date order")
    if snapshot.end_datetime and (
        not snapshot.start_datetime or snapshot.end_datetime < snapshot.start_datetime
    ):
        raise ValueError("Invalid interval")
    mapping = {
        "fan event": ("other", "team_fan_event"),
        "team fan event": ("other", "team_fan_event"),
        "fan festival": ("other", "team_fan_event"),
        "pop-up": ("popup", "popup_store"),
        "brand pop-up": ("popup", "popup_store"),
        "pop-up exhibition": ("popup", "f1_exhibition"),
        "driver meet & greet": ("other", "driver_appearance"),
        "driver appearance": ("other", "driver_appearance"),
        "sponsor activation": ("other", "sponsor_activation"),
        "watch party": ("watch_party", "other"),
        "motorsport exhibition": ("other", "f1_exhibition"),
    }
    key = snapshot.event_type.strip().casefold()
    if key not in mapping:
        return None
    kind, category = mapping[key]
    facts: dict[str, Any] = {
        "title": snapshot.event_name,
        "kind": kind,
        "activity_category": category,
        "organizer": snapshot.organizer,
        "venue": snapshot.venue,
        "region": snapshot.country,
        "location": ", ".join(filter(None, (snapshot.venue, snapshot.city, snapshot.country))),
        "start_date": review.first_day.isoformat(),
        "end_date": review.last_day.isoformat(),
        "time_zone": snapshot.timezone,
        "drivers": snapshot.drivers,
        "official_announcement_url": review.announcement,
        "booking_status": review.booking_status,
    }
    for key, instant, day in (("starts_at", snapshot.start_datetime, review.first_day),
                              ("ends_at", snapshot.end_datetime, review.last_day)):
        if instant is None:
            continue
        local = instant.astimezone(zone)
        if not review.first_day <= local.date() <= review.last_day:
            raise ValueError("Timestamp outside reviewed venue dates")
        if review.time_scope == "whole_event":
            if local.date() != day:
                raise ValueError("Timestamp does not match event boundary")
            facts[key] = local.isoformat()
    return {
        "post_id": snapshot.event_id,
        "account_handle": snapshot.source_account,
        "permalink": snapshot.post_url,
        "observed_at": snapshot.last_checked_at.isoformat(),
        "facts": {k: v for k, v in facts.items() if v is not None},
    }


def read(path: Path) -> bytes:
    if not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a small redacted file")
    return path.read_bytes()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        snapshot = Snapshot.model_validate_json(read(args.snapshot))
        review = Review.model_validate_json(read(args.review)) if args.review else None
        value = prepare(snapshot, review)
        if value is None:
            print("needs_review: no replay file created")
            return 2
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(value, out, indent=2, ensure_ascii=False)
        print("Prepared for isolated replay only")
        return 0
    except (ValueError, ValidationError, KeyError, OSError) as exc:
        print(f"Cannot prepare replay ({type(exc).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
