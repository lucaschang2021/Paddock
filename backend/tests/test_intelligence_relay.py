"""Real loopback TLS + PG. Never touch a live Muse database or public endpoint."""

import asyncio
import json
import os
import secrets
import socket
import ssl
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from scripts import muse_relay as relay
from scripts.network_watch import sample
from scripts.review_muse import Decision, issue
from tests.conftest import SeedSourceFn
from tests.relay_support import LostReply, cert, queued, seal

Json = dict[str, Any]


def fixture() -> Json:
    return {
        "event_id": "evt-123",
        "source_account": "brand",
        "event_name": "Sample weekend",
        "event_type": "fan event",
        "organizer": "Example",
        "country": "Malaysia",
        "city": "Kuala Lumpur",
        "venue": "Test Hall",
        "start_datetime": "2026-12-11T10:00:00+08:00",
        "end_datetime": None,
        "timezone": "Asia/Kuala_Lumpur",
        "drivers": [],
        "booking_url": None,
        "booking_status": "open",
        "confidence": "medium",
        "verification_status": "verified",
        "first_seen_at": "2026-12-08T14:23:34Z",
        "last_checked_at": "2026-12-08T14:24:37Z",
        "post_url": "https://www.instagram.com/p/example1/",
        "post_published_at": "2026-12-08T13:56:18Z",
    }


def decision(raw: Json) -> Decision:
    return Decision.model_validate(
        {
            "event_id": raw["event_id"],
            "post_url": raw["post_url"],
            "first_day": "2026-12-11",
            "last_day": "2026-12-13",
            "time_scope": "session_only",
            "announcement": "https://example.org/public-notice",
            "fingerprint": relay.digest(raw),
            "lifecycle": raw.get("event_status", "scheduled"),
        }
    )


def test_producer_compatibility_and_review(tmp_path: Path) -> None:
    raw = seal(fixture())
    nested = {
        "producer": "muse-paddock-collector",
        "schema_version": "paddock-event/1",
        "revision": "revision",
        "event": fixture(),
        **{k: raw[k] for k in ("event_id", "content_hash", "idempotency_key")},
    }
    assert relay.parse(nested) == raw
    assert relay.parse(raw) == raw
    assert "error" in queued(tmp_path / "producer.db", dict(raw, venue="forged"))
    for change in (
        {"verification_status": "unverified"},
        {"confidence": "low"},
        {"post_url": "https://www.instagram.com/stories/a/1"},
        {"event_status": "cancelled"},
    ):
        with pytest.raises(ValueError):
            issue(seal(dict(raw, **change)), decision(raw), secrets.token_bytes(32))
    unverified = seal(dict(raw, verification_status="unverified"))
    with pytest.raises(ValueError):
        issue(unverified, decision(unverified), secrets.token_bytes(32))
    with pytest.raises(ValueError):
        relay.Receiver("http://example.org", "refuse")


def test_reviewed_popup_requires_current_booking_evidence() -> None:
    key = secrets.token_bytes(32)
    raw = seal(dict(fixture(), event_type="pop-up", booking_url="https://example.invalid/entry"))
    review = decision(raw)
    from paddock_service.schemas import BookingStatus

    review.availability = BookingStatus.OPEN
    with pytest.raises(ValueError, match="missing verified"):
        issue(raw, review, key)
    review.verified_booking_url = "https://example.invalid/other"
    with pytest.raises(ValueError, match="link mismatch"):
        issue(raw, review, key)
    review.verified_booking_url = raw["booking_url"]
    facts = issue(raw, review, key)["body"]["facts"]
    assert (facts["kind"], facts["activity_category"]) == ("popup", "popup_store")
    assert facts["booking_url"] == raw["booking_url"]
    review.availability = BookingStatus.UNKNOWN
    review.booking_status = "closed"
    with pytest.raises(ValueError, match="inactive bookings"):
        issue(raw, review, key)
    review.verified_booking_url = None
    assert "booking_url" not in issue(raw, review, key)["body"]["facts"]


def exercise(tmp: Path, base: str, token: str, secret: bytes, pem: Path) -> None:
    tls = ssl.create_default_context(cafile=str(pem))
    remote = LostReply(base, token, tls)
    src, ledger = tmp / "copy.db", tmp / "relay.db"
    raw = seal(fixture())
    review = decision(raw)
    if directory := os.getenv("PADDOCK_KL_REPLAY_DIR"):
        # Offline transcribed facts, reconstructed hash. No production token/receipt.
        raw = seal(json.loads((Path(directory) / "realKL.json").read_bytes()))
        data = json.loads((Path(directory) / "kl-review.json").read_bytes())
        review = Decision.model_validate(
            dict(data, fingerprint=relay.digest(raw), lifecycle="scheduled")
        )
    first = queued(src, raw)
    ticket = issue(raw, review, secret)
    fp = first["fingerprint"]
    now = time.time()
    with closing(relay.ledger(ledger, base)) as db:
        assert relay.stage(db, raw, None) == "waiting_review"
        assert relay.stage(db, raw, ticket) == "queued"
        relay.flush(db, remote, {fp: ticket}, lambda: now)
        assert remote.lost
        assert relay.metrics(db)["states"] == {"retry": 1}
        assert not relay.acknowledge(src, db, first)
    with closing(relay.ledger(ledger, base)) as db:
        # Reopen using a fresh TLS connection. Duplicate must recover the same committed result.
        client = relay.Receiver(base, token, tls)
        relay.flush(db, client, {fp: ticket}, lambda: now + 61)
        assert relay.metrics(db)["states"] == {"published": 1}, list(
            map(dict, db.execute("SELECT state,reason FROM jobs"))
        )
        row = client.request("/v1/events")["items"][0]
        assert row["revision"] == 1 and row["starts_at"] is None
        assert row["booking_status"] == "unknown"
        eid = row["id"]
        assert relay.stage(db, raw, ticket) == "published"
        assert len(client.request("/v1/notifications")["items"]) == 1
        print("loopback verified", eid, row["title"], row["revision"])
        # A forged cancellation must never inherit an approved payload's authority.
        forged = dict(ticket["body"], facts=dict(ticket["body"]["facts"], lifecycle="cancelled"))
        hold = client.request("/v1/observations", forged, ticket["proof"])
        assert hold["state"] == "needs_review" and hold["review_task_id"]
        assert client.request("/v1/events/" + eid)["lifecycle"] == "scheduled"
        if directory:
            assert relay.acknowledge(src, db, first)
            return
        # A new ledger has no local tie history. The backend must quarantine
        # equally dated, contradictory evidence even when both reviews are valid.
        other = seal(dict(raw, venue="Conflicting Hall"))
        clash = issue(other, decision(other), secret)
        outcome, ref = relay.confirm(client, clash["body"], clash["proof"])
        assert outcome == "backend_review"
        assert relay.confirm(client, clash["body"], clash["proof"]) == (outcome, ref)
        assert client.request("/v1/events/" + eid) == row
        for n, lifecycle in enumerate(("scheduled", "postponed", "cancelled"), 2):
            updated = seal(
                dict(
                    raw,
                    last_checked_at=f"2026-12-{n + 6:02d}T15:00:00Z",
                    venue="New Hall",
                    event_status=lifecycle,
                    post_url=f"https://www.instagram.com/p/example{n}/",
                    booking_status="sold_out",
                )
            )
            row2 = queued(src, updated)
            assert not relay.acknowledge(src, db, first)
            review = decision(updated)
            review.booking_status = "sold_out"
            fresh = issue(updated, review, secret)
            assert relay.stage(db, updated, fresh) == "queued"
            relay.flush(db, client, {row2["fingerprint"]: fresh})
            assert relay.acknowledge(src, db, row2)
            assert not relay.acknowledge(src, db, row2)
            assert relay.stage(db, raw, ticket) == "stale"
            with pytest.raises(relay.Problem) as stale:
                relay.confirm(client, ticket["body"], ticket["proof"])
            assert stale.value.permanent and stale.value.code == "newer_source_evidence"
            index = client.request("/v1/events")["items"]
            assert len(index) == 1 and index[0]["id"] == eid and index[0]["revision"] == n
            assert index[0]["lifecycle"] == lifecycle and index[0]["booking_status"] == "sold_out"
        assert len(client.request("/v1/events/" + eid + "/revisions")["items"]) == 4
        scan = {
            "accounts_scanned": 1,
            "fetched_count": 3,
            "started_at": datetime.now(UTC).isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "status": "success",
        }
        relay.record_scan(db, scan)
        relay.record_scan(db, scan)
        relay.flush(db, client, {})
        assert relay.metrics(db)["states"] == {"published": 4, "reported": 1}
        with httpx.Client(base_url=base, verify=tls, trust_env=False) as reader:
            result = sample(reader, datetime.now(UTC))
            assert result["state"] == "public_checks_passed", result
        assert token.encode() not in ledger.read_bytes() and secret not in ledger.read_bytes()


async def test_loopback_tls_recovery(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    _, token = await seed_source(
        source_id=relay.SOURCE,
        allowed_hosts=["www.instagram.com"],
        tier=5,
        source_type="api",
        raw_token=secrets.token_hex(20),
    )
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    pem, key = cert(tmp_path)
    app = create_app(settings=settings, db_manager=db_manager)
    server = uvicorn.Server(
        uvicorn.Config(
            app, access_log=False, log_level="warning", ssl_certfile=str(pem), ssl_keyfile=str(key)
        )
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"https://127.0.0.1:{sock.getsockname()[1]}"
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError
                    await asyncio.sleep(0.02)
            await asyncio.to_thread(exercise, tmp_path, base, token, secret.encode(), pem)
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)


async def test_four_milan_activities_are_distinct(
    api_client: httpx.AsyncClient,
    seed_source: SeedSourceFn,
) -> None:
    source, token = await seed_source(
        source_id="formula1-milan-local", tier=1, allowed_hosts=["www.formula1.com"]
    )
    path = Path(__file__).parent / "fixtures" / "milan-flowtracer.json"
    rows = json.loads(path.read_bytes())
    ids = set()
    for row in rows + list(reversed(rows)):
        assert row["key"] == "ft-v2-" + relay.digest(row["payload"])
        assert row["payload"]["source_id"] == source.id
        response = await api_client.post(
            "/v1/observations",
            json=row["payload"],
            headers={"Authorization": "Bearer " + token, "Idempotency-Key": row["key"]},
        )
        assert response.status_code == 202 and response.json()["state"] == "applied"
        ids.add(response.json()["event_id"])
    assert len(ids) == 4
    events = (await api_client.get("/v1/events")).json()["items"]
    assert len(events) == 4 and all(row["revision"] == 1 for row in events)
    assert len([r for r in events if r["venue"] == "Allianz MiCo"]) == 2
    assert all(row["starts_at"] is None and row["booking_url"] is None for row in events)
    feed = (await api_client.get("/v1/events/changes?since_seq=0")).json()
    assert {item["event"]["id"] for item in feed["items"]} == ids
    if export := os.getenv("PADDOCK_MILAN_EXPORT"):
        with Path(export).open("x", encoding="utf-8") as f:
            json.dump({"scope": "isolated_postgresql", "items": events}, f, indent=2)


async def test_milan_ticket_alert_is_not_a_reservation(
    api_client: httpx.AsyncClient, seed_source: SeedSourceFn
) -> None:
    """Replay the 13 Dec review of TicketOne's Milan detail page, never live inventory."""
    _, token = await seed_source(
        source_id="formula1-milan-local",
        tier=1,
        allowed_hosts=["www.formula1.com", "www.ticketone.it"],
    )
    path = Path(__file__).parent / "fixtures" / "milan-flowtracer.json"
    initial = json.loads(path.read_bytes())[0]["payload"]
    assert initial["facts"]["title"] == "F1 The Show"
    url = "https://www.ticketone.it/event/f1-the-show-unipol-dome-milano-santa-giulia-22492839/"
    # The listing said available. All seven visible tariffs on the event page
    # were unavailable. Email alerts do not reserve a seat or prove a permanent sellout.
    evidence: Json = {
        "page": url,
        "local_start": "2027-02-18T20:00:00+01:00",
        "unavailable": 7,
        "available": 0,
        "email_alert": True,
    }
    note = "核验时各票档均不可购。邮件提醒不保留座位。"
    reviewed = dict(
        initial,
        source_url=url,
        observed_at="2026-12-13T10:00:00Z",  # isolated replay clock
        body_sha256=relay.digest(evidence),
        facts=dict(initial["facts"], starts_at=evidence["local_start"], booking_channel=note),
    )
    ids = set()
    for body in (initial, reviewed, reviewed):
        response = await api_client.post(
            "/v1/observations",
            json=body,
            headers={
                "Authorization": "Bearer " + token,
                "Idempotency-Key": "ft-v2-" + relay.digest(body),
            },
        )
        assert response.status_code == 202 and response.json()["state"] == "applied"
        ids.add(response.json()["event_id"])
    (event,) = (await api_client.get("/v1/events")).json()["items"]
    assert ids == {event["id"]} and event["revision"] == 2
    assert relay.timestamp(event["starts_at"]) == relay.timestamp(evidence["local_start"])
    assert event["booking_status"] == "unknown" and event["booking_url"] is None
    assert event["booking_channel"] == note
    assert event["official_announcement_url"] == initial["source_url"]
    assert event["sources"][0]["source_url"] == url


def test_backoff_survives_restart_and_stops_batch(tmp_path: Path) -> None:
    class Limited(relay.Receiver):
        calls = 0

        def request(self, path: str, payload: Json | None = None, proof: str = "") -> Json:
            self.calls += 1
            raise relay.Problem("rate_limited", stop=True, delay=2700)

    remote = Limited("https://test.invalid", secrets.token_hex())
    ledger = tmp_path / "jobs.db"
    with closing(relay.ledger(ledger, remote.origin)) as db:
        for n in (1, 2):
            dt = f"2026-12-01T11:00:0{n}Z"
            relay.record_scan(
                db,
                {
                    "started_at": dt,
                    "finished_at": dt,
                    "accounts_scanned": 1,
                    "fetched_count": 0,
                    "status": "success",
                },
            )
        assert all(
            json.loads(row[0])["status"] == "failed" for row in db.execute("SELECT body FROM jobs")
        )
        relay.flush(db, remote, {}, lambda: 1.0)
        assert remote.calls == 1
    with closing(relay.ledger(ledger, remote.origin)) as db:
        relay.flush(db, remote, {}, lambda: 2700.0)
        assert remote.calls == 1
        relay.flush(db, remote, {}, lambda: 2702.0)
        assert remote.calls == 2


def test_false_healthy_and_missing_events() -> None:
    def serve(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and "authorization" not in request.headers
        if request.url.path == "/health/ready":
            return httpx.Response(
                200,
                json={
                    "status": "ready",
                    "version": "1.2",
                    "database": "ok",
                    "migration_head": "0003",
                },
            )
        if request.url.path == "/v1/scheduler/health":
            return httpx.Response(
                200,
                json={
                    "status": "healthy",
                    "total_runs_24h": 0,
                    "sources": [
                        {
                            "source_id": relay.SOURCE,
                            "enabled": True,
                            "health_status": "healthy",
                            "poll_interval_seconds": 3600,
                            "last_success_at": "2026-12-07T00:00:00Z",
                            "last_run_at": None,
                            "items_discovered_total": 0,
                        }
                    ],
                },
            )
        return httpx.Response(200, json={"items": [], "next_cursor": None})

    with httpx.Client(
        base_url="https://test.invalid", transport=httpx.MockTransport(serve)
    ) as client:
        result = sample(client, datetime(2026, 12, 12, tzinfo=UTC))
    assert result["state"] == "degraded" and result["ios_online_readback"] is None
    assert set(result["alerts"]) == {
        "no_runs_24h",
        "stale:" + relay.SOURCE,
        "no_public_nonrace",
        "no_public_muse",
    }
