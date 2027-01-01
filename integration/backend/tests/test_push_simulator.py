"""Reviewed replay through the real relay, PostgreSQL, push worker and alert encoder.

Only Apple's HTTP transport is substituted. The optional simulator receives the
exact captured bytes. Neither a real device token nor Apple credentials are used.
"""

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text

from paddock_service import push_trial
from paddock_service.apns_transport import ApplePushClient
from paddock_service.db import DatabaseManager
from paddock_service.push_trial import PushTrial
from tests.conftest import SeedSourceFn
from tests.relay_support import queued
from tests.test_muse_booking_replay import inject_update, silverstone
from tests.test_muse_direct import REVIEW, deliver, isolated_service
from tests.test_muse_discover import Harness
from tests.test_muse_public_export import import_export

TOPIC = "app.paddock.ios"
DEVICE = "/v1/push/device"
STEPS = (
    ("scheduled", "open", "event_created", "新 F1 活动"),
    ("postponed", "closed", "event_postponed", "活动已延期"),
    ("cancelled", "closed", "event_cancelled", "活动已取消"),
    ("scheduled", "unknown", "event_created", "新 F1 活动"),
)


def _ms() -> int:
    return time.time_ns() // 1_000_000


class _ReplayCalendar(datetime):
    """Only the calendar day of all-day fixtures changes, never token or job expiry."""

    def date(self) -> date:
        return datetime(2026, 12, 19, 12, tzinfo=UTC).astimezone(self.tzinfo).date()


def test_push_replay_cutoff() -> None:
    # London midnight after the popup. A wall-clock replay must refuse a stale alert.
    now = datetime(2027, 1, 1, tzinfo=UTC)
    job = dict(
        kind="event_created",
        title="Silverstone Museum Pop-Up",
        revision=1,
        display_revision=1,
        current_revision=1,
        decided_by="review",
        expires=now + timedelta(hours=1),
        ends_at=None,
        end_date=date(2026, 12, 31),
        time_zone="Europe/London",
    )
    assert not push_trial._visible(job, now)
    replay = _ReplayCalendar.fromtimestamp(now.timestamp(), UTC)
    assert push_trial._visible(job, replay)
    assert not push_trial._visible({**job, "current_revision": 2}, replay)
    assert not push_trial._visible({**job, "expires": now}, replay)


class AppleSink(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.captured: asyncio.Queue[tuple[int, httpx.Request]] = asyncio.Queue()
        self.closed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.captured.put_nowait((_ms(), request))
        return httpx.Response(
            200,
            headers={"apns-id": request.headers["apns-id"]},
            extensions={"http_version": b"HTTP/2"},
        )

    async def aclose(self) -> None:
        self.closed = True


def _trial(sink: AppleSink, code: str) -> PushTrial:
    pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    # Patch only during construction. The app's other clients must use real loopback TLS.
    with patch.object(httpx, "AsyncHTTPTransport", return_value=sink) as transport:
        sender = ApplePushClient("TESTTEAM01", "TESTKEY001", pem, TOPIC)
        transport.assert_called_once()
        assert transport.call_args.kwargs["http2"] and not transport.call_args.kwargs["http1"]
    return PushTrial(
        sender,
        pairing_digest=hashlib.sha256(code.encode()).hexdigest(),
        sealed_key=Fernet.generate_key(),
        until=int(time.time()) + 3600,
    )


async def _register(client: httpx.AsyncClient, code: str, token: str) -> dict[str, str]:
    auth = {"Authorization": "Bearer " + secrets.token_hex(32)}
    data = {"token": token, "locale": "zh-Hans"}
    paired = {**auth, "X-Paddock-Pairing": code}
    assert (await client.post(DEVICE, json=data)).status_code == 401
    assert (await client.post(DEVICE, json=data, headers=auth)).status_code == 403
    result = await client.post(DEVICE, json=data, headers=paired)
    assert result.status_code == 204 and result.headers["cache-control"] == "no-store"
    assert (await client.post(DEVICE, json=data, headers=auth)).status_code == 204
    other = {**paired, "Authorization": "Bearer " + secrets.token_hex(32)}
    assert (await client.post(DEVICE, json=data, headers=other)).status_code == 403
    return auth


async def _publish(h: Harness, step: int, ids: list[str]) -> tuple[str, int, str, str]:
    if step == 1:
        inbox = h.root / "replay.json"
        # The exact approved public projection retrieved from the isolated reader.
        # No social post, private delivery identity or live service credential.
        reviewed = Path(__file__).parent / "fixtures" / "munich-reviewed-public.json"
        digest = await import_export(reviewed.read_bytes().decode("utf-8"), inbox)
        await asyncio.to_thread(deliver, h, inbox, digest)
    elif step < 4:
        await asyncio.to_thread(inject_update, h, step, "postponed" if step == 2 else "cancelled")
    else:
        raw, ticket = silverstone(h.key)
        queued(h.root / "queue.sqlite", raw, row=2)
        await asyncio.to_thread(h.wait_for_delivery, ticket, 4, rows=2)

    items = (await asyncio.to_thread(h.remote.request, "/v1/events"))["items"]
    if step == 4:
        assert len(items) == 2
        (item,) = (row for row in items if row["id"] != ids[0])
        assert item["title"] == "Silverstone Museum Pop-Up" and item["kind"] == "popup"
        assert item["venue"] == "Christmas at Silverstone, Silverstone Circuit"
    else:
        (item,) = items
        assert not ids or item["id"] == ids[0]
        assert item["title"] == REVIEW["title"] and item["venue"] == REVIEW["venue"]
    state, booking, _, _ = STEPS[step - 1]
    assert item["revision"] == (1 if step == 4 else step) and item["lifecycle"] == state
    assert item["booking_status"] == booking
    assert item["booking_url"] == (REVIEW["booking_url"] if step == 1 else None)
    return item["id"], item["revision"], item["title"], item["venue"]


async def _accepted(
    db: DatabaseManager, step: int, job: str, eid: str, revision: int, kind: str
) -> None:
    # The sink can be observed before the worker commits its response.
    async with asyncio.timeout(3):
        while True:
            async with db.engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text("""
                    SELECT id::text AS id, event_id::text AS eid, revision, kind, status, attempts
                    FROM paddock_push.job
                """)
                    )
                ).all()
            assert len(rows) == step
            (current,) = (row for row in rows if row.id == job)
            assert (current.eid, current.revision, current.kind) == (eid, revision, kind)
            if current.status != "sending":
                assert all(row.status == "accepted" and row.attempts == 1 for row in rows)
                return
            await asyncio.sleep(0.02)


async def _wait_for_apple_permission(udid: str) -> None:
    # Verify the app's own authorization result, independently of any button tap.
    # No request may be injected until this simulator has accepted notifications.
    container = await asyncio.to_thread(
        subprocess.check_output, ["xcrun", "simctl", "get_app_container", udid, TOPIC, "data"],
        stdin=subprocess.DEVNULL, text=True, timeout=20,
    )
    folder = Path(container.strip()) / "tmp"
    assert folder.is_absolute() and folder.is_dir()
    async with asyncio.timeout(24):
        while True:
            assert not (folder / "arrival-PUSH_DENIED").exists(), "Notification permission denied"
            stamp = folder / "arrival-PUSH_AUTHORIZED"
            if stamp.exists() and stamp.read_text("ascii").isdecimal():
                print("PUSH_AUTHORIZATION_CONFIRMED", flush=True)
                return
            await asyncio.sleep(0.1)


async def _push(udid: str, path: Path, payload: bytes) -> None:
    path.write_bytes(payload)
    proc = await asyncio.create_subprocess_exec(
        "xcrun", "simctl", "push", udid, TOPIC, str(path),
        stdin=asyncio.subprocess.DEVNULL,
    )
    try:
        # Under contention the delegate can arrive > 75 s after simctl starts.
        # One bounded command only. Keep the loopback service alive until exit
        # and independently require the delegate and store timestamps in CI.
        assert await asyncio.wait_for(proc.wait(), timeout=150) == 0
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def _local_reader(client: httpx.AsyncClient, ids: list[str]) -> None:
    """Drive the same HTTPS controls as XCTest when no simulator is present."""
    for step in range(1, 5):
        result = await client.post(f"/test/replay/{step}", timeout=350)
        assert result.status_code == 200
        assert result.json() == {"step": step, "id": ids[step - 1]}


async def test_push_simulator(
    db_manager: DatabaseManager,
    seed_source: SeedSourceFn,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    control = os.getenv("PADDOCK_SIMULATOR_CONTROL")
    udid = os.getenv("UDID", "")
    if control:
        assert sys.platform == "darwin" and str(UUID(udid)) == udid.lower()
    calendar = os.getenv("PADDOCK_PUSH_REPLAY_DAY")
    if calendar:
        assert calendar == "2026-12-19"
        monkeypatch.setattr(push_trial, "datetime", _ReplayCalendar)
    print("PUSH_REPLAY_CALENDAR", calendar or "wall_clock", flush=True)
    sink, code, token = AppleSink(), secrets.token_urlsafe(), secrets.token_hex(32)
    trial = _trial(sink, code)
    trigger: asyncio.Queue[tuple[int, asyncio.Future[str]]] = asyncio.Queue()
    ids: list[str] = []
    print("PUSH_REPLAY_ONLY simulated_changes=true apple_http=mock", flush=True)
    async with isolated_service(db_manager, seed_source, tmp_path, trigger=trigger, push=trial) as (
        h,
        root,
    ):
        assert trial.started and trial.worker and not trial.worker.done()
        worker = trial.worker
        assert h.remote.host == "127.0.0.1"
        async with httpx.AsyncClient(
            base_url=h.remote.origin, verify=h.remote.context, trust_env=False
        ) as client:
            auth = await _register(client, code, token)
            async with asyncio.TaskGroup() as tasks:
                if control:
                    (root / "muse-ready").touch()
                else:
                    tasks.create_task(_local_reader(client, ids))
                for step, (_, _, kind, headline) in enumerate(STEPS, 1):
                    requested, receipt = await asyncio.wait_for(
                        trigger.get(), 300 if control else 8
                    )
                    assert requested == step
                    if step == 1 and control:
                        await _wait_for_apple_permission(udid)
                    started = _ms()
                    print("PUSH_START_MS", started, step, flush=True)
                    eid, revision, title, venue = await _publish(h, step, ids)
                    captured, request = await asyncio.wait_for(sink.captured.get(), 12)
                    assert request.method == "POST"
                    expected_url = "https://api.sandbox.push.apple.com/3/device/" + token
                    assert secrets.compare_digest(str(request.url), expected_url)
                    assert request.headers["authorization"].startswith("bearer ")
                    assert request.headers["apns-topic"] == TOPIC
                    assert request.headers["apns-push-type"] == "alert"
                    assert request.headers["apns-collapse-id"] == eid
                    alert = {"title": headline, "body": f"{title} · {venue}"}
                    if step == 1:
                        alert["subtitle"] = "2026-07-31 – 2027-04-04"
                    if step == 4:
                        alert["subtitle"] = "2026-12-11 – 2026-12-31"
                    assert json.loads(request.content) == {
                        "aps": {
                            "alert": alert,
                            "thread-id": eid,
                            "sound": "default",
                        },
                        "event_id": eid,
                        "revision": revision,
                        "kind": kind,
                        "paddock": 1,
                    }
                    await _accepted(
                        db_manager, step, request.headers["apns-id"], eid, revision, kind
                    )
                    assert sink.captured.empty()
                    print("PUSH_CAPTURED_MS", captured, step, eid, flush=True)
                    print("PUSH_REPLAY_TO_MOCK_MS", captured - started, step, kind, flush=True)
                    ids.append(eid)
                    # Arm the UI early for the short-lived background banner.
                    # Foreground checks have a persistent target and should not
                    # spend their UI timeout polling during a slow simctl launch.
                    early = not control or step == 4
                    if early:
                        assert not receipt.done(), f"Replay {step} caller left before acknowledgment"
                        receipt.set_result(eid)
                    if control:
                        launch = _ms()
                        print("PUSH_START_SIMCTL_MS", launch, step, flush=True)
                        await _push(udid, tmp_path / f"revision-{step}.apns", request.content)
                        print("PUSH_SIMCTL_MS", _ms(), step, eid, flush=True)
                        print("SIMCTL_DURATION_MS", _ms() - launch, step, flush=True)
                        if not early:
                            assert not receipt.done(), f"Replay {step} caller left during injection"
                            receipt.set_result(eid)
            if control:
                async with asyncio.timeout(360):
                    while not (root / "muse-done").exists():
                        await asyncio.sleep(0.2)
            assert (await client.delete(DEVICE, headers=auth)).status_code == 204
    assert not trial.started and trial.worker is None and worker.done() and sink.closed
    assert trigger.empty() and sink.captured.empty()
