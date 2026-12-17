"""Isolated, attachment-only intake. No cloud receipt, synthetic sender or UI POST."""

import asyncio
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

import pytest

from paddock_service.db import DatabaseManager
from tests.conftest import SeedSourceFn
from tests.test_muse_direct import deliver, isolated_service
from tests.test_muse_public_export import public_facts


async def test_muse_attachment(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    control = os.getenv("PADDOCK_SIMULATOR_CONTROL")
    public = os.environ.get("PADDOCK_PUBLIC_EXPORT", "")
    if not public and not control and not os.getenv("GITHUB_ACTIONS"):
        pytest.skip("requires an independently reviewed public attachment")
    fields = public_facts(public)
    if os.getenv("GITHUB_ACTIONS") and not control:
        raise RuntimeError("attachment test requires native verification")
    print("ATTACHMENT_VALIDATED_MS", time.time_ns() // 1_000_000, flush=True)
    first_list = asyncio.Event()
    hint_read = asyncio.Event()
    async with isolated_service(
        db_manager, seed_source, tmp_path, first_list=first_list, hint_read=hint_read
    ) as (harness, root):
        assert not first_list.is_set() and not (root / "arrival.json").exists()
        if control:
            (root / "muse-ready").touch()
        else:
            assert not (await asyncio.to_thread(harness.remote.request, "/v1/events"))["items"]
        await asyncio.wait_for(first_list.wait(), timeout=180)
        if control:
            # Allow the empty list to render. Do not change the app's poll interval.
            await asyncio.sleep(4)
        # The native export intentionally has no delivery_id. Wrap it once inside
        # the test host for the intake schema. It is NOT a receipt from Muse.
        body = json.dumps(dict(fields, delivery_id=str(uuid.uuid4()))).encode()
        inbox = root / "verified-attachment.json"
        with inbox.open("xb") as local:
            local.write(body)
        print("ATTACHMENT_IMPORT_MS", time.time_ns() // 1_000_000, flush=True)
        await asyncio.to_thread(deliver, harness, inbox, hashlib.sha256(body).hexdigest())
        if control:
            await asyncio.wait_for(hint_read.wait(), timeout=35)
            async with asyncio.timeout(210):
                while not (root / "muse-done").exists():
                    await asyncio.sleep(0.2)
