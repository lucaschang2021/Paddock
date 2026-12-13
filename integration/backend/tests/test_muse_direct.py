"""An independent cloud producer delivers one reviewed public event.

The native reader never posts a trigger. Local runs simulate only the sender,
using a fresh synthetic delivery ID and a different digest.
"""

import asyncio
import hashlib
import json
import os
import secrets
import socket
import ssl
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from paddock_service.schemas import BookingStatus
from scripts import muse_relay as relay
from scripts.muse_drop import listener
from scripts.review_muse import Decision, issue
from tests.conftest import SeedSourceFn
from tests.relay_support import cert, queued, seal
from tests.test_muse_discover import Harness

# Independent check of public fields, separate from the hash of the actual
# wire bytes held by the cloud producer. Never use this dict as an input in CI.
REVIEW = {
    "announcement": "https://f1exhibition.com/munich/",
    "booking_status": "open",
    "booking_url": "https://feverup.com/m/595215/en",
    "city": "Munich",
    "country": "Germany",
    "first_day": "2026-07-31",
    "last_day": "2027-04-04",
    "observed_at": "2026-12-13T14:25:00Z",
    "timezone": "Europe/Berlin",
    "title": "The Formula 1 Exhibition - Munich",
    "venue": "Pineapple Park (former Paketposthalle)",
}


def deliver(harness: Harness, inbox: Path, expected: str) -> None:
    blob = inbox.read_bytes()
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError("receipt digest mismatch")
    event = json.loads(blob)
    if uuid.UUID(event.pop("delivery_id")).version != 4 or event != REVIEW:
        raise ValueError("unreviewed evidence")
    raw = seal(
        dict(
            event_id="evt-exhibition-munich-2026",
            event_name=event["title"],
            event_type="motorsport exhibition",
            source_platform="official",
            source_account="f1exhibition",
            organizer="The Formula 1 Exhibition",
            country=event["country"],
            city=event["city"],
            venue=event["venue"],
            start_datetime=None,
            end_datetime=None,
            timezone=event["timezone"],
            drivers=[],
            booking_status=event["booking_status"],
            booking_url=event["booking_url"],
            confidence="high",
            verification_status="verified",
            event_status="scheduled",
            first_seen_at=event["observed_at"],
            last_checked_at=event["observed_at"],
            post_url=event["announcement"],
            post_published_at=None,
        )
    )
    review = Decision(
        event_id=raw["event_id"],
        post_url=REVIEW["announcement"],
        announcement=REVIEW["announcement"],
        first_day=REVIEW["first_day"],
        last_day=REVIEW["last_day"],
        time_scope="whole_event",
        verified_booking_url=REVIEW["booking_url"],
        availability=BookingStatus.OPEN,
        lifecycle="scheduled",
        fingerprint=relay.digest(raw),
    )
    ticket = issue(raw, review, harness.key)
    queued(harness.root / "queue.sqlite", raw)
    harness.wait_for_delivery(ticket, 1)
    (item,) = harness.remote.request("/v1/events")["items"]
    assert item["revision"] == 1
    assert item["title"] == event["title"] and item["venue"] == event["venue"]
    assert item["booking_status"] == "open" and item["booking_url"] == event["booking_url"]
    assert item["start_date"] == event["first_day"] and item["end_date"] == event["last_day"]
    assert item["sources"][0]["source_id"] == relay.OFFICIAL
    assert item["sources"][0]["source_url"] == event["announcement"]
    print("MUSE_CONFIRMED_MS", time.time_ns() // 1_000_000, item["id"], flush=True)


async def simulate_sender(inbox: Path) -> str:
    payload = json.dumps(dict(REVIEW, delivery_id=str(uuid.uuid4()))).encode()
    expected = hashlib.sha256(payload).hexdigest()
    with listener(inbox, expected) as server:
        worker = asyncio.create_task(asyncio.to_thread(server.serve_forever, 0.05))
        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{server.server_port}",
                trust_env=False,
                headers={"Content-Type": "application/json"},
            ) as client:
                assert (await client.post("/v1/observations", content=payload)).status_code == 400
                assert (await client.post("/v1/drop", content=b"{}")).status_code == 403
                assert not inbox.exists()
                assert (await client.post("/v1/drop", content=payload)).status_code == 202
                first = inbox.stat().st_mtime_ns
                assert (await client.post("/v1/drop", content=payload)).status_code == 200
                assert first == inbox.stat().st_mtime_ns
        finally:
            await asyncio.to_thread(server.shutdown)
            await worker
    return expected


async def test_muse_direct(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    _, token = await seed_source(
        source_id=relay.OFFICIAL,
        allowed_hosts=["f1exhibition.com"],
        tier=2,
        publisher="The Formula 1 Exhibition",
        source_type="api",
        raw_token=secrets.token_hex(24),
    )
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    app = create_app(settings=settings, db_manager=db_manager)
    control = os.environ.get("PADDOCK_SIMULATOR_CONTROL")
    if os.getenv("GITHUB_ACTIONS") and not control:
        raise RuntimeError("CI requires a direct cloud delivery")
    root = Path(control) if control else tmp_path
    inbox = root / "arrival.json"
    pem, key = (root / "radar.crt", root / "radar.key") if control else cert(tmp_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 19443 if control else 0))
        remote = relay.Receiver(
            f"https://127.0.0.1:{sock.getsockname()[1]}",
            token,
            ssl.create_default_context(cafile=str(pem)),
        )
        harness = Harness(tmp_path, remote, secret.encode())
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                access_log=False,
                log_level="warning",
                ssl_certfile=str(pem),
                ssl_keyfile=str(key),
            )
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(15):
                while not server.started:
                    assert not task.done()
                    await asyncio.sleep(0.02)
            await asyncio.to_thread(harness.watch, pem)
            assert not (await asyncio.to_thread(remote.request, "/v1/events"))["items"]
            if control:
                expected = os.environ["PADDOCK_EXPECTED_DIGEST"]
                (root / "muse-ready").touch()
                async with asyncio.timeout(850):
                    while not inbox.is_file():
                        await asyncio.sleep(0.1)
            else:
                expected = await simulate_sender(inbox)
            await asyncio.to_thread(deliver, harness, inbox, expected)
            if control:
                async with asyncio.timeout(240):
                    while not (root / "muse-done").exists():
                        await asyncio.sleep(0.2)
        finally:
            if harness.worker and harness.worker.poll() is None:
                harness.worker.terminate()
                await asyncio.to_thread(harness.worker.wait, timeout=10)
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)
