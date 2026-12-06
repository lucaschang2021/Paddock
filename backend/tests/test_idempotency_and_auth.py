"""WP-2 Bearer auth, cross-source isolation, idempotency, 422 policy, and concurrency tests."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import SeedSourceFn


def _valid_obs(
    source_id: str, external_key: str = "ext-1", title: str = "Event A"
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "external_key": external_key,
        "source_url": "https://f1exhibition.com/london/",
        "observed_at": "2026-12-01T09:00:00Z",
        "body_sha256": "1" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "f1_exhibition",
            "title": title,
            "organizer": "Formula 1 Exhibition",
            "location": "ExCeL London, London",
            "edition": "LONDON",
            "start_date": "2026-08-23",
            "end_date": "2026-08-30",
            "time_zone": "Europe/London",
        },
    }


@pytest.mark.asyncio
async def test_auth_401_403_and_strict_observation_receipt_isolation(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify 401 invalid token, 403 wrong/disabled source, and 404 cross-source receipt read."""
    _, token_a = await seed_source(
        source_id="source-alpha",
        allowed_hosts=["f1exhibition.com"],
        enabled=True,
    )
    _, token_b = await seed_source(
        source_id="source-bravo",
        allowed_hosts=["f1exhibition.com"],
        enabled=True,
    )
    _, token_disabled = await seed_source(
        source_id="source-disabled",
        allowed_hosts=["f1exhibition.com"],
        enabled=False,
    )

    # Missing or bogus token -> 401
    r_no_auth = await api_client.post(
        "/v1/observations",
        headers={"Idempotency-Key": "k-1"},
        json=_valid_obs("source-alpha"),
    )
    assert r_no_auth.status_code == 401

    r_bad_auth = await api_client.post(
        "/v1/observations",
        headers={"Authorization": "Bearer wrong-token", "Idempotency-Key": "k-1"},
        json=_valid_obs("source-alpha"),
    )
    assert r_bad_auth.status_code == 401

    # Valid token bound to source-alpha attempting to write source-bravo -> 403
    r_cross_write = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "k-1"},
        json=_valid_obs("source-bravo"),
    )
    assert r_cross_write.status_code == 403

    # Disabled source -> 403
    r_disabled = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_disabled}", "Idempotency-Key": "k-1"},
        json=_valid_obs("source-disabled"),
    )
    assert r_disabled.status_code == 403

    # Authorized write by source-alpha -> 202
    r_ok = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "k-alpha-1"},
        json=_valid_obs("source-alpha"),
    )
    assert r_ok.status_code == 202
    obs_id = r_ok.json()["observation_id"]

    # Owner source-alpha can read its receipt -> 200
    g_own = await api_client.get(
        f"/v1/observations/{obs_id}",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert g_own.status_code == 200
    assert g_own.json()["observation_id"] == obs_id

    # Valid token for source-bravo MUST get 404 (never 200 or 403 leak)
    g_other = await api_client.get(
        f"/v1/observations/{obs_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert g_other.status_code == 404

    # Invalid token on GET receipt -> 401
    g_invalid = await api_client.get(
        f"/v1/observations/{obs_id}",
        headers={"Authorization": "Bearer invalid-secret"},
    )
    assert g_invalid.status_code == 401


@pytest.mark.asyncio
async def test_idempotency_replay_202_conflict_409_and_policy_422(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Verify exact Idempotency-Key replay (202), mutated payload (409), and domain policy (422)."""
    _, token_a = await seed_source(
        source_id="source-alpha",
        allowed_hosts=["f1exhibition.com"],
        enabled=True,
    )
    headers = {"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-fixed-001"}
    payload = _valid_obs("source-alpha")

    first = await api_client.post("/v1/observations", headers=headers, json=payload)
    assert first.status_code == 202
    first_body = first.json()

    # Exact retry returns identical observation_id & event_id
    replay = await api_client.post("/v1/observations", headers=headers, json=payload)
    assert replay.status_code == 202
    assert replay.json() == first_body

    # Same Idempotency-Key with mutated title -> 409 Conflict
    mutated = _valid_obs("source-alpha", title="Mutated Event Title")
    conflict = await api_client.post("/v1/observations", headers=headers, json=mutated)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "idempotency_conflict"

    # Missing Idempotency-Key -> 400
    no_idem = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}"},
        json=payload,
    )
    assert no_idem.status_code == 400

    # Host outside allowed_hosts -> 422
    bad_host = _valid_obs("source-alpha", external_key="ext-host")
    bad_host["source_url"] = "https://evil.example.org/event"
    r_host = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-host"},
        json=bad_host,
    )
    assert r_host.status_code == 422
    assert r_host.json()["code"] == "disallowed_source_host"

    # Non-HTTPS URL -> 422
    http_url = _valid_obs("source-alpha", external_key="ext-http")
    http_url["source_url"] = "http://f1exhibition.com/london/"
    r_http = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-http"},
        json=http_url,
    )
    assert r_http.status_code == 422

    # Reversed dates (end_date < start_date) -> 422
    bad_dates = _valid_obs("source-alpha", external_key="ext-dates")
    bad_dates["facts"]["start_date"] = "2026-09-10"
    bad_dates["facts"]["end_date"] = "2026-09-01"
    r_dates = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-dates"},
        json=bad_dates,
    )
    assert r_dates.status_code == 422

    # Invalid IANA timezone -> 422
    bad_tz = _valid_obs("source-alpha", external_key="ext-tz")
    bad_tz["facts"]["time_zone"] = "Mars/Olympus_Mons"
    r_tz = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-tz"},
        json=bad_tz,
    )
    assert r_tz.status_code == 422
    assert r_tz.json()["code"] == "bad_timezone"


@pytest.mark.asyncio
async def test_concurrent_duplicate_submissions_never_duplicate_events(
    api_client: AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    """Prove `pg_advisory_xact_lock` serializes concurrent duplicate & cross-source writes."""
    _, token_a = await seed_source(
        source_id="source-alpha",
        tier=2,
        allowed_hosts=["f1exhibition.com"],
    )
    _, token_b = await seed_source(
        source_id="source-bravo",
        tier=5,
        allowed_hosts=["f1exhibition.com"],
    )

    payload_a = _valid_obs("source-alpha", external_key="london-ex-2026")
    payload_b = _valid_obs("source-bravo", external_key="venue-london-ex-2026")

    responses = await asyncio.gather(
        api_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "race-idem-1"},
            json=payload_a,
        ),
        api_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "race-idem-1"},
            json=payload_a,
        ),
        api_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token_b}", "Idempotency-Key": "race-idem-2"},
            json=payload_b,
        ),
    )

    assert all(r.status_code == 202 for r in responses)
    event_ids = {r.json()["event_id"] for r in responses}
    assert len(event_ids) == 1

    events_page = (await api_client.get("/v1/events")).json()
    assert len(events_page["items"]) == 1
