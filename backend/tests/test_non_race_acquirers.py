"""Unit and real PostgreSQL 16 end-to-end tests for WP-5 F1 non-race acquirers."""

from __future__ import annotations

import json
import re

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from acquirers import (
    BROWSER_DYNAMIC_ENABLED,
    DEFAULT_CAPTURES_PATH,
    DEFAULT_REGISTRY_PATH,
    build_idempotency_key,
    load_and_verify_non_race_captures,
    provision_non_race_sources,
    submit_observations_to_api,
    verify_non_race_registry,
)
from paddock_service.intelligence import ActivityCategory, EventKind
from paddock_service.models import SourceModel
from paddock_service.schemas import EventPageWire, IOSDropEventWire
from paddock_service.service import PaddockService

WHOLE_SECOND_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def test_non_race_registry_covers_all_seven_wp5_priorities() -> None:
    assert BROWSER_DYNAMIC_ENABLED is False
    by_id = verify_non_race_registry(DEFAULT_REGISTRY_PATH)
    assert len(by_id) == 11

    raw_bundle = json.loads(DEFAULT_CAPTURES_PATH.read_text(encoding="utf-8"))
    assert len(raw_bundle["robots_checks"]) == 9
    neg_ids = {item["capture_id"] for item in raw_bundle["negative_observations"]}
    assert "f1exhibition-home-cloudflare-403" in neg_ids
    assert "ferrari-robots-akamai-403" in neg_ids
    assert "lego-theme-path-404" in neg_ids


def test_scrapling_extractors_replay_all_nine_wp5_fields_from_retained_captures() -> None:
    observations = load_and_verify_non_race_captures(DEFAULT_CAPTURES_PATH)
    assert len(observations) == 8

    seen_categories: set[ActivityCategory] = set()
    for obs in observations:
        # Verify all 9 WP-5 required fields on every extracted non-race activity
        assert obs.facts.title.strip() != ""
        assert obs.facts.kind is not EventKind.RACE_WEEKEND
        assert obs.facts.activity_category is not None
        assert obs.facts.activity_category is not ActivityCategory.RACE_WEEKEND
        seen_categories.add(obs.facts.activity_category)
        assert obs.facts.start_date is not None
        assert obs.facts.end_date is not None
        assert obs.facts.end_date >= obs.facts.start_date
        assert obs.facts.location is not None and obs.facts.location.strip() != ""
        assert obs.facts.organizer is not None and obs.facts.organizer.strip() != ""
        assert obs.source_id != ""
        assert obs.source_url.startswith("https://")
        assert len(obs.body_sha256) == 64
        assert obs.observed_at.tzinfo is not None
        assert obs.facts.lifecycle.value in {"scheduled", "completed", "postponed", "cancelled"}
        assert obs.facts.booking_channel is not None and obs.facts.booking_channel.strip() != ""
        assert obs.facts.booking_url is not None and obs.facts.booking_url.startswith("https://")
        idem = build_idempotency_key(obs)
        assert 1 <= len(idem) <= 128

    assert seen_categories == {
        ActivityCategory.F1_EXHIBITION,
        ActivityCategory.DRIVER_APPEARANCE,
        ActivityCategory.TEAM_FAN_EVENT,
        ActivityCategory.SPONSOR_ACTIVATION,
        ActivityCategory.POPUP_STORE,
        ActivityCategory.THEMED_EXHIBITION_COLLAB,
    }


async def test_end_to_end_ingest_real_non_race_activities_into_postgres_and_ios_projection(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    tokens_map = await provision_non_race_sources(db_session, DEFAULT_REGISTRY_PATH)
    assert len(tokens_map) == 6

    # Confirm plaintext tokens are NEVER stored in PostgreSQL
    stored_sources = list((await db_session.execute(select(SourceModel))).scalars().all())
    assert len(stored_sources) == 11
    raw_token_values = set(tokens_map.values())
    for src in stored_sources:
        if src.token_sha256 is not None:
            assert len(src.token_sha256) == 64
            assert src.token_sha256 not in raw_token_values

    observations = load_and_verify_non_race_captures(DEFAULT_CAPTURES_PATH)
    first_receipts = await submit_observations_to_api(api_client, observations, tokens_map)
    assert len(first_receipts) == 8
    assert all(r.state == "applied" and r.event_id is not None for r in first_receipts)

    # 8 observations resolve to 7 canonical non-race events (Mercedes store + homepage merge!)
    distinct_event_ids = {r.event_id for r in first_receipts if r.event_id is not None}
    assert len(distinct_event_ids) == 7

    # Exact idempotent retry returns identical observation_ids & event_ids
    replay_receipts = await submit_observations_to_api(api_client, observations, tokens_map)
    assert [r.observation_id for r in replay_receipts] == [
        r.observation_id for r in first_receipts
    ]
    assert [r.event_id for r in replay_receipts] == [r.event_id for r in first_receipts]

    # Verify GET /v1/events returns all 7 canonical non-race events with all 9 WP-5 fields
    events_resp = await api_client.get("/v1/events", params={"limit": 50})
    assert events_resp.status_code == 200
    page = EventPageWire.model_validate(events_resp.json())
    assert len(page.items) == 7
    for ev in page.items:
        assert ev.title
        assert ev.activity_category is not ActivityCategory.RACE_WEEKEND
        assert ev.start_date is not None and ev.end_date is not None
        assert ev.location is not None
        assert ev.organizer is not None
        assert ev.last_verified_at is not None
        assert ev.booking_channel is not None and ev.booking_url is not None
        assert len(ev.sources) >= 1

    # Confirm cross-source corroboration on Mercedes 2026 Constructors' Championship Drop
    mercedes_events = [
        ev for ev in page.items if ev.activity_category is ActivityCategory.POPUP_STORE
    ]
    assert len(mercedes_events) == 1
    assert {s.source_id for s in mercedes_events[0].sources} == {
        "mercedes-official-store",
        "mercedes-team-events",
    }

    # Verify category filter query parameter works on real ingested activities
    for cat in (
        "f1_exhibition",
        "driver_appearance",
        "sponsor_activation",
        "popup_store",
        "themed_exhibition_collab",
        "team_fan_event",
    ):
        cat_resp = await api_client.get("/v1/events", params={"activity_category": cat})
        assert cat_resp.status_code == 200
        cat_page = EventPageWire.model_validate(cat_resp.json())
        assert len(cat_page.items) >= 1

    # Verify GET /v1/ios/drop-events projects all 7 real non-race activities for DropEvent.swift
    ios_resp = await api_client.get("/v1/ios/drop-events")
    assert ios_resp.status_code == 200
    ios_items = [IOSDropEventWire.model_validate(raw) for raw in ios_resp.json()]
    assert len(ios_items) == 7
    assert {item.team for item in ios_items} == {"mercedes", "ferrari", "mclaren", "redbull"}
    assert {item.category for item in ios_items} == {"popup", "merchDrop", "watchParty"}
    for item in ios_items:
        assert WHOLE_SECOND_UTC_RE.match(item.announcedAt)
        if item.bookingStartTime is not None:
            assert WHOLE_SECOND_UTC_RE.match(item.bookingStartTime)


async def test_negative_fetch_failures_and_cross_source_token_isolation_on_non_race_events(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    tokens_map = await provision_non_race_sources(db_session, DEFAULT_REGISTRY_PATH)
    observations = load_and_verify_non_race_captures(DEFAULT_CAPTURES_PATH)
    receipts = await submit_observations_to_api(api_client, observations, tokens_map)

    # Cross-source receipt read is strictly isolated (404)
    williams_token = tokens_map["williams-racing-fanzone"]
    mclaren_receipt = next(r for r in receipts if r.source_id == "mclaren-fan-events")
    cross_read = await api_client.get(
        f"/v1/observations/{mclaren_receipt.observation_id}",
        headers={"Authorization": f"Bearer {williams_token}"},
    )
    assert cross_read.status_code == 404

    # Recording real WP-5 HTTP 403 / 404 fetch failures NEVER cancels or mutates published events
    raw_bundle = json.loads(DEFAULT_CAPTURES_PATH.read_text(encoding="utf-8"))
    svc = PaddockService(db_session)
    for neg in raw_bundle["negative_observations"]:
        report = await svc.record_source_fetch_failure(
            source_id=str(neg["source_id"]),
            source_url=str(neg["source_url"]),
            signal_code=str(neg["signal_code"]),
            http_status=int(neg["http_status"]) if neg["http_status"] is not None else None,
            detail=str(neg["note"]),
        )
        assert report.events_mutated == 0
        assert report.revisions_created == 0

    # Also simulate a transient 5xx failure on silverstone-museum-events (3 published events)
    live_src_report = await svc.record_source_fetch_failure(
        source_id="silverstone-museum-events",
        source_url="https://www.silverstonemuseum.co.uk/whats-on/",
        signal_code="http_5xx",
        http_status=503,
        detail="Simulated transient CDN 503 after initial capture",
    )
    assert live_src_report.published_events_checked == 3
    assert live_src_report.events_mutated == 0
    assert live_src_report.revisions_created == 0

    after_resp = await api_client.get("/v1/events", params={"limit": 50})
    assert after_resp.status_code == 200
    after_page = EventPageWire.model_validate(after_resp.json())
    assert len(after_page.items) == 7
    assert all(ev.revision == 1 for ev in after_page.items)

