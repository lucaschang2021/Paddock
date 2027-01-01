"""Only synthetic facts, ASGI and the disposable PostgreSQL 16 fixture."""

import asyncio
import hashlib
import json
from typing import Any

import httpx
import pytest
import pytest_asyncio

from tests.conftest import SeedSourceFn

ANNOUNCEMENT = "https://organizer.invalid/news"
TICKET = "https://tickets.invalid/old"
CHANGES = "/v1/events/changes"


@pytest_asyncio.fixture
async def producer(api_client: httpx.AsyncClient, seed_source: SeedSourceFn) -> httpx.AsyncClient:
    _, token = await seed_source(source_id="organizer", allowed_hosts=["organizer.invalid"])
    api_client.headers["Authorization"] = "Bearer " + token
    return api_client


async def publish(
    client: httpx.AsyncClient, minute: int, key: str, **fields: Any
) -> dict[str, Any]:
    facts = dict(
        kind="popup",
        title="Test Exhibition",
        location="Test Hall",
        start_date="2099-05-01",
        time_zone="UTC",
        official_announcement_url=ANNOUNCEMENT,
    )
    facts.update(fields)
    response = await client.post(
        "/v1/observations",
        headers={"Idempotency-Key": key},
        json={
            "source_id": "organizer",
            "external_key": "test-hall-2099",
            "source_url": ANNOUNCEMENT,
            "observed_at": f"2024-01-01T00:{minute:02}:00Z",
            "body_sha256": hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest(),
            "facts": facts,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


async def current(client: httpx.AsyncClient) -> dict[str, Any]:
    (event,) = (await client.get("/v1/events")).json()["items"]
    assert (await client.get("/v1/events/" + event["id"])).json() == event
    return event


async def test_duplicates_shift_cancel_stale_and_correction(producer: httpx.AsyncClient) -> None:
    open_sale = dict(booking_status="open", booking_url=TICKET)
    a, b = await asyncio.gather(*(publish(producer, 1, "first", **open_sale) for _ in range(2)))
    assert a == b and a["state"] == "applied"
    seq = (await producer.get(CHANGES)).json()["head_seq"]
    duplicate = await publish(producer, 3, "new-delivery", **open_sale)
    assert duplicate["event_id"] == a["event_id"] and duplicate != a
    await publish(producer, 2, "late", booking_status="sold_out")
    assert (await current(producer))["revision"] == 1
    assert (await producer.get(CHANGES, params={"since_seq": seq})).json()["items"] == []

    shifted = dict(start_date="2099-06-01", booking_status="announced")
    await publish(producer, 4, "shift", **shifted)
    moved = await current(producer)
    assert moved["revision"] == 2 and moved["start_date"] == shifted["start_date"]
    assert moved["booking_status"] == "announced" and moved["booking_url"] is None
    await publish(producer, 5, "cancel", lifecycle="cancelled", booking_status="closed")
    stale = await publish(producer, 1, "replay-cache", **open_sale)
    assert stale["state"] == "needs_review"  # No automatic terminal reversal.
    event = await current(producer)
    assert (event["id"], event["revision"], event["lifecycle"]) == (a["event_id"], 3, "cancelled")
    assert event["booking_url"] is None
    batch = (await producer.get(CHANGES, params={"since_seq": seq})).json()
    assert [i["event"] for i in batch["items"]] == [event]
    assert batch["next_seq"] == batch["head_seq"] > seq
    await publish(producer, 6, "correction", lifecycle="cancelled", summary="Updated notice")
    latest = await current(producer)
    assert latest["revision"] == 4 and latest["id"] == a["event_id"]
    assert latest["lifecycle"] == "cancelled" and latest["booking_url"] is None
    assert len((await producer.get(f"/v1/events/{a['event_id']}/revisions")).json()["items"]) == 4


@pytest.mark.parametrize("status", ["unknown", "announced", "closed", "sold_out"])
async def test_no_entry_in_non_actionable_projection(
    producer: httpx.AsyncClient, status: str
) -> None:
    await publish(producer, 1, "first", booking_status=status, booking_url=TICKET)
    event = await current(producer)
    assert event["official_announcement_url"] == ANNOUNCEMENT
    assert event["booking_status"] == status and event["booking_url"] is None
    assert (await producer.get(CHANGES)).json()["items"][0]["event"] == event
    assert (await producer.get("/v1/ios/drop-events")).json()[0]["bookingChannel"] != TICKET


async def test_url_needs_fresh_evidence_and_notifications_never_route(
    producer: httpx.AsyncClient,
) -> None:
    await publish(producer, 1, "sale", booking_status="open", booking_url=TICKET)
    assert (await current(producer))["booking_url"] == TICKET
    await publish(producer, 2, "clear", booking_status="unknown", booking_url=None)
    cleared = await current(producer)
    assert cleared["booking_status"] == "unknown" and cleared["booking_url"] is None
    await publish(producer, 3, "missing", booking_status="reopened")
    assert (await current(producer))["booking_url"] is None
    await publish(producer, 4, "news", booking_status="open", booking_url=ANNOUNCEMENT)
    assert (await current(producer))["booking_url"] is None
    await publish(producer, 5, "new", booking_status="open", booking_url=TICKET + "/new")
    assert (await current(producer))["booking_url"] == TICKET + "/new"
    await publish(producer, 6, "stop", lifecycle="cancelled", booking_status="open")
    assert (await current(producer))["booking_url"] is None
    notices = (await producer.get("/v1/notifications")).json()["items"]
    assert all(n["payload"].get("booking_url") is None for n in notices)
    assert [n["revision"] for n in notices if n["notification_type"].startswith("booking_")] == [5]


async def test_future_cursor_requires_unconditional_index(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get(CHANGES, params={"since_seq": 99})
    assert response.status_code == 409
    assert response.json()["code"] == "invalid_change_cursor"
    assert (await api_client.get(CHANGES, params={"since_seq": 0})).json()["next_seq"] == 0


async def test_reverification_invalidates_delta_etag_without_duplicate(
    producer: httpx.AsyncClient,
) -> None:
    await publish(producer, 1, "first", booking_status="open", booking_url=TICKET)
    first = await producer.get(CHANGES)
    head = first.json()["head_seq"]
    await publish(producer, 2, "checked", booking_status="open", booking_url=TICKET)
    updated = await producer.get(CHANGES, headers={"If-None-Match": first.headers["etag"]})
    assert updated.status_code == 200
    assert updated.json()["head_seq"] == head
    event = updated.json()["items"][0]["event"]
    assert event == await current(producer)
    assert event["revision"] == 1 and event["last_verified_at"].startswith("2024-01-01T00:02:")
    cached = await producer.get(CHANGES, headers={"If-None-Match": updated.headers["etag"]})
    assert cached.status_code == 304


@pytest.mark.parametrize(
    "url",
    [
        ANNOUNCEMENT + "#tickets",
        "https://ORGANIZER.invalid:443/news#tickets",
        "https://localhost/private",
        "https://127.0.0.1/entry",
        "https://m.xiaohongshu.com/post",
        "https://tickets.invalid:8090/sale",
    ],
)
async def test_discovery_or_local_url_not_a_ticket(producer: httpx.AsyncClient, url: str) -> None:
    await publish(producer, 1, "unsafe", booking_status="open", booking_url=url)
    assert (await current(producer))["booking_url"] is None
    await publish(producer, 2, "repeated", booking_status="open", booking_url=url)
    assert (await current(producer))["revision"] == 1
