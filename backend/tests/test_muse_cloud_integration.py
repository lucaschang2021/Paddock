"""Sprint 003.1 integration tests: Neon TLS, revocable scoped tokens, /v1/producer-runs."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import ssl
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from httpx import ASGITransport, AsyncClient, Request
from pydantic import SecretStr
from sqlalchemy import func, select

from paddock_service.db import DatabaseManager, prepare_asyncpg_engine_args
from paddock_service.intelligence import compute_request_sha256, hash_producer_token
from paddock_service.models import (
    EventModel,
    EventRevisionModel,
    ObservationModel,
    ProducerTokenModel,
    SchedulerRunLogModel,
    SourceModel,
    SourceScheduleStateModel,
)
from scripts.mint_producer_token import (
    MUSE_SOURCE_SPEC,
    _assert_outside_git_worktree,
    _normalize_registry_entry,
    list_producer_tokens,
    provision_sources_and_tokens,
    revoke_producer_token,
)


@pytest.fixture
def reviewed_client(api_client: AsyncClient) -> AsyncClient:
    """These legacy tests exercise the approved path, with an ephemeral reviewer."""
    key = secrets.token_hex(32)
    app = cast(Any, cast(ASGITransport, api_client._transport).app)
    app.state.settings.muse_review_key = SecretStr(key)

    async def sign(request: Request) -> None:
        if request.url.path == "/v1/observations" and request.method == "POST":
            digest = compute_request_sha256(json.loads(request.content))
            request.headers["X-Paddock-Review"] = hmac.digest(
                key.encode(), b"paddock:review:v1:" + digest.encode(), "sha256"
            ).hex()

    api_client.event_hooks["request"].append(sign)
    return api_client


def test_prepare_asyncpg_engine_args_neon_tls() -> None:
    """Ported FlowTracer Neon TLS helper strips sslmode/channel_binding & enables SSL."""
    neon_url = (
        "postgresql://user:pass@ep-cool-host.us-east-2.aws.neon.tech/paddock_prod"
        "?sslmode=require&channel_binding=require&application_name=paddock"
    )
    cleaned_url, connect_args = prepare_asyncpg_engine_args(neon_url)
    assert cleaned_url == (
        "postgresql+asyncpg://user:pass@ep-cool-host.us-east-2.aws.neon.tech/paddock_prod"
        "?application_name=paddock"
    )
    assert isinstance(connect_args.get("ssl"), ssl.SSLContext)

    local_url, local_args = prepare_asyncpg_engine_args(
        "postgresql+asyncpg://paddock:secret@127.0.0.1:55432/paddock_test"
    )
    assert local_url == "postgresql+asyncpg://paddock:secret@127.0.0.1:55432/paddock_test"
    assert local_args == {}


def test_mint_refuses_credentials_inside_git_worktree() -> None:
    inside_repo = Path(__file__).resolve().parent / "leaked_tokens.json"
    with pytest.raises(ValueError, match="Refusing to write plaintext"):
        _assert_outside_git_worktree(inside_repo)


@pytest.mark.asyncio
async def test_muse_token_mint_revoke_scopes_expiry_and_source_visibility(
    db_manager: DatabaseManager,
    api_client: AsyncClient,
    migrated_database_url: str,
) -> None:
    """Verify minting, scopes, expiry, instant revocation (401), and source staying enabled."""
    muse_spec = _normalize_registry_entry(MUSE_SOURCE_SPEC, force_enable=True)
    res_full = await provision_sources_and_tokens(
        [muse_spec],
        database_url=migrated_database_url,
        rotate_existing=False,
        label="muse-cloud-primary",
        scopes=["observations:write", "runs:write", "receipts:read"],
        expires_days=30,
    )
    primary_token = res_full["tokens"]["muse-instagram-cloud"]
    assert primary_token.startswith("pdk_live_muse_instagram_cloud_")

    # Mint a second, run-only token for the same source (multi-token support!)
    res_runs_only = await provision_sources_and_tokens(
        [muse_spec],
        database_url=migrated_database_url,
        rotate_existing=True,
        label="muse-heartbeat-only",
        scopes=["runs:write", "receipts:read"],
    )
    runs_only_token = res_runs_only["tokens"]["muse-instagram-cloud"]
    assert runs_only_token != primary_token

    # Provision a second source for cross-source isolation tests
    other_spec = _normalize_registry_entry(
        {
            "source_id": "other-partner",
            "publisher": "Other Partner",
            "tier": 5,
            "source_type": "api",
            "allowed_hosts": ["other.example.com"],
        },
        force_enable=True,
    )
    res_other = await provision_sources_and_tokens(
        [other_spec],
        database_url=migrated_database_url,
        rotate_existing=False,
        label="other-primary",
    )
    other_token = res_other["tokens"]["other-partner"]

    # Runs-only token CANNOT submit observations (403 insufficient_scope), CAN submit runs (202)
    obs_payload: dict[str, Any] = {
        "source_id": "muse-instagram-cloud",
        "external_key": "ig-tagheuer-3501001",
        "source_url": "https://www.instagram.com/p/C_muse_001/",
        "observed_at": "2026-12-07T10:00:00Z",
        "body_sha256": "a" * 64,
        "facts": {
            "kind": "popup",
            "activity_category": "sponsor_activation",
            "title": "TAG Heuer Monaco Heritage Pop-Up",
            "organizer": "TAG Heuer",
            "booking_status": "open",
            "region": "Monaco",
            "start_date": "2026-06-05",
            "end_date": "2026-06-07",
        },
    }
    forbidden_obs = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {runs_only_token}", "Idempotency-Key": "scope-test-1"},
        json=obs_payload,
    )
    assert forbidden_obs.status_code == 403
    assert forbidden_obs.json()["code"] == "insufficient_scope"

    run_ok = await api_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {runs_only_token}", "Idempotency-Key": "run-scope-1"},
        json={
            "source_id": "muse-instagram-cloud",
            "status": "not_modified",
            "fetched_count": 10,
            "unchanged_count": 10,
            "duration_ms": 420,
        },
    )
    assert run_ok.status_code == 202
    run_id = run_ok.json()["run_id"]

    # Cross-source token CANNOT read Muse's run receipt (404) or write to Muse (403)
    cross_read = await api_client.get(
        f"/v1/producer-runs/{run_id}",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert cross_read.status_code == 404
    cross_write = await api_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {other_token}", "Idempotency-Key": "cross-write"},
        json={"source_id": "muse-instagram-cloud", "status": "success"},
    )
    assert cross_write.status_code == 403

    # Verify primary token works & updates last_used_at
    primary_obs = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {primary_token}", "Idempotency-Key": "muse-obs-1"},
        json=obs_payload,
    )
    assert primary_obs.status_code == 202

    listed = await list_producer_tokens(
        database_url=migrated_database_url, source_id="muse-instagram-cloud"
    )
    assert len(listed) == 2
    primary_meta = next(t for t in listed if t["label"] == "muse-cloud-primary")
    assert primary_meta["last_used_at"] is not None
    assert primary_meta["expires_at"] is not None

    # Revoke primary token -> 401 token_revoked, while source stays enabled & 2nd token works!
    revoked_info = await revoke_producer_token(
        database_url=migrated_database_url,
        identifier=primary_meta["token_id"],
        reason="rotated after muse deployment",
    )
    assert revoked_info["revoked"] is True

    rejected_after_revoke = await api_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {primary_token}", "Idempotency-Key": "muse-obs-2"},
        json=obs_payload,
    )
    assert rejected_after_revoke.status_code == 401
    assert rejected_after_revoke.json()["code"] == "token_revoked"

    # Source remains visible & enabled in /v1/sources
    src_resp = await api_client.get("/v1/sources", params={"enabled_only": True})
    assert "muse-instagram-cloud" in {item["source_id"] for item in src_resp.json()["items"]}

    # Runs-only token still works independently after primary token revocation!
    run_after = await api_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {runs_only_token}", "Idempotency-Key": "run-scope-2"},
        json={"source_id": "muse-instagram-cloud", "status": "not_modified"},
    )
    assert run_after.status_code == 202

    # Expired token -> 401 token_expired
    expired_raw = "pdk_live_expired_test_token_123456"
    async with db_manager.session_factory() as session:
        session.add(
            ProducerTokenModel(
                id=uuid.uuid4(),
                source_id="muse-instagram-cloud",
                token_sha256=hash_producer_token(expired_raw),
                label="expired-token",
                scopes=["observations:write", "runs:write", "receipts:read"],
                expires_at=datetime.now(UTC) - timedelta(minutes=5),
            )
        )
        await session.commit()

    expired_resp = await api_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {expired_raw}", "Idempotency-Key": "exp-1"},
        json={"source_id": "muse-instagram-cloud", "status": "success"},
    )
    assert expired_resp.status_code == 401
    assert expired_resp.json()["code"] == "token_expired"


@pytest.mark.asyncio
async def test_muse_closed_loop_observations_heartbeats_and_failure_recovery(
    db_manager: DatabaseManager,
    reviewed_client: AsyncClient,
    migrated_database_url: str,
) -> None:
    """Verify retries, 0-dup dedup, 409 conflict, rev bump + notif, and 0-event heartbeats."""
    muse_spec = _normalize_registry_entry(MUSE_SOURCE_SPEC, force_enable=True)
    res = await provision_sources_and_tokens(
        [muse_spec],
        database_url=migrated_database_url,
        rotate_existing=False,
        label="muse-e2e",
    )
    token = res["tokens"]["muse-instagram-cloud"]

    def _obs(booking_status: str, body_tag: str) -> dict[str, Any]:
        return {
            "source_id": "muse-instagram-cloud",
            "external_key": "ig-heineken-3502001",
            "source_url": "https://www.instagram.com/p/C_heineken_01/",
            "observed_at": "2026-12-07T11:00:00Z",
            "body_sha256": hashlib.sha256(body_tag.encode("utf-8")).hexdigest(),
            "extractor_version": "muse-cloud-v1",
            "facts": {
                "kind": "popup",
                "activity_category": "sponsor_activation",
                "lifecycle": "scheduled",
                "booking_status": booking_status,
                "title": "Heineken 0.0 Silverstone Pit-Wall Fan Lounge",
                "organizer": "Heineken",
                "team": None,
                "region": "Silverstone, UK",
                "venue": "Silverstone Fan Village",
                "start_date": "2026-07-03",
                "end_date": "2026-07-05",
                "booking_url": "https://www.heineken.com/silverstone-lounge",
            },
        }

    # 1. Create event + exact retry returns identical observation_id & event_id (0 duplicates)
    r1 = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-1"},
        json=_obs("open", "post-v1"),
    )
    assert r1.status_code == 202
    event_id = r1.json()["event_id"]

    r1_retry = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-1"},
        json=_obs("open", "post-v1"),
    )
    assert r1_retry.status_code == 202
    assert r1_retry.json() == r1.json()

    # 2. Same Idempotency-Key with different payload -> 409 Conflict
    r1_conflict = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-1"},
        json=_obs("sold_out", "post-v2"),
    )
    assert r1_conflict.status_code == 409

    # 3. New key with identical facts -> 0 duplicate events & revision stays 1
    r1_dup_key = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-1b"},
        json=_obs("open", "post-v1"),
    )
    assert r1_dup_key.status_code == 202
    assert r1_dup_key.json()["event_id"] == event_id

    # At the same observation time a different booking claim needs review.
    tie = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-tie"},
        json=_obs("sold_out", "post-v2"),
    )
    assert tie.status_code == 202 and tie.json()["state"] == "needs_review"
    current = (await reviewed_client.get(f"/v1/events/{event_id}")).json()
    assert (current["revision"], current["booking_status"]) == (1, "open")

    # 4. A later change (open -> sold_out) bumps revision and emits one notification.
    r2 = await reviewed_client.post(
        "/v1/observations",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-heineken-2"},
        json=dict(_obs("sold_out", "post-v2"), observed_at="2026-12-07T11:01:00Z"),
    )
    assert r2.status_code == 202
    ev_v2 = (await reviewed_client.get(f"/v1/events/{event_id}")).json()
    assert ev_v2["revision"] == 2
    assert ev_v2["booking_status"] == "sold_out"

    notif_resp = await reviewed_client.get("/v1/notifications", params={"event_id": event_id})
    assert [i["notification_type"] for i in notif_resp.json()["items"]] == [
        "event_created",
        "booking_sold_out",
    ]

    # Count observations/events/revisions BEFORE 0-event heartbeat
    async with db_manager.session_factory() as session:
        obs_before = (await session.execute(select(func.count(ObservationModel.id)))).scalar_one()
        ev_before = (await session.execute(select(func.count(EventModel.id)))).scalar_one()
        rev_before = (
            await session.execute(select(func.count(EventRevisionModel.revision)))
        ).scalar_one()

    # 5. 0-new-event Muse Heartbeat via POST /v1/producer-runs
    heartbeat_body = {
        "source_id": "muse-instagram-cloud",
        "status": "not_modified",
        "fetched_count": 42,
        "new_events_count": 0,
        "updated_events_count": 0,
        "unchanged_count": 42,
        "duration_ms": 1850,
        "checkpoint": {
            "accounts_scanned": 9,
            "cursors": {"tagheuer": "2026-12-07T11:30:00Z|3501003"},
        },
    }
    hb1 = await reviewed_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-run-001"},
        json=heartbeat_body,
    )
    assert hb1.status_code == 202
    hb_json = hb1.json()
    assert hb_json["status"] == "not_modified"
    assert hb_json["checkpoint"]["accounts_scanned"] == 9

    # Exact replay returns identical run_id; conflicting payload returns 409
    hb1_retry = await reviewed_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-run-001"},
        json=heartbeat_body,
    )
    assert hb1_retry.status_code == 202
    assert hb1_retry.json()["run_id"] == hb_json["run_id"]

    hb1_conflict = await reviewed_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-run-001"},
        json={**heartbeat_body, "fetched_count": 99},
    )
    assert hb1_conflict.status_code == 409

    # GET /v1/producer-runs/{run_id} returns exact receipt
    hb_get = await reviewed_client.get(
        f"/v1/producer-runs/{hb_json['run_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert hb_get.status_code == 200
    assert hb_get.json()["run_id"] == hb_json["run_id"]

    # Confirm ZERO fake Observations, Events, or Revisions were created by heartbeat!
    async with db_manager.session_factory() as session:
        obs_after = (await session.execute(select(func.count(ObservationModel.id)))).scalar_one()
        ev_after = (await session.execute(select(func.count(EventModel.id)))).scalar_one()
        rev_after = (
            await session.execute(select(func.count(EventRevisionModel.revision)))
        ).scalar_one()
        assert obs_after == obs_before == 4
        counts = await session.execute(
            select(ObservationModel.state, func.count(ObservationModel.id))
            .group_by(ObservationModel.state)
        )
        assert {state: n for state, n in counts} == {"applied": 3, "needs_review": 1}
        assert ev_after == ev_before == 1
        assert rev_after == rev_before == 2

        run_count = (
            await session.execute(select(func.count(SchedulerRunLogModel.id)))
        ).scalar_one()
        assert run_count == 1
        sched_st = (
            await session.execute(
                select(SourceScheduleStateModel).where(
                    SourceScheduleStateModel.source_id == "muse-instagram-cloud"
                )
            )
        ).scalar_one()
        assert sched_st.checkpoint["accounts_scanned"] == 9
        assert sched_st.health_status == "healthy"

    # 6. Failed run degrades health, subsequent success run recovers to healthy!
    fail_run = await reviewed_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-run-002"},
        json={
            "source_id": "muse-instagram-cloud",
            "status": "failed",
            "error_code": "ig_rate_limit",
            "duration_ms": 500,
        },
    )
    assert fail_run.status_code == 202
    health_degraded = (await reviewed_client.get("/v1/scheduler/health")).json()
    assert health_degraded["status"] == "degraded"
    assert health_degraded["degraded_sources"] == 1

    recover_run = await reviewed_client.post(
        "/v1/producer-runs",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "muse-run-003"},
        json={"source_id": "muse-instagram-cloud", "status": "success", "duration_ms": 900},
    )
    assert recover_run.status_code == 202
    health_ok = (await reviewed_client.get("/v1/scheduler/health")).json()
    assert health_ok["status"] == "healthy"
    assert health_ok["healthy_sources"] == 1
    assert isinstance(SourceModel.id, object)


async def test_future_observation_does_not_block_current_evidence(
    reviewed_client: AsyncClient, seed_source: Any,
) -> None:
    sid = "muse-instagram-cloud"
    _, token = await seed_source(source_id=sid, tier=5, allowed_hosts=["www.instagram.com"])
    now = datetime.now(UTC)
    for delta, expected in [(timedelta(days=2), 422), (timedelta(), 202)]:
        result = await reviewed_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "clock-skew"},
            json={
                "source_id": sid, "external_key": "local-clock",
                "source_url": "https://www.instagram.com/p/local_clock/",
                "observed_at": (now + delta).isoformat(), "body_sha256": "b" * 64,
                "facts": {"kind": "popup", "title": "Clock fixture", "lifecycle": "scheduled",
                          "activity_category": "popup_store", "booking_status": "open"},
            },
        )
        assert result.status_code == expected
    (row,) = (await reviewed_client.get("/v1/events")).json()["items"]
    assert row["revision"] == 1 and row["id"] == result.json()["event_id"]


async def test_late_booking_change_cannot_reopen_sold_out_event(
    reviewed_client: AsyncClient, seed_source: Any,
) -> None:
    sid = "muse-instagram-cloud"
    _, token = await seed_source(source_id=sid, tier=5, allowed_hosts=["www.instagram.com"])
    event_id = None
    for n, (hour, status) in enumerate([(10, "open"), (12, "sold_out"), (11, "open")]):
        response = await reviewed_client.post(
            "/v1/observations",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": f"late-{n}"},
            json={
                "source_id": sid, "external_key": "stable-post",
                "source_url": "https://www.instagram.com/p/local_fixture/",
                "observed_at": f"2026-12-01T{hour}:00:00Z",
                "body_sha256": str(n) * 64,
                "facts": {"kind": "popup", "title": "Local test", "lifecycle": "scheduled",
                          "activity_category": "popup_store", "booking_status": status,
                          "booking_url": "https://x.invalid/r" if status == "open" else None,
                          "booking_channel": "Online" if status == "open" else None},
            },
        )
        assert response.status_code == 202
        event_id = event_id or response.json()["event_id"]
        assert response.json()["event_id"] == event_id
    item = (await reviewed_client.get(f"/v1/events/{event_id}")).json()
    assert (item["booking_status"], item["revision"]) == ("sold_out", 2)
    assert item["booking_url"] is None and item["booking_channel"] is None
    notices = (await reviewed_client.get("/v1/notifications", params={"event_id": event_id})).json()
    assert [n["notification_type"] for n in notices["items"]] == [
        "event_created", "booking_sold_out",
    ]
