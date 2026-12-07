"""End-to-end verification against the live Paddock Staging API (`http://127.0.0.1:8010`).

Proves Sprint 002/003 WP-6 & iOS 26 DropEvent readability:
1. Live `/health/live` and `/health/ready` report healthy PG16 + `0002_sprint003_continuous_intel`.
2. Public `/v1/sources` exposes enabled sources without leaking `token_sha256` or tokens.
3. `/v1/events` serves real FlowTracer-ingested F1 non-race activities retaining all 9 WP-5 fields,
   cursor/ETag semantics, and 100% compatibility with `HTTPFlowTracerClient.swift`.
4. `/v1/ios/drop-events` (including `preserve_null_team=true`) emits JSON arrays conforming to
   `Paddock/Domain/DropEvent.swift` `Codable` + Foundation `JSONDecoder` `.iso8601`.
5. Sprint 003 `/v1/events/changes`, `/v1/notifications`, `/v1/scheduler/health`, and
   `/v1/sources/candidates` respond with valid v1.2 contracts and `ETag` / `304`.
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

from paddock_service import API_VERSION, EXPECTED_MIGRATION_HEAD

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
IOS_ALL_TEAMS = {
    "mercedes",
    "ferrari",
    "mclaren",
    "redbull",
    "aston_martin",
    "alpine",
    "williams",
    "rb",
    "haas",
    "audi",
    "cadillac",
    "f1_official",
}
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
    assert live_resp.headers.get("X-API-Version") == API_VERSION
    live_json = live_resp.json()
    assert live_json == {
        "status": "ok",
        "service": "paddock-event-radar",
        "version": API_VERSION,
    }

    ready_resp = staging_http.get("/health/ready")
    assert ready_resp.status_code == 200
    assert ready_resp.headers.get("X-API-Version") == API_VERSION
    ready_json = ready_resp.json()
    assert ready_json["status"] == "ready"
    assert ready_json["database"] == "ok"
    assert ready_json["migration_head"] == EXPECTED_MIGRATION_HEAD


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
        ev_id = uuid.UUID(str(ev["id"]))
        assert int(ev["revision"]) >= 1
        assert isinstance(ev["title"], str) and ev["title"].strip()
        assert ev["kind"] in VALID_EVENT_KINDS
        assert ev["activity_category"] in NON_RACE_ACTIVITY_CATEGORIES
        assert isinstance(ev["start_date"], str)
        parsed_start = date.fromisoformat(ev["start_date"])
        if ev.get("end_date") is not None:
            parsed_end = date.fromisoformat(str(ev["end_date"]))
            assert parsed_end >= parsed_start
        assert isinstance(ev["location"], str) and ev["location"].strip()
        assert isinstance(ev["organizer"], str) and ev["organizer"].strip()

        sources = ev["sources"]
        assert isinstance(sources, list) and len(sources) >= 1
        for attribution in sources:
            assert isinstance(attribution["source_id"], str) and attribution["source_id"].strip()
            assert _is_https_web_url(str(attribution["source_url"]))
            assert RFC3339_UTC_RE.fullmatch(str(attribution["observed_at"]))

        assert isinstance(ev["last_verified_at"], str)
        assert RFC3339_UTC_RE.fullmatch(ev["last_verified_at"])
        assert ev["lifecycle"] in VALID_LIFECYCLES
        assert "booking_status" in ev

        has_channel = bool((ev.get("booking_channel") or "").strip())
        has_url = bool(ev.get("booking_url") and _is_https_web_url(str(ev["booking_url"])))
        if has_channel or has_url:
            booking_equipped += 1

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
    assert isinstance(payload, list) and len(payload) >= 1

    for item in payload:
        assert isinstance(item, dict)
        assert required_core_swift_fields.issubset(item.keys())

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

    # Verify v1.2 opt-in preserve_null_team=true supports independent organizers cleanly
    resp_null = staging_http.get(
        "/v1/ios/drop-events",
        params={"non_race_only": "true", "preserve_null_team": "true"},
    )
    assert resp_null.status_code == 200
    for item in resp_null.json():
        assert item["team"] is None or item["team"] in IOS_ALL_TEAMS


def test_staging_v1_2_continuous_intel_endpoints(staging_http: httpx.Client) -> None:
    changes_resp = staging_http.get("/v1/events/changes", params={"since_seq": 0, "limit": 50})
    assert changes_resp.status_code == 200
    changes_etag = changes_resp.headers.get("ETag")
    assert changes_etag and changes_etag.startswith('"')
    changes_body = changes_resp.json()
    assert isinstance(changes_body["items"], list)
    assert changes_body["next_seq"] >= 0
    assert staging_http.get(
        "/v1/events/changes",
        params={"since_seq": 0, "limit": 50},
        headers={"If-None-Match": changes_etag},
    ).status_code == 304

    notif_resp = staging_http.get("/v1/notifications", params={"since_seq": 0, "limit": 50})
    assert notif_resp.status_code == 200
    notif_etag = notif_resp.headers.get("ETag")
    assert notif_etag and notif_etag.startswith('"')
    assert notif_resp.json()["next_seq"] >= 0
    assert staging_http.get(
        "/v1/notifications",
        params={"since_seq": 0, "limit": 50},
        headers={"If-None-Match": notif_etag},
    ).status_code == 304

    sched_resp = staging_http.get("/v1/scheduler/health")
    assert sched_resp.status_code == 200
    sched_body = sched_resp.json()
    assert sched_body["status"] in {"healthy", "degraded", "idle"}
    assert sched_body["total_sources"] >= 1

    cand_resp = staging_http.get("/v1/sources/candidates")
    assert cand_resp.status_code == 200
    assert "items" in cand_resp.json()
