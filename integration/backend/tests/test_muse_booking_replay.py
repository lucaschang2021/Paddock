"""Test-only replay of reviewed public facts. No external inbox or social request.

The first revision uses verified facts and a new local delivery ID.
All subsequent lifecycle changes are deliberately artificial.
"""

import asyncio
import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import Literal

from paddock_service.db import DatabaseManager
from scripts.muse_intake import Approval, PublicFacts, admit
from tests.conftest import SeedSourceFn
from tests.relay_support import queued
from tests.test_muse_direct import REVIEW, deliver, isolated_service, simulate_sender
from tests.test_muse_discover import Harness


def inject_update(
    harness: Harness, revision: int, lifecycle: Literal["postponed", "cancelled"]
) -> None:
    facts = dict(
        REVIEW,
        booking_url=None,
        booking_status="closed",
        observed_at=f"2026-12-13T14:2{revision + 4}:00Z",
    )
    body = json.dumps(dict(facts, delivery_id=str(uuid.uuid4()))).encode()
    approval = Approval(
        event_id="evt-exhibition-munich-2026",
        event_type="motorsport exhibition",
        account="f1exhibition",
        organizer="The Formula 1 Exhibition",
        lifecycle=lifecycle,
        sha256=hashlib.sha256(body).hexdigest(),
        facts=PublicFacts.model_validate(facts),
    )
    raw, ticket = admit(body, approval, harness.key)
    queued(harness.root / "queue.sqlite", raw)
    harness.wait_for_delivery(ticket, revision)


async def test_muse_booking_replay(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    control = os.getenv("PADDOCK_SIMULATOR_CONTROL")
    if control and os.getenv("PADDOCK_REPLAY_ONLY") != "1":
        raise RuntimeError("Explicit local replay selection required")
    trigger: asyncio.Queue[int] = asyncio.Queue()
    async with isolated_service(db_manager, seed_source, tmp_path, trigger=trigger) as (h, root):
        if control:
            (root / "muse-ready").touch()
        eid = None
        print("REVIEWED_REPLAY_ONLY simulated_sender=true simulated_changes=true", flush=True)
        for n, state in enumerate(("scheduled", "postponed", "cancelled"), 1):
            if control:
                assert await asyncio.wait_for(trigger.get(), timeout=300) == n
            print("REPLAY_START_MS", time.time_ns() // 1_000_000, n, flush=True)
            if n == 1:
                inbox = tmp_path / "replay.json"
                digest = await simulate_sender(inbox)
                await asyncio.to_thread(deliver, h, inbox, digest)
            else:
                await asyncio.to_thread(inject_update, h, n, "postponed" if n == 2 else "cancelled")
            (item,) = (await asyncio.to_thread(h.remote.request, "/v1/events"))["items"]
            eid = eid or item["id"]
            assert item["id"] == eid and item["revision"] == n
            assert item["lifecycle"] == state
            assert item["booking_status"] == ("open" if n == 1 else "closed")
            assert item["booking_url"] == (REVIEW["booking_url"] if n == 1 else None)
            print("REPLAY_CONFIRMED_MS", time.time_ns() // 1_000_000, n, eid, flush=True)
        history = await asyncio.to_thread(h.remote.request, f"/v1/events/{eid}/revisions")
        assert len(history["items"]) == 3
        if control:
            async with asyncio.timeout(150):
                while not (root / "muse-done").exists():
                    await asyncio.sleep(0.2)
