"""Review, retry and revocation boundaries for an organizer page (no external traffic)."""

import hashlib
import json
import secrets
import uuid
from collections.abc import AsyncIterator
from datetime import datetime

import httpx
import pytest
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from paddock_service.schemas import BookingStatus
from scripts import muse_relay as relay
from scripts.muse_intake import Approval, PublicFacts, admit
from scripts.review_muse import issue
from tests.conftest import SeedSourceFn
from tests.relay_support import seal
from tests.test_intelligence_relay import decision, fixture
from tests.test_muse_booking_replay import silverstone


def test_fresh_delivery_id_preserves_the_same_approved_request() -> None:
    data = dict(
        title="Test Fan Show",
        city="Shanghai",
        country="China",
        venue="Venue A",
        timezone="Asia/Shanghai",
        first_day="2026-12-01",
        last_day="2026-12-15",
        announcement="https://example.org/notice",
        booking_status="unknown",
        booking_url=None,
        observed_at="2026-12-12T12:00:00Z",
    )
    key = secrets.token_bytes(32)
    deliveries = []
    for _ in range(2):
        blob = json.dumps(dict(data, delivery_id=str(uuid.uuid4()))).encode()
        approval = Approval(
            event_id="evt-shanghai-01",
            event_type="pop-up",
            account="example",
            organizer="Example",
            lifecycle="scheduled",
            sha256=hashlib.sha256(blob).hexdigest(),
            facts=PublicFacts.model_validate(data),
        )
        deliveries.append(admit(blob, approval, key))
        with pytest.raises(ValueError, match="receipt digest"):
            admit(blob + b" ", approval, key)
        with pytest.raises(ValueError, match="unreviewed"):
            admit(
                blob,
                approval.model_copy(
                    update={"facts": approval.facts.model_copy(update={"city": "Other"})}
                ),
                key,
            )
    assert deliveries[0] == deliveries[1]


def test_official_source_must_match_the_approval() -> None:
    raw = seal(dict(fixture(), source_platform="official", post_url="https://example.org/other"))
    with pytest.raises(ValueError, match="organizer page"):
        issue(raw, decision(raw), secrets.token_bytes(32))


@pytest.fixture
async def reviewed_feed(
    db_manager: DatabaseManager, seed_source: SeedSourceFn
) -> AsyncIterator[tuple[httpx.AsyncClient, str, bytes]]:
    key = secrets.token_hex(32)
    _, token = await seed_source(
        source_id=relay.OFFICIAL,
        tier=2,
        allowed_hosts=["example.org", "kimifromhere.com", "www.silverstone.co.uk"],
        raw_token=secrets.token_hex(24),
    )
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(key),
    )
    app = create_app(settings=settings, db_manager=db_manager)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client, token, key.encode()


async def post(client: httpx.AsyncClient, token: str, ticket: relay.Json) -> relay.Json:
    response = await client.post(
        "/v1/observations",
        json=ticket["body"],
        headers={
            "Authorization": "Bearer " + token,
            "Idempotency-Key": "muse-v2-" + relay.digest(ticket["body"]),
            "X-Paddock-Review": ticket["proof"],
        },
    )
    assert response.status_code == 202
    return dict(response.json())


async def test_booking_removed_and_stays_removed_after_replay(
    reviewed_feed: tuple[httpx.AsyncClient, str, bytes],
) -> None:
    client, token, key = reviewed_feed
    raw = seal(
        dict(
            fixture(),
            source_platform="official",
            post_url="https://example.org/public-notice",
            booking_url="https://tickets.example.org/entry",
        )
    )
    opened = decision(raw)
    opened.verified_booking_url = raw["booking_url"]
    opened.availability = BookingStatus.OPEN
    first = issue(raw, opened, key)
    cancelled = seal(
        dict(
            raw,
            last_checked_at="2026-12-10T10:30:00Z",
            event_status="cancelled",
            booking_status="closed",
            booking_url=None,
        )
    )
    closed = decision(cancelled)
    closed.booking_status = "closed"
    last = issue(cancelled, closed, key)

    forged = dict(first["body"], facts=dict(first["body"]["facts"], booking_url=None))
    assert (await post(client, token, dict(first, body=forged)))["state"] == "needs_review"
    assert not (await client.get("/v1/events")).json()["items"]
    initial = await post(client, token, first)
    assert initial["state"] == "applied"
    (event,) = (await client.get("/v1/events")).json()["items"]
    assert event["booking_url"] == raw["booking_url"]
    assert (await post(client, token, last))["event_id"] == initial["event_id"]
    assert await post(client, token, first) == initial
    (event,) = (await client.get("/v1/events")).json()["items"]
    assert event["revision"] == 2 and event["lifecycle"] == "cancelled"
    assert event["booking_status"] == "closed" and event["booking_url"] is None


async def test_two_venues_one_announcement_independent_booking(
    reviewed_feed: tuple[httpx.AsyncClient, str, bytes],
) -> None:
    """Local reconstruction of the 2026-12-13 public schedule. No remote delivery."""
    client, token, key = reviewed_feed
    announcement = "https://kimifromhere.com/"
    imola = dict(
        title="Kimi Antonelli – From Here",
        city="Imola",
        country="Italy",
        venue="Autodromo Enzo e Dino Ferrari",
        timezone="Europe/Rome",
        first_day="2026-12-19",
        last_day="2026-12-19",
        start_datetime="2026-12-19T08:00:00+01:00",
        end_datetime="2026-12-19T16:30:00+01:00",
        announcement=announcement,
        booking_status="open",
        booking_url=announcement,
        observed_at="2026-12-13T15:05:00Z",
    )
    serravalle = dict(
        imola,
        city="Serravalle",
        country="San Marino",
        venue="Multieventi Sport Domus",
        last_day="2026-12-20",
        start_datetime="2026-12-19T17:00:00+01:00",
        end_datetime="2026-12-20T00:00:00+01:00",
        booking_status="sold_out",
        booking_url=None,
    )

    def ticket(row: relay.Json) -> relay.Json:
        blob = json.dumps(dict(row, delivery_id=str(uuid.uuid4()))).encode()
        approval = Approval(
            event_id="evt-fromhere-" + row["city"].lower(),
            event_type="fan event",
            account="kimifromhere",
            organizer="From Here",
            lifecycle="scheduled",
            sha256=hashlib.sha256(blob).hexdigest(),
            facts=PublicFacts.model_validate(row),
        )
        return admit(blob, approval, key)[1]

    with pytest.raises(ValueError, match="outside reviewed venue dates"):
        ticket(dict(serravalle, last_day="2026-12-19"))
    for row in (imola, serravalle, imola):
        assert (await post(client, token, ticket(row)))["state"] == "applied"
    items = (await client.get("/v1/events")).json()["items"]
    assert len(items) == 2 and len({item["id"] for item in items}) == 2
    for row in (imola, serravalle):
        item = next(it for it in items if it["venue"] == row["venue"])
        assert item["revision"] == 1
        for field in ("booking_status", "booking_url"):
            assert item[field] == row[field]
        for stored, reviewed in (("starts_at", "start_datetime"), ("ends_at", "end_datetime")):
            expected = row[reviewed]
            assert isinstance(expected, str)
            assert datetime.fromisoformat(item[stored]) == datetime.fromisoformat(expected)


async def test_silverstone_popup_is_not_a_ticket_to_the_main_museum(
    reviewed_feed: tuple[httpx.AsyncClient, str, bytes],
) -> None:
    """Independently sourced public facts in a local replay, with no external sender."""
    client, token, key = reviewed_feed
    _, ticket = silverstone(key)
    announcement = ticket["body"]["source_url"]
    note = "12 月 25 日闭馆。快闪展未确认有独立预约入口。"
    assert (await post(client, token, ticket))["state"] == "applied"
    (item,) = (await client.get("/v1/events")).json()["items"]
    assert (item["kind"], item["activity_category"]) == ("popup", "f1_exhibition")
    assert item["booking_channel"] == note and item["official_announcement_url"] == announcement
    assert item["booking_url"] is None and item["booking_status"] == "unknown"
    assert item["start_date"] == "2026-12-11" and item["end_date"] == "2026-12-31"
    assert item["starts_at"] is None and item["ends_at"] is None
