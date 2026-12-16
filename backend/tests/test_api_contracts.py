"""WP-2 OpenAPI 3.1 v1.1-rc1 contract, filters, ETag/304, and iOS DropEvent.swift tests."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from httpx import AsyncClient

from paddock_service import API_VERSION
from tests.conftest import SeedSourceFn

ISO8601_WHOLE_SECOND_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _sample_exhibition_payload(
    *,
    external_key: str = "f1-exhibition-2026-london",
    title: str = "Formula 1 Exhibition London",
    category: str = "f1_exhibition",
    kind: str = "other",
    organizer: str = "Formula 1 Exhibition / Round Room Live",
    team: str | None = "f1_official",
    location: str = "ExCeL London, Royal Victoria Dock, London, UK",
    edition: str = "LONDON",
    start_date: str = "2026-08-23",
    end_date: str = "2027-03-02",
    booking_url: str | None = "https://f1exhibition.com/london/",
) -> dict[str, Any]:
    return {
        "source_id": "f1-exhibition-official",
        "external_key": external_key,
        "source_url": "https://f1exhibition.com/london/",
        "observed_at": "2026-12-01T07:40:00.654321Z",
        "body_sha256": "a" * 64,
        "extractor_version": "static-scrapling-v1",
        "quality_score": 0.92,
        "facts": {
            "kind": kind,
            "activity_category": category,
            "lifecycle": "scheduled",
            "title": title,
            "organizer": organizer,
            "team": team,
            "location": location,
            "start_date": start_date,
            "end_date": end_date,
            "time_zone": "Europe/London",
            "booking_at": "2026-06-28T09:00:00Z",
            "booking_channel": "Official F1 Exhibition Ticketing",
            "booking_url": booking_url,
            "announced_at": "2026-06-20T09:00:00Z",
            "summary": "Official touring Formula 1 museum exhibition in London.",
            "cover_title": "F1\nExhibition",
            "edition": edition,
            "accent_hex": "E10600",
            "poster_url": "https://f1exhibition.com/wp-content/uploads/london-hero.jpg",
            "coordinates": {"latitude": 51.5085, "longitude": 0.0298},
            "pricing": {
                "amount_min": 24.0,
                "amount_max": 79.0,
                "currency": "GBP",
                "display_label": "GBP 24.00 - 79.00",
            },
        },
    }


@pytest.mark.asyncio
async def test_openapi_spec_paths_and_health_probes(api_client: AsyncClient) -> None:
    """Verify FastAPI routes cover OpenAPI v1.2 + v1.1 backward-compat paths and health."""
    contracts_dir = Path(__file__).resolve().parents[2] / "contracts"
    spec_v12 = yaml.safe_load((contracts_dir / "openapi-paddock-v1.2.yaml").read_text("utf-8"))
    spec_v11 = yaml.safe_load((contracts_dir / "openapi-paddock-v1.1.yaml").read_text("utf-8"))
    assert spec_v12["info"]["version"] == API_VERSION

    generated = (await api_client.get("/openapi.json")).json()
    for contract_path in spec_v11["paths"]:
        assert contract_path in generated["paths"], f"Missing v1.1 compat route {contract_path}"
    for contract_path in spec_v12["paths"]:
        assert contract_path in generated["paths"], f"Missing v1.2 route {contract_path}"

    live = await api_client.get("/health/live")
    assert live.status_code == 200
    assert live.headers["X-API-Version"] == API_VERSION
    assert live.json() == {
        "status": "ok",
        "service": "paddock-event-radar",
        "version": API_VERSION,
    }

    ready = await api_client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.headers["X-API-Version"] == API_VERSION
    assert ready.json() == {
        "status": "ready",
        "service": "paddock-event-radar",
        "version": API_VERSION,
        "database": "ok",
        "migration_head": "0003_producer_tokens",
    }


@pytest.mark.asyncio
async def test_events_pagination_filters_etag_and_sources_view(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify GET /v1/events filters, immutable UUID cursor paging, ETag/304, and /v1/sources."""
    _, token_ex = await seed_source(
        source_id="f1-exhibition-official",
        publisher="Formula 1 Exhibition",
        tier=2,
        allowed_hosts=["f1exhibition.com"],
    )
    _, token_merc = await seed_source(
        source_id="mercedes-team-events",
        publisher="Mercedes-AMG PETRONAS F1 Team",
        tier=4,
        allowed_hosts=["www.mercedesamgf1.com"],
    )

    # Seed 1: London exhibition (with booking)
    r1 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_ex}", "Idempotency-Key": "idem-london-1"},
        json=_sample_exhibition_payload(),
    )
    assert r1.status_code == 202
    london_id = r1.json()["event_id"]

    # Seed 2: Mercedes popup (without booking)
    merc_payload = {
        "source_id": "mercedes-team-events",
        "external_key": "mercedes-2026-shanghai-popup",
        "source_url": "https://www.mercedesamgf1.com/news/shanghai-popup",
        "observed_at": "2026-12-01T08:00:00Z",
        "body_sha256": "b" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "popup_store",
            "lifecycle": "scheduled",
            "title": "Mercedes-AMG Shanghai Popup",
            "organizer": "Mercedes-AMG PETRONAS F1 Team",
            "team": "mercedes",
            "location": "Shanghai Jing'an Joy City",
            "edition": "SHANGHAI",
            "start_date": "2026-03-13",
            "end_date": "2026-03-15",
            "time_zone": "Asia/Shanghai",
        },
    }
    r2 = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_merc}", "Idempotency-Key": "idem-merc-1"},
        json=merc_payload,
    )
    assert r2.status_code == 202
    merc_id = r2.json()["event_id"]

    # Public source registry never leaks token_sha256
    src_resp = await api_client.get("/v1/sources", params={"enabled_only": True})
    assert src_resp.status_code == 200
    src_items = src_resp.json()["items"]
    assert len(src_items) == 2
    assert all("token_sha256" not in item for item in src_items)

    # Cursor pagination in ascending UUID order (limit=1)
    p1 = await api_client.get("/v1/events", params={"limit": 1})
    assert p1.status_code == 200
    etag_p1 = p1.headers["ETag"]
    page1_data = p1.json()
    assert len(page1_data["items"]) == 1
    assert page1_data["next_cursor"] is not None

    # Conditional GET If-None-Match -> 304 Not Modified
    cached = await api_client.get(
        "/v1/events",
        params={"limit": 1},
        headers={"If-None-Match": etag_p1},
    )
    assert cached.status_code == 304
    assert cached.headers["ETag"] == etag_p1

    p2 = await api_client.get(
        "/v1/events", params={"limit": 1, "cursor": page1_data["next_cursor"]}
    )
    assert p2.status_code == 200
    page2_data = p2.json()
    assert len(page2_data["items"]) == 1
    assert page2_data["next_cursor"] is None
    emitted_ids = [page1_data["items"][0]["id"], page2_data["items"][0]["id"]]
    # v2 smart ordering: upcoming scheduled events sorted soonest start_date first (2026-03-13 before 2026-08-23)
    assert emitted_ids == [merc_id, london_id]

    # Malformed cursor -> 400
    bad_cur = await api_client.get("/v1/events", params={"cursor": "not-a-valid-cursor!!!"})
    assert bad_cur.status_code == 400
    assert bad_cur.json()["code"] == "invalid_cursor"

    # Rich WP-2 / WP-5 filters
    by_cat = await api_client.get("/v1/events", params={"activity_category": "f1_exhibition"})
    assert [i["id"] for i in by_cat.json()["items"]] == [london_id]
    assert by_cat.json()["items"][0]["last_verified_at"] is not None
    assert len(by_cat.json()["items"][0]["sources"]) == 1

    by_org = await api_client.get("/v1/events", params={"organizer": "round room"})
    assert [i["id"] for i in by_org.json()["items"]] == [london_id]

    by_booking = await api_client.get("/v1/events", params={"has_booking": True})
    assert [i["id"] for i in by_booking.json()["items"]] == [london_id]

    no_booking = await api_client.get("/v1/events", params={"has_booking": False})
    assert [i["id"] for i in no_booking.json()["items"]] == [merc_id]

    by_date = await api_client.get(
        "/v1/events",
        params={"starts_after": "2026-08-01", "starts_before": "2026-09-01"},
    )
    assert [i["id"] for i in by_date.json()["items"]] == [london_id]

    # Single event detail + ETag + 404
    detail = await api_client.get(f"/v1/events/{london_id}")
    assert detail.status_code == 200
    detail_etag = detail.headers["ETag"]
    detail_304 = await api_client.get(
        f"/v1/events/{london_id}", headers={"If-None-Match": detail_etag}
    )
    assert detail_304.status_code == 304

    missing = await api_client.get("/v1/events/00000000-0000-7000-8000-000000000999")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_ios_drop_events_projection_verbatim_swift_compatibility(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify GET /v1/ios/drop-events matches Paddock/Domain/DropEvent.swift Codable verbatim."""
    _, token_ex = await seed_source(
        source_id="f1-exhibition-official",
        publisher="Formula 1 Exhibition",
        tier=2,
        allowed_hosts=["f1exhibition.com", "www.fia.com"],
    )

    # Submit 1 non-race activity (f1_official -> safe team mapping) + 1 race_weekend
    await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_ex}", "Idempotency-Key": "ios-1"},
        json=_sample_exhibition_payload(),
    )
    await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_ex}", "Idempotency-Key": "ios-race-1"},
        json={
            "source_id": "f1-exhibition-official",
            "external_key": "f1-2026-abu-dhabi",
            "source_url": "https://www.fia.com/news/2026-calendar",
            "observed_at": "2026-12-01T06:01:23.694496Z",
            "body_sha256": "c" * 64,
            "facts": {
                "kind": "race_weekend",
                "title": "2026 Abu Dhabi Grand Prix",
                "location": "Yas Marina, Abu Dhabi",
                "start_date": "2026-12-04",
                "end_date": "2026-12-06",
            },
        },
    )

    resp = await api_client.get("/v1/ios/drop-events", params={"non_race_only": True})
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    ev = items[0]

    required_swift_keys = {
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
    assert required_swift_keys.issubset(ev.keys())
    assert ev["team"] in {"mercedes", "ferrari", "mclaren", "redbull"}
    assert ev["category"] in {"popup", "merchDrop", "watchParty"}
    assert ev["bookingChannel"] == "https://f1exhibition.com/london/"
    assert ISO8601_WHOLE_SECOND_RE.fullmatch(ev["bookingStartTime"])
    assert ISO8601_WHOLE_SECOND_RE.fullmatch(ev["announcedAt"])
    assert ISO8601_WHOLE_SECOND_RE.fullmatch(ev["attributions"][0]["observedAt"])
