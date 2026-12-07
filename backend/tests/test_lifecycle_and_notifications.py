"""WP-5 Real PostgreSQL 16 tests for lifecycle/booking separation & incremental notification API."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from httpx import AsyncClient

from paddock_service.schemas import (
    EventChangesFeedWire,
    EventPageWire,
    IOSDropEventWire,
    NotificationFeedWire,
)
from tests.conftest import SeedSourceFn


@pytest.mark.asyncio
async def test_all_eight_notification_types_and_lifecycle_booking_separation(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Exercise all 8 NotificationTypes and verify lifecycle != booking_status."""
    _, token = await seed_source(
        source_id="f1-arcade-us",
        publisher="F1 Arcade US",
        tier=5,
        allowed_hosts=["f1arcade.com"],
    )

    def _obs(
        *,
        ext_key: str,
        observed_at: str,
        title: str,
        lifecycle: str = "scheduled",
        booking_status: str = "unknown",
        start_date: str = "2026-11-21",
        end_date: str = "2026-11-21",
        booking_url: str | None = "https://f1arcade.com/us/las-vegas-watch-party",
    ) -> dict[str, Any]:
        raw = f"{ext_key}:{observed_at}:{lifecycle}:{booking_status}:{start_date}"
        return {
            "source_id": "f1-arcade-us",
            "external_key": ext_key,
            "source_url": "https://f1arcade.com/us/events",
            "observed_at": observed_at,
            "body_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "facts": {
                "kind": "watch_party",
                "activity_category": "f1_arcade_event",
                "lifecycle": lifecycle,
                "booking_status": booking_status,
                "title": title,
                "organizer": "F1 Arcade",
                "team": None,
                "region": "Las Vegas, US",
                "venue": "The Forum Shops, Caesars Palace",
                "start_date": start_date,
                "end_date": end_date,
                "time_zone": "America/Los_Angeles",
                "booking_url": booking_url,
            },
        }

    # 1. event_created
    r1 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-1"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-01T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            booking_status="announced",
        ),
    )
    assert r1.status_code == 202
    ev1 = r1.json()["event_id"]

    # 2. booking_opened (lifecycle remains scheduled!)
    r2 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-2"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-02T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            booking_status="open",
        ),
    )
    assert r2.status_code == 202

    # 3. booking_sold_out (lifecycle STILL scheduled!)
    r3 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-3"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-03T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            booking_status="sold_out",
        ),
    )
    assert r3.status_code == 202
    ev1_detail = (await api_client.get(f"/v1/events/{ev1}")).json()
    assert ev1_detail["lifecycle"] == "scheduled"
    assert ev1_detail["booking_status"] == "sold_out"
    assert ev1_detail["revision"] == 3

    # 4. booking_reopened
    r4 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-4"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-04T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            booking_status="reopened",
        ),
    )
    assert r4.status_code == 202

    # 5. schedule_revised (date moved)
    r5 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-5"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-05T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            booking_status="reopened",
            start_date="2026-11-22",
            end_date="2026-11-22",
        ),
    )
    assert r5.status_code == 202

    # 6. event_postponed
    r6 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-6"},
        json=_obs(
            ext_key="vegas-gp-party",
            observed_at="2026-11-06T10:00:00Z",
            title="F1 Arcade Las Vegas GP Watch Party",
            lifecycle="postponed",
            booking_status="reopened",
            start_date="2026-11-22",
            end_date="2026-11-22",
        ),
    )
    assert r6.status_code == 202

    # 7. event_cancelled (on second event)
    r7_create = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-7a"},
        json=_obs(
            ext_key="boston-watch-party",
            observed_at="2026-11-01T12:00:00Z",
            title="F1 Arcade Boston Fan Session",
            start_date="2026-11-14",
            end_date="2026-11-14",
        ),
    )
    ev2 = r7_create.json()["event_id"]
    r7_cancel = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-7b"},
        json=_obs(
            ext_key="boston-watch-party",
            observed_at="2026-11-02T12:00:00Z",
            title="F1 Arcade Boston Fan Session",
            lifecycle="cancelled",
            start_date="2026-11-14",
            end_date="2026-11-14",
        ),
    )
    assert r7_cancel.status_code == 202

    # 8. event_completed (on third event)
    await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-8a"},
        json=_obs(
            ext_key="dc-watch-party",
            observed_at="2026-11-01T14:00:00Z",
            title="F1 Arcade Washington DC Kickoff",
            start_date="2026-11-07",
            end_date="2026-11-07",
        ),
    )
    await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "n-8b"},
        json=_obs(
            ext_key="dc-watch-party",
            observed_at="2026-11-08T02:00:00Z",
            title="F1 Arcade Washington DC Kickoff",
            lifecycle="completed",
            start_date="2026-11-07",
            end_date="2026-11-07",
        ),
    )

    # Verify all 8 notification types emitted monotonically
    feed_resp = await api_client.get("/v1/notifications", params={"since_seq": 0, "limit": 50})
    assert feed_resp.status_code == 200
    etag = feed_resp.headers["ETag"]
    feed = NotificationFeedWire.model_validate(feed_resp.json())
    emitted_types = {item.notification_type.value for item in feed.items}
    assert emitted_types == {
        "event_created",
        "schedule_revised",
        "booking_opened",
        "booking_sold_out",
        "booking_reopened",
        "event_postponed",
        "event_cancelled",
        "event_completed",
    }

    # Conditional GET 304 on /v1/notifications
    cached = await api_client.get(
        "/v1/notifications",
        params={"since_seq": 0, "limit": 50},
        headers={"If-None-Match": etag},
    )
    assert cached.status_code == 304

    # Filter by types and event_id
    booking_only = await api_client.get(
        "/v1/notifications",
        params={"types": "booking_opened,booking_reopened", "event_id": ev1},
    )
    assert booking_only.status_code == 200
    booking_feed = NotificationFeedWire.model_validate(booking_only.json())
    assert [i.notification_type.value for i in booking_feed.items] == [
        "booking_opened",
        "booking_reopened",
    ]
    assert all(i.event_id == ev1 or str(i.event_id) == ev1 for i in booking_feed.items)

    # Incremental pagination using next_seq
    tail_resp = await api_client.get("/v1/notifications", params={"since_seq": feed.next_seq})
    assert tail_resp.status_code == 200
    tail = NotificationFeedWire.model_validate(tail_resp.json())
    assert tail.items == []
    assert tail.next_seq == feed.next_seq
    assert ev2 != ev1


@pytest.mark.asyncio
async def test_incremental_events_changes_cursor_and_etag(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify GET /v1/events/changes monotonic cursor pagination, ETag/304, and delta sync."""
    _, token = await seed_source(
        source_id="heineken-f1",
        publisher="Heineken Global",
        tier=5,
        allowed_hosts=["www.heineken.com"],
    )

    for idx in range(3):
        resp = await api_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"h-{idx}"},
            json={
                "source_id": "heineken-f1",
                "external_key": f"heineken-fan-zone-{idx}",
                "source_url": f"https://www.heineken.com/f1/event-{idx}",
                "observed_at": f"2026-11-0{idx + 1}T10:00:00Z",
                "body_sha256": f"{idx}" * 64,
                "facts": {
                    "kind": "popup",
                    "activity_category": "sponsor_activation",
                    "title": f"Heineken 0.0 Paddock Club Activation #{idx}",
                    "organizer": "Heineken",
                    "region": ["London, UK", "Madrid, ES", "Singapore, SG"][idx],
                    "start_date": f"2026-11-1{idx}",
                    "end_date": f"2026-11-1{idx}",
                },
            },
        )
        assert resp.status_code == 202

    p1_resp = await api_client.get("/v1/events/changes", params={"since_seq": 0, "limit": 2})
    assert p1_resp.status_code == 200
    etag1 = p1_resp.headers["ETag"]
    p1 = EventChangesFeedWire.model_validate(p1_resp.json())
    assert len(p1.items) == 2
    assert p1.has_more is True

    # 304 Not Modified on /v1/events/changes
    assert (
        await api_client.get(
            "/v1/events/changes",
            params={"since_seq": 0, "limit": 2},
            headers={"If-None-Match": etag1},
        )
    ).status_code == 304

    p2_resp = await api_client.get(
        "/v1/events/changes", params={"since_seq": p1.next_seq, "limit": 2}
    )
    assert p2_resp.status_code == 200
    p2 = EventChangesFeedWire.model_validate(p2_resp.json())
    assert len(p2.items) == 1
    assert p2.has_more is False

    # No further changes
    p3_resp = await api_client.get(
        "/v1/events/changes", params={"since_seq": p2.next_seq, "limit": 10}
    )
    assert p3_resp.status_code == 200
    p3 = EventChangesFeedWire.model_validate(p3_resp.json())
    assert p3.items == []
    assert p3.next_seq == p2.next_seq


@pytest.mark.asyncio
async def test_unknown_team_independent_organizer_and_extended_fields(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify unknown teams (`team: null`), drivers, region/venue, and conflict_evidence."""
    _, token = await seed_source(
        source_id="tag-heuer-events",
        publisher="TAG Heuer",
        tier=5,
        allowed_hosts=["www.tagheuer.com"],
    )

    evidence_sha = hashlib.sha256(b"poster-vs-caption-date").hexdigest()
    resp = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "tag-1"},
        json={
            "source_id": "tag-heuer-events",
            "external_key": "tag-heuer-monaco-showcase-2026",
            "source_url": "https://www.tagheuer.com/en/f1-monaco-popup",
            "observed_at": "2026-11-10T09:00:00Z",
            "body_sha256": "d" * 64,
            "facts": {
                "kind": "popup",
                "activity_category": "sponsor_activation",
                "lifecycle": "scheduled",
                "booking_status": "open",
                "title": "TAG Heuer Monaco Pit-Lane Heritage Pop-Up",
                "organizer": "TAG Heuer",
                "team": None,
                "region": "Monte Carlo, Monaco",
                "venue": "Port Hercule Terrace",
                "start_date": "2026-06-05",
                "end_date": "2026-06-07",
                "time_zone": "Europe/Monaco",
                "drivers": ["Max Verstappen", "Liam Lawson", "Max Verstappen"],
                "official_announcement_url": "https://www.tagheuer.com/en/news/monaco-2026",
                "booking_url": "https://www.tagheuer.com/en/f1-monaco-popup#rsvp",
                "conflict_evidence": [
                    {
                        "source_id": "tag-heuer-events",
                        "field": "start_date",
                        "value": "2026-06-04",
                        "source_url": "https://www.tagheuer.com/en/poster.jpg",
                        "observed_at": "2026-11-10T08:55:00Z",
                        "evidence_sha256": evidence_sha,
                    }
                ],
            },
        },
    )
    assert resp.status_code == 202
    event_id = resp.json()["event_id"]

    # /v1/events preserves team=None, auto-composed location, drivers, and conflict_evidence
    ev_page = EventPageWire.model_validate((await api_client.get("/v1/events")).json())
    assert len(ev_page.items) == 1
    ev = ev_page.items[0]
    assert str(ev.id) == event_id
    assert ev.team is None
    assert ev.organizer == "TAG Heuer"
    assert ev.location == "Port Hercule Terrace, Monte Carlo, Monaco"
    assert ev.region == "Monte Carlo, Monaco"
    assert ev.venue == "Port Hercule Terrace"
    assert ev.booking_status.value == "open"
    assert ev.drivers == ["Max Verstappen", "Liam Lawson"]
    assert ev.official_announcement_url == "https://www.tagheuer.com/en/news/monaco-2026"
    assert len(ev.conflict_evidence) == 1
    assert ev.conflict_evidence[0].evidence_sha256 == evidence_sha

    # /v1/events/changes & /v1/notifications preserve team=None
    changes = EventChangesFeedWire.model_validate(
        (await api_client.get("/v1/events/changes")).json()
    )
    assert changes.items[0].event.team is None

    notifs = NotificationFeedWire.model_validate(
        (await api_client.get("/v1/notifications")).json()
    )
    assert notifs.items[0].payload["team"] is None

    # /v1/ios/drop-events default mode remains Sprint 002 safe; preserve_null_team=true emits null
    ios_default = [
        IOSDropEventWire.model_validate(i)
        for i in (await api_client.get("/v1/ios/drop-events")).json()
    ]
    assert ios_default[0].team is not None

    ios_v12 = [
        IOSDropEventWire.model_validate(i)
        for i in (
            await api_client.get("/v1/ios/drop-events", params={"preserve_null_team": True})
        ).json()
    ]
    assert ios_v12[0].team is None
    assert "TAG Heuer" in ios_v12[0].summary
