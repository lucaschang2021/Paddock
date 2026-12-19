"""Real TLS and PostgreSQL. Local event revisions are explicit test injections."""

import asyncio
import time
from pathlib import Path

import httpx

from paddock_service.db import DatabaseManager
from tests.conftest import SeedSourceFn
from tests.test_muse_booking_replay import inject_update
from tests.test_muse_direct import deliver, isolated_service, simulate_sender


async def test_stream_and_offline_recovery(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    async with isolated_service(db_manager, seed_source, tmp_path) as (h, root):
        async with httpx.AsyncClient(
            base_url=h.remote.origin, verify=h.remote.context, trust_env=False, timeout=20
        ) as reader:
            url = "/v1/live/events"
            index = await reader.get("/v1/events")
            assert index.status_code == 200
            assert index.headers["x-paddock-live"] == "events-v1"
            assert index.headers["x-paddock-base-seq"] == "0"
            cached = await reader.get("/v1/events", headers={"If-None-Match": index.headers["etag"]})
            assert cached.status_code == 304 and cached.headers["x-paddock-live"] == "events-v1"
            assert "x-paddock-base-seq" not in cached.headers
            filtered = await reader.get("/v1/events", params={"has_booking": "false"})
            assert filtered.status_code == 200 and "x-paddock-base-seq" not in filtered.headers
            async with reader.stream("GET", url) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                lines = response.aiter_lines()
                assert await anext(lines) == ": connected"
                inbox = root / "arrival.json"
                digest = await simulate_sender(inbox)
                start = time.monotonic()
                await asyncio.to_thread(deliver, h, inbox, digest)
                marker = await anext(line async for line in lines if line.startswith("data: "))
                seq = int(marker[6:])
                print("LIVE_FIRST_MS", round((time.monotonic() - start) * 1000))
                assert seq > 0
            first = await reader.get("/v1/events")
            assert first.headers["x-paddock-base-seq"] == str(seq)
            items = first.json()["items"]
            assert len(items) == 1
            await asyncio.to_thread(inject_update, h, 2, "postponed")
            await asyncio.to_thread(inject_update, h, 3, "cancelled")
            async with reader.stream("GET", url) as resumed:
                lines = resumed.aiter_lines()
                marker = await anext(line async for line in lines if line.startswith("data: "))
                assert int(marker[6:]) > seq
            changes = (await reader.get("/v1/events/changes", params={"since_seq": seq})).json()
            latest = changes["items"][-1]["event"]
            assert latest["id"] == items[0]["id"] and latest["revision"] == 3
            assert latest["lifecycle"] == "cancelled" and latest["booking_url"] is None
