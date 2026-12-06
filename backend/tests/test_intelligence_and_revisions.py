"""WP-4 4-stage entity resolution, cross-platform merge, distinct cities, and lifecycle tests."""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient

from paddock_service.db import DatabaseManager
from paddock_service.service import PaddockService
from tests.conftest import SeedSourceFn


@pytest.mark.asyncio
async def test_stage1_unchanged_updates_last_verified_and_changed_creates_revision(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Stage 1: unchanged facts update last_verified_at without bumping revision."""
    _, token = await seed_source(
        source_id="ferrari-museums",
        publisher="Scuderia Ferrari Museums",
        tier=4,
        allowed_hosts=["www.ferrari.com"],
    )

    obs_v1: dict[str, Any] = {
        "source_id": "ferrari-museums",
        "external_key": "ferrari-2026-maranello-champions-exhibit",
        "source_url": "https://www.ferrari.com/en-EN/museums/ferrari-maranello",
        "observed_at": "2026-12-01T06:00:00Z",
        "body_sha256": "1" * 64,
        "facts": {
            "kind": "other",
            "activity_category": "themed_exhibition_collab",
            "lifecycle": "scheduled",
            "title": "Museo Ferrari Maranello — Champions Showcase",
            "organizer": "Ferrari Museums",
            "team": "ferrari",
            "location": "Via Alfredo Dino Ferrari 43, Maranello, Italy",
            "edition": "MARANELLO",
            "start_date": "2026-05-01",
            "end_date": "2026-10-31",
            "time_zone": "Europe/Rome",
        },
    }
    r1 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "ferrari-obs-1"},
        json=obs_v1,
    )
    assert r1.status_code == 202
    event_id = r1.json()["event_id"]

    # Second crawl 3 hours later with identical facts -> revision stays 1, last_verified_at updates
    obs_reverify = {
        **obs_v1,
        "observed_at": "2026-12-01T09:30:00Z",
        "body_sha256": "2" * 64,
    }
    r2 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "ferrari-obs-2"},
        json=obs_reverify,
    )
    assert r2.status_code == 202
    assert r2.json()["event_id"] == event_id

    ev_after_reverify = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert ev_after_reverify["revision"] == 1
    assert ev_after_reverify["last_verified_at"] == "2026-12-01T09:30:00Z"

    # Third crawl extends end_date & adds booking_url -> revision bumps to 2 and preserves history!
    obs_updated = {
        **obs_v1,
        "observed_at": "2026-12-01T12:00:00Z",
        "body_sha256": "3" * 64,
        "facts": {
            **obs_v1["facts"],
            "end_date": "2026-11-30",
            "booking_url": "https://www.ferrari.com/en-EN/museums/tickets",
        },
    }
    r3 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "ferrari-obs-3"},
        json=obs_updated,
    )
    assert r3.status_code == 202

    ev_v2 = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert ev_v2["revision"] == 2
    assert ev_v2["end_date"] == "2026-11-30"
    assert ev_v2["booking_url"] == "https://www.ferrari.com/en-EN/museums/tickets"

    revs = (await api_client.get(f"/v1/events/{event_id}/revisions")).json()
    assert revs["current_revision"] == 2
    assert [item["revision"] for item in revs["items"]] == [1, 2]
    assert revs["items"][0]["end_date"] == "2026-10-31"
    assert revs["items"][1]["end_date"] == "2026-11-30"


@pytest.mark.asyncio
async def test_stage2_cross_platform_merge_and_authority_arbitration(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Stage 2: cross-platform merge links alias, arbitrates by tier, and queues conflicts."""
    _, token_team = await seed_source(
        source_id="mclaren-racing",
        publisher="McLaren Formula 1 Team",
        tier=4,  # Rank 1 authority for team_fan_event / popup!
        allowed_hosts=["www.mclaren.com"],
    )
    _, token_venue = await seed_source(
        source_id="trafalgar-venue-listings",
        publisher="London Events Guide",
        tier=5,  # Lower rank than Constructor Team for popup / team_fan_event
        allowed_hosts=["events.london.example"],
    )

    # Venue posts early listing first (missing official summary, shorter title)
    venue_obs: dict[str, Any] = {
        "source_id": "trafalgar-venue-listings",
        "external_key": "london-mclaren-live-2026",
        "source_url": "https://events.london.example/mclaren-live-2026",
        "observed_at": "2026-12-01T07:00:00Z",
        "body_sha256": "a" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "team_fan_event",
            "title": "McLaren Fan Zone Trafalgar",
            "organizer": "Trafalgar Square Events",
            "team": "mclaren",
            "location": "Trafalgar Square, London",
            "edition": "LONDON",
            "start_date": "2026-07-01",
            "end_date": "2026-07-03",
            "pricing": {
                "amount_min": 0.0,
                "amount_max": 0.0,
                "currency": "GBP",
                "display_label": "Free Entry",
            },
        },
    }
    rv = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_venue}", "Idempotency-Key": "v-1"},
        json=venue_obs,
    )
    assert rv.status_code == 202
    canonical_event_id = rv.json()["event_id"]

    # Official McLaren Team (Tier 4 = higher authority for team_fan_event) posts official details
    team_obs = {
        "source_id": "mclaren-racing",
        "external_key": "mclaren-live-london-2026",
        "source_url": "https://www.mclaren.com/racing/events/london-live-2026",
        "observed_at": "2026-12-01T08:00:00Z",
        "body_sha256": "b" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "team_fan_event",
            "title": "McLaren Racing Live: London",
            "organizer": "McLaren Formula 1 Team",
            "team": "mclaren",
            "location": "Trafalgar Square, London, UK",
            "edition": "LONDON",
            "start_date": "2026-07-01",
            "end_date": "2026-07-03",
            "booking_url": "https://www.mclaren.com/racing/events/london-live-2026",
            "summary": "Official McLaren showcar, pit stop challenge, and driver stage in London.",
        },
    }
    rt = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_team}", "Idempotency-Key": "t-1"},
        json=team_obs,
    )
    assert rt.status_code == 202
    assert rt.json()["state"] == "applied"
    assert rt.json()["event_id"] == canonical_event_id

    merged_ev = (await api_client.get(f"/v1/events/{canonical_event_id}")).json()
    assert merged_ev["revision"] == 2
    assert merged_ev["title"] == "McLaren Racing Live: London"
    assert merged_ev["organizer"] == "McLaren Formula 1 Team"
    # Pricing enriched from venue source while title/organizer/booking won by McLaren Team!
    assert merged_ev["pricing"]["display_label"] == "Free Entry"
    assert {s["source_id"] for s in merged_ev["sources"]} == {
        "mclaren-racing",
        "trafalgar-venue-listings",
    }

    # Lower-tier venue now attempts to contradict McLaren's confirmed schedule -> needs_review!
    contradicting_venue_obs = {
        **venue_obs,
        "observed_at": "2026-12-01T09:00:00Z",
        "body_sha256": "c" * 64,
        "facts": {
            **venue_obs["facts"],
            "lifecycle": "cancelled",
        },
    }
    rc = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_venue}", "Idempotency-Key": "v-2"},
        json=contradicting_venue_obs,
    )
    assert rc.status_code == 202
    assert rc.json()["state"] == "needs_review"
    assert rc.json()["event_id"] is None
    assert rc.json()["review_task_id"] is not None


@pytest.mark.asyncio
async def test_stage3_distinct_locations_never_merge(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Stage 3: F1 Exhibition London vs Madrid & F1 Arcade London vs Birmingham stay distinct."""
    _, token_arcade = await seed_source(
        source_id="f1-arcade-uk",
        publisher="F1 Arcade",
        tier=5,
        allowed_hosts=["f1arcade.com"],
    )
    _, token_ex = await seed_source(
        source_id="f1-exhibition-official",
        publisher="Formula 1 Exhibition",
        tier=2,
        allowed_hosts=["f1exhibition.com"],
    )

    # F1 Arcade London vs Birmingham on the exact same Abu Dhabi GP Sunday!
    r_lon = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_arcade}", "Idempotency-Key": "arc-lon"},
        json={
            "source_id": "f1-arcade-uk",
            "external_key": "f1-arcade-2026-london-abu-dhabi-watch-party",
            "source_url": "https://f1arcade.com/uk/events/london-watch-party",
            "observed_at": "2026-12-01T08:00:00Z",
            "body_sha256": "4" * 64,
            "facts": {
                "kind": "watch_party",
                "activity_category": "f1_arcade_event",
                "title": "Abu Dhabi GP Watch Party — London",
                "organizer": "F1 Arcade",
                "location": "1 New Change, St Paul's, London",
                "start_date": "2026-12-06",
                "end_date": "2026-12-06",
            },
        },
    )
    r_bhx = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_arcade}", "Idempotency-Key": "arc-bhx"},
        json={
            "source_id": "f1-arcade-uk",
            "external_key": "f1-arcade-2026-birmingham-abu-dhabi-watch-party",
            "source_url": "https://f1arcade.com/uk/events/birmingham-watch-party",
            "observed_at": "2026-12-01T08:01:00Z",
            "body_sha256": "5" * 64,
            "facts": {
                "kind": "watch_party",
                "activity_category": "f1_arcade_event",
                "title": "Abu Dhabi GP Watch Party — Birmingham",
                "organizer": "F1 Arcade",
                "location": "2 Chamberlain Square, Birmingham",
                "start_date": "2026-12-06",
                "end_date": "2026-12-06",
            },
        },
    )
    assert r_lon.json()["event_id"] != r_bhx.json()["event_id"]

    # F1 Exhibition London vs Madrid
    r_ex_lon = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_ex}", "Idempotency-Key": "ex-lon"},
        json={
            "source_id": "f1-exhibition-official",
            "external_key": "f1-exhibition-london",
            "source_url": "https://f1exhibition.com/london/",
            "observed_at": "2026-12-01T08:05:00Z",
            "body_sha256": "6" * 64,
            "facts": {
                "kind": "other",
                "activity_category": "f1_exhibition",
                "title": "Formula 1 Exhibition London",
                "location": "ExCeL London, London",
                "edition": "LONDON",
                "start_date": "2026-08-23",
                "end_date": "2026-12-31",
            },
        },
    )
    r_ex_mad = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_ex}", "Idempotency-Key": "ex-mad"},
        json={
            "source_id": "f1-exhibition-official",
            "external_key": "f1-exhibition-madrid",
            "source_url": "https://f1exhibition.com/madrid/",
            "observed_at": "2026-12-01T08:06:00Z",
            "body_sha256": "7" * 64,
            "facts": {
                "kind": "other",
                "activity_category": "f1_exhibition",
                "title": "Formula 1 Exhibition Madrid",
                "location": "IFEMA Madrid, Madrid",
                "edition": "MADRID",
                "start_date": "2026-08-23",
                "end_date": "2026-12-31",
            },
        },
    )
    assert r_ex_lon.json()["event_id"] != r_ex_mad.json()["event_id"]


@pytest.mark.asyncio
async def test_stage4_lifecycle_transitions_and_fetch_failure_isolation(
    api_client: AsyncClient,
    db_manager: DatabaseManager,
    seed_source: SeedSourceFn,
) -> None:
    """Stage 4: lifecycle transitions, terminal guard, and fetch error non-cancellation."""
    _, token = await seed_source(
        source_id="williams-fan-zone",
        publisher="Williams Racing",
        tier=4,
        allowed_hosts=["www.williamsf1.com"],
    )

    base_obs: dict[str, Any] = {
        "source_id": "williams-fan-zone",
        "external_key": "williams-2026-silverstone-driver-qa",
        "source_url": "https://www.williamsf1.com/posts/silverstone-fan-zone",
        "observed_at": "2026-12-01T06:00:00Z",
        "body_sha256": "8" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "driver_appearance",
            "lifecycle": "scheduled",
            "title": "Alex Albon Fan Zone Q&A",
            "organizer": "Williams Racing",
            "team": "williams",
            "location": "Piccadilly, London",
            "start_date": "2026-07-02",
            "end_date": "2026-07-02",
            "starts_at": "2026-07-02T17:00:00+01:00",
            "ends_at": "2026-07-02T19:00:00+01:00",
            "booking_at": "2026-06-25T10:00:00+01:00",
            "time_zone": "Europe/London",
        },
    }
    r1 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "wil-1"},
        json=base_obs,
    )
    event_id = r1.json()["event_id"]

    # Record upstream HTTP 404 / 503 / robots_disallowed failures -> MUST NOT cancel or alter event!
    for code, status_num in (("http_404", 404), ("http_5xx", 503), ("robots_disallowed", None)):
        async with db_manager.session_factory() as session:
            svc = PaddockService(session)
            report = await svc.record_source_fetch_failure(
                source_id="williams-fan-zone",
                signal_code=code,
                source_url="https://www.williamsf1.com/posts/silverstone-fan-zone",
                http_status=status_num,
                detail="Simulated transient upstream failure",
            )
            assert report.published_events_checked == 1
            assert report.events_mutated == 0
            assert report.revisions_created == 0

    after_failures = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert after_failures["revision"] == 1
    assert after_failures["lifecycle"] == "scheduled"

    # Explicit postponement without new dates -> lifecycle=postponed & clears stale starts_at
    postponed_obs = {
        **base_obs,
        "observed_at": "2026-12-01T08:00:00Z",
        "body_sha256": "9" * 64,
        "facts": {
            **base_obs["facts"],
            "lifecycle": "postponed",
        },
    }
    r2 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "wil-2"},
        json=postponed_obs,
    )
    assert r2.status_code == 202
    ev_postponed = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert ev_postponed["revision"] == 2
    assert ev_postponed["lifecycle"] == "postponed"
    assert ev_postponed["starts_at"] is None

    # Explicit publisher cancellation -> lifecycle=cancelled (revision 3)
    cancelled_obs = {
        **base_obs,
        "observed_at": "2026-12-01T10:00:00Z",
        "body_sha256": "0" * 64,
        "facts": {
            **base_obs["facts"],
            "lifecycle": "cancelled",
        },
    }
    r3 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "wil-3"},
        json=cancelled_obs,
    )
    assert r3.status_code == 202
    ev_cancelled = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert ev_cancelled["revision"] == 3
    assert ev_cancelled["lifecycle"] == "cancelled"

    # Automated reversal from terminal `cancelled` -> `scheduled` MUST block to needs_review!
    revive_obs = {
        **base_obs,
        "observed_at": "2026-12-01T11:00:00Z",
        "body_sha256": "e" * 64,
    }
    r4 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "wil-4"},
        json=revive_obs,
    )
    assert r4.status_code == 202
    assert r4.json()["state"] == "needs_review"
    assert r4.json()["event_id"] is None
    still_cancelled = (await api_client.get(f"/v1/events/{event_id}")).json()
    assert still_cancelled["revision"] == 3
    assert still_cancelled["lifecycle"] == "cancelled"
