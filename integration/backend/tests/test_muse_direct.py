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
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
import uvicorn
from fastapi import HTTPException
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from scripts import muse_relay as relay
from scripts.muse_drop import listener
from scripts.muse_intake import Approval, PublicFacts, admit
from tests.conftest import SeedSourceFn
from tests.relay_support import cert, queued
from tests.test_muse_discover import Harness

if TYPE_CHECKING:
    from paddock_service.push_trial import PushTrial

# Independent check of public fields, separate from the hash of the actual
# wire bytes held by the cloud producer. The direct CI test must receive the
# original packet. Only explicitly named replays can synthesize a sender.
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
    approval = Approval(
        event_id="evt-exhibition-munich-2026",
        event_type="motorsport exhibition",
        account="f1exhibition",
        organizer="The Formula 1 Exhibition",
        lifecycle="scheduled",
        sha256=expected,
        facts=PublicFacts.model_validate(REVIEW),
    )
    raw, ticket = admit(inbox.read_bytes(), approval, harness.key)
    event = REVIEW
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


async def simulate_sender(inbox: Path, *, fields: dict[str, str] | None = None) -> str:
    reviewed = REVIEW if fields is None else fields
    payload = json.dumps(dict(reviewed, delivery_id=str(uuid.uuid4()))).encode()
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
                response = await client.post("/v1/drop", content=payload)
                assert response.status_code == 202
                assert response.headers["X-Paddock-Received-SHA256"] == expected
                first = inbox.stat().st_mtime_ns
                response = await client.post("/v1/drop", content=payload)
                assert response.status_code == 200
                assert response.headers["X-Paddock-Received-SHA256"] == expected
                assert first == inbox.stat().st_mtime_ns
        finally:
            await asyncio.to_thread(server.shutdown)
            await worker
    return expected


@asynccontextmanager
async def isolated_service(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path,
    *, trigger: asyncio.Queue[tuple[int, asyncio.Future[str]]] | None = None,
    first_list: asyncio.Event | None = None,
    hint_read: asyncio.Event | None = None,
    push: "PushTrial | None" = None,
) -> AsyncIterator[tuple[Harness, Path]]:
    _, token = await seed_source(
        source_id=relay.OFFICIAL,
        allowed_hosts=(
            ["f1exhibition.com", "www.silverstone.co.uk"] if trigger is not None
            else ["f1exhibition.com"]
        ),
        tier=2,
        publisher="Reviewed test sources" if trigger is not None else "The Formula 1 Exhibition",
        source_type="api",
        raw_token=secrets.token_hex(24),
    )
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        live_hints=True,
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    app = create_app(settings=settings, db_manager=db_manager, push=push)
    if first_list is not None:
        # Synchronize the isolated import with a normal list read. This adds no
        # trigger route to the reader, nor any writes to the production API.
        from fastapi import Request, Response
        from starlette.middleware.base import RequestResponseEndpoint

        @app.middleware("http")
        async def observe(request: Request, call_next: RequestResponseEndpoint) -> Response:
            if request.url.path in ("/v1/live/events", "/v1/events", "/v1/events/changes"):
                print("NATIVE_GET_MS", time.time_ns() // 1_000_000, request.url.path, flush=True)
            response = await call_next(request)
            if (request.url.path == "/v1/events" and request.headers.get("X-Paddock-Refresh") == "stream"):
                print("STREAM_INDEX_MS", time.time_ns() // 1_000_000, response.status_code, flush=True)
            if (request.method == "GET" and request.url.path == "/v1/events"
                    and response.status_code == 200):
                first_list.set()
            if (hint_read is not None and request.method == "GET"
                    and request.url.path == "/v1/events/changes" and response.status_code == 200
                    and request.headers.get("X-Paddock-Refresh") == "stream"):
                print("NATIVE_STREAM_READ_MS", time.time_ns() // 1_000_000, flush=True)
                hint_read.set()
            return response

    pending: set[asyncio.Future[str]] = set()
    if trigger is not None:
        # Opt-in fault injection, only on the disposable loopback test service.
        # Decline exactly one update *before* it reaches the app. The sender
        # must retain the original idempotency key across the real retry delay.
        inject = os.getenv("PADDOCK_REPLAY_RETRY") == "503"
        armed = False
        rejected: tuple[str, float] | None = None
        recovered = False
        if inject:
            from fastapi import Request, Response
            from starlette.middleware.base import RequestResponseEndpoint

            @app.middleware("http")
            async def outage(request: Request, call_next: RequestResponseEndpoint) -> Response:
                nonlocal rejected, recovered
                if (armed and not recovered and request.method == "POST"
                        and request.url.path == "/v1/observations"):
                    key = request.headers.get("Idempotency-Key", "")
                    assert key.startswith("muse-v2-")
                    if not rejected:
                        rejected = key, time.monotonic()
                        print("RELAY_SYNTHETIC_503_MS", time.time_ns() // 1_000_000, flush=True)
                        return Response(status_code=503)
                    assert secrets.compare_digest(rejected[0], key)
                    elapsed = time.monotonic() - rejected[1]
                    # One bounded retry on a reviewed event without Retry-After.
                    # It must respect the new floor and beat a normal 15 s poll.
                    assert 4.99 <= elapsed < 15.0, elapsed
                    recovered = True
                    print("RELAY_SAME_KEY_RETRY_MS", round(elapsed * 1000), flush=True)
                return await call_next(request)

        @app.post("/test/replay/{revision}")
        async def requested(revision: int) -> dict[str, int | str]:
            nonlocal armed
            if revision not in (1, 2, 3, 4):
                raise ValueError("invalid test revision")
            if inject and revision == 2:
                armed = True
            receipt: asyncio.Future[str] = asyncio.get_running_loop().create_future()
            pending.add(receipt)
            try:
                trigger.put_nowait((revision, receipt))
                # Cover the relay's bounded automatic recovery plus simulator startup.
                event_id = await asyncio.wait_for(receipt, timeout=330 if control or inject else 48)
                if not event_id:
                    raise HTTPException(status_code=503, detail="Replay interrupted")
                if inject and revision == 2:
                    assert recovered and rejected is not None
                return {"step": revision, "id": event_id}
            finally:
                pending.discard(receipt)

    control = os.environ.get("PADDOCK_SIMULATOR_CONTROL")
    root = Path(control) if control else tmp_path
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
                timeout_graceful_shutdown=3,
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
            if first_list is not None:
                first_list.clear()  # Exclude the harness's own readiness read.
            yield harness, root
        finally:
            # Unblock active UI requests before shutdown. Otherwise uvicorn waits
            # on our own abandoned receipt and its timeout hides the actual error.
            for receipt in pending:
                if not receipt.done():
                    receipt.set_result("")
            if harness.worker and harness.worker.poll() is None:
                harness.worker.terminate()
                await asyncio.to_thread(harness.worker.wait, timeout=10)
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)


async def test_muse_direct(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    control = os.environ.get("PADDOCK_SIMULATOR_CONTROL")
    if os.getenv("GITHUB_ACTIONS") and not control:
        raise RuntimeError("CI requires a direct cloud delivery")
    async with isolated_service(db_manager, seed_source, tmp_path) as (harness, root):
        inbox = root / "arrival.json"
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
