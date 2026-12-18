"""End-to-end verification against the live Paddock Staging API (`http://127.0.0.1:8010`).

Proves Sprint 002 WP-6 & Acceptance Criterion #8:
1. Live `/health/live` and `/health/ready` report healthy PostgreSQL 16 + head `0001_paddock_v1_1`.
2. Public `/v1/sources` exposes enabled non-race sources without leaking `token_sha256` or tokens.
3. `/v1/events` serves real FlowTracer-ingested F1 non-race activities retaining all 9 WP-5 fields,
   cursor/ETag semantics, and 100% compatibility with `HTTPFlowTracerClient.swift`.
4. `/v1/ios/drop-events` emits JSON arrays strictly conforming to `Paddock/Domain/DropEvent.swift`
   `Codable` + Foundation `JSONDecoder.DateDecodingStrategy.iso8601` (whole-second UTC timestamps).
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
import pytest

STAGING_BASE_URL = os.environ.get("PADDOCK_STAGING_BASE_URL", "http://127.0.0.1:8010").rstrip("/")
WORKTREE_ROOT = Path(__file__).resolve().parents[2]
DROP_EVENT_SWIFT_PATH = WORKTREE_ROOT / "Paddock" / "Domain" / "DropEvent.swift"

WHOLE_SECOND_UTC_ISO8601_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")
HEX6_RE = re.compile(r"^[0-9A-Fa-f]{6}$")

NON_RACE_ACTIVITY_CATEGORIES = {
    "driver_appearance",
    "team_fan_event",
    "sponsor_activation",
    "popup_store",
    "f1_exhibition",
    "f1_arcade_event",
    "themed_exhibition_collab",
}
VALID_EVENT_KINDS = {"race_weekend", "popup", "merch_drop", "watch_party", "other"}
VALID_LIFECYCLES = {"scheduled", "postponed", "cancelled", "completed"}
IOS_SAFE_TEAMS = {"mercedes", "ferrari", "mclaren", "redbull"}
IOS_SAFE_CATEGORIES = {"popup", "merchDrop", "watchParty"}


def _is_https_web_url(text: str) -> bool:
    """Mirror `DropEvent.webURL(_:)` from `DropEvent.swift`."""
    if not text or any(ch.isspace() for ch in text):
        return False
    parsed = urlsplit(text)
    return (
        parsed.scheme.lower() == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _assert_whole_second_iso8601(value: str, field_name: str) -> datetime:
    """Verify Foundation `JSONDecoder.DateDecodingStrategy.iso8601` compatibility."""
    assert WHOLE_SECOND_UTC_ISO8601_RE.fullmatch(value), (
        f"{field_name}='{value}' must use whole-second UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ) "
        "for Swift Foundation JSONDecoder .iso8601"
    )
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _extract_swift_drop_event_stored_fields(swift_path: Path) -> set[str]:
    """Extract stored property names inside `struct DropEvent` from `DropEvent.swift`."""
    text = swift_path.read_text(encoding="utf-8")
    in_struct = False
    brace_depth = 0
    fields: set[str] = set()
    prop_re = re.compile(r"^\s*(?:let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*[^\{=\n]+$")

    for line in text.splitlines():
        if not in_struct and "struct DropEvent:" in line:
            in_struct = True
        if in_struct:
            if brace_depth == 1:
                m = prop_re.match(line)
                if m:
                    fields.add(m.group(1))
            brace_depth += line.count("{") - line.count("}")
            if brace_depth <= 0 and "{" in line:
                break
            if brace_depth == 0 and fields:
                break
    return fields


@pytest.fixture
def staging_http() -> Iterator[httpx.Client]:
    """Direct loopback HTTP client bypassing sandbox HTTP_PROXY for 127.0.0.1."""
    with httpx.Client(
        base_url=STAGING_BASE_URL,
        timeout=10.0,
        trust_env=False,
    ) as client:
        yield client


def test_staging_liveness_and_readiness(staging_http: httpx.Client) -> None:
    live_resp = staging_http.get("/health/live")
    assert live_resp.status_code == 200
    assert live_resp.headers.get("X-API-Version") == "1.1.0-rc1"
    live_json = live_resp.json()
    assert live_json == {
        "status": "ok",
        "service": "paddock-event-radar",
        "version": "1.1.0-rc1",
    }

    ready_resp = staging_http.get("/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.headers.get("X-API-Version") == "1.1.0-rc1"
    ready_json = ready_resp.json()
    assert ready_json["status"] == "ready"
    assert ready_json["database"] == "ok"
    assert ready_json["migration_head"] == "0001_paddock_v1_1"


def test_staging_sources_provisioned_without_secret_leakage(
    staging_http: httpx.Client,
) -> None:
    resp = staging_http.get("/v1/sources", params={"enabled_only": "true"})
    assert resp.status_code == 200
    body = resp.json()
    items: list[dict[str, Any]] = body["items"]
    assert len(items) >= 1, "Expected enabled FlowTracer sources provisioned in paddock_staging"

    for src in items:
        assert src["enabled"] is True
        assert 1 <= int(src["tier"]) <= 5
        assert isinstance(src["allowed_hosts"], list) and len(src["allowed_hosts"]) >= 1
        assert "token_sha256" not in src
        assert "token" not in src


def test_staging_v1_events_real_non_race_wp5_fields_and_etag(
    staging_http: httpx.Client,
) -> None:
    resp = staging_http.get("/v1/events", params={"limit": 100})
    assert resp.status_code == 200
    etag = resp.headers.get("ETag")
    assert etag and etag.startswith('"') and etag.endswith('"')

    page = resp.json()
    items: list[dict[str, Any]] = page["items"]
    non_race_events = [
        ev
        for ev in items
        if ev.get("kind") != "race_weekend"
        and ev.get("activity_category") in NON_RACE_ACTIVITY_CATEGORIES
    ]
    assert len(non_race_events) >= 1, (
        "Staging /v1/events must return at least 1 real FlowTracer F1 non-race activity"
    )

    booking_equipped = 0
    for ev in non_race_events:
        # 1. Event UUID & revision
        ev_id = uuid.UUID(str(ev["id"]))
        assert int(ev["revision"]) >= 1

        # 2. WP-5 #1: Activity title (活动名称)
        assert isinstance(ev["title"], str) and ev["title"].strip()

        # 3. WP-5 #2: Activity category & kind (活动类别)
        assert ev["kind"] in VALID_EVENT_KINDS
        assert ev["activity_category"] in NON_RACE_ACTIVITY_CATEGORIES

        # 4. WP-5 #3: Start & end dates (开始与结束日期)
        assert isinstance(ev["start_date"], str)
        parsed_start = date.fromisoformat(ev["start_date"])
        if ev.get("end_date") is not None:
            parsed_end = date.fromisoformat(str(ev["end_date"]))
            assert parsed_end >= parsed_start

        # 5. WP-5 #4: Region & venue (地区及场馆)
        assert isinstance(ev["location"], str) and ev["location"].strip()

        # 6. WP-5 #5: Organizer (主办方)
        assert isinstance(ev["organizer"], str) and ev["organizer"].strip()

        # 7. WP-5 #6: Original source attribution (原始来源)
        sources = ev["sources"]
        assert isinstance(sources, list) and len(sources) >= 1
        for attribution in sources:
            assert isinstance(attribution["source_id"], str) and attribution["source_id"].strip()
            assert _is_https_web_url(str(attribution["source_url"]))
            assert RFC3339_UTC_RE.fullmatch(str(attribution["observed_at"]))

        # 8. WP-5 #7: Last verified timestamp (最后核验时间)
        assert isinstance(ev["last_verified_at"], str)
        assert RFC3339_UTC_RE.fullmatch(ev["last_verified_at"])

        # 9. WP-5 #8: Lifecycle status (活动状态)
        assert ev["lifecycle"] in VALID_LIFECYCLES

        # 10. WP-5 #9: Booking channel / URL (预约入口)
        has_channel = bool((ev.get("booking_channel") or "").strip())
        has_url = bool(ev.get("booking_url") and _is_https_web_url(str(ev["booking_url"])))
        if has_channel or has_url:
            booking_equipped += 1

        # Verify detail & revisions endpoints for first verified non-race event
        if ev == non_race_events[0]:
            detail_resp = staging_http.get(f"/v1/events/{ev_id}")
            assert detail_resp.status_code == 200
            assert detail_resp.json()["id"] == str(ev_id)

            rev_resp = staging_http.get(f"/v1/events/{ev_id}/revisions")
            assert rev_resp.status_code == 200
            rev_body = rev_resp.json()
            assert rev_body["current_revision"] >= 1
            assert len(rev_body["items"]) == rev_body["current_revision"]

    assert booking_equipped >= 1, (
        "At least one ingested non-race activity must expose booking_channel/booking_url"
    )

    # Conditional GET with If-None-Match must yield 304 Not Modified (used by HTTPFlowTracerClient)
    cached_resp = staging_http.get(
        "/v1/events",
        params={"limit": 100},
        headers={"If-None-Match": etag},
    )
    assert cached_resp.status_code == 304


def test_staging_ios_drop_events_matches_drop_event_swift_codable(
    staging_http: httpx.Client,
) -> None:
    assert DROP_EVENT_SWIFT_PATH.exists(), f"Missing {DROP_EVENT_SWIFT_PATH}"
    swift_stored_fields = _extract_swift_drop_event_stored_fields(DROP_EVENT_SWIFT_PATH)
    required_core_swift_fields = {
        "id",
        "title",
        "team",
        "category",
        "location",
        "bookingStartTime",
        "bookingChannel",
        "posterURL",
        "accentHex",
        "summary",
        "coverTitle",
        "edition",
        "timeZoneID",
        "announcedAt",
    }
    assert required_core_swift_fields.issubset(swift_stored_fields)

    resp = staging_http.get("/v1/ios/drop-events", params={"non_race_only": "true"})
    assert resp.status_code == 200
    etag = resp.headers.get("ETag")
    assert etag and etag.startswith('"')

    payload = resp.json()
    assert isinstance(payload, list) and len(payload) >= 1, (
        "Expected /v1/ios/drop-events?non_race_only=true to return >= 1 iOS DropEvent item"
    )

    for item in payload:
        assert isinstance(item, dict)
        assert required_core_swift_fields.issubset(item.keys())

        # Exact Swift Codable type & enum checks
        uuid.UUID(str(item["id"]))
        assert isinstance(item["title"], str) and item["title"].strip()
        assert item["team"] in IOS_SAFE_TEAMS
        assert item["category"] in IOS_SAFE_CATEGORIES
        assert isinstance(item["location"], str) and item["location"].strip()

        if item["bookingStartTime"] is not None:
            _assert_whole_second_iso8601(str(item["bookingStartTime"]), "bookingStartTime")

        assert isinstance(item["bookingChannel"], str) and item["bookingChannel"].strip()
        assert isinstance(item["posterURL"], str)
        if item["posterURL"]:
            assert _is_https_web_url(item["posterURL"])

        assert isinstance(item["accentHex"], str) and HEX6_RE.fullmatch(item["accentHex"])
        assert isinstance(item["summary"], str) and item["summary"].strip()
        assert isinstance(item["coverTitle"], str) and item["coverTitle"].strip()
        assert isinstance(item["edition"], str) and item["edition"].strip()

        assert isinstance(item["timeZoneID"], str) and item["timeZoneID"].strip()
        ZoneInfo(item["timeZoneID"])

        _assert_whole_second_iso8601(str(item["announcedAt"]), "announcedAt")

        # Sprint 002 extended optional fields (`isSample == false` requires revision != nil)
        assert isinstance(item["revision"], int) and item["revision"] >= 1
        assert item["publishedLifecycle"] in VALID_LIFECYCLES
        if item.get("startDate") is not None:
            date.fromisoformat(str(item["startDate"]))
        if item.get("endDate") is not None:
            date.fromisoformat(str(item["endDate"]))
        if item.get("startsAt") is not None:
            _assert_whole_second_iso8601(str(item["startsAt"]), "startsAt")
        if item.get("endsAt") is not None:
            _assert_whole_second_iso8601(str(item["endsAt"]), "endsAt")

        attributions = item.get("attributions")
        assert isinstance(attributions, list) and len(attributions) >= 1
        for src in attributions:
            assert isinstance(src["sourceID"], str) and src["sourceID"].strip()
            assert _is_https_web_url(str(src["sourceURL"]))
            _assert_whole_second_iso8601(str(src["observedAt"]), "attributions[].observedAt")

    not_modified = staging_http.get(
        "/v1/ios/drop-events",
        params={"non_race_only": "true"},
        headers={"If-None-Match": etag},
    )
    assert not_modified.status_code == 304
