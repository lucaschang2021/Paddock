"""A pending HTTP request must not mask the first relay failure."""

import asyncio
from pathlib import Path

import httpx
import pytest

from paddock_service.db import DatabaseManager
from tests.conftest import SeedSourceFn
from tests.test_muse_direct import isolated_service
from tests.test_muse_discover import Harness


async def test_replay_failure_preserves_the_original_error(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    trigger: asyncio.Queue[tuple[int, asyncio.Future[str]]] = asyncio.Queue()

    async def request(h: Harness) -> httpx.Response:
        async with httpx.AsyncClient(
            verify=h.remote.context, trust_env=False, timeout=15
        ) as reader:
            return await reader.post(h.remote.origin + "/test/replay/1")

    with pytest.raises(RuntimeError, match="injected relay failure"):
        async with isolated_service(db_manager, seed_source, tmp_path, trigger=trigger) as (h, _):
            pending = asyncio.create_task(request(h))
            step, _receipt = await asyncio.wait_for(trigger.get(), timeout=10)
            assert step == 1
            raise RuntimeError("injected relay failure")
    response = await pending
    assert response.status_code == 503
    assert response.json() == {"detail": "Replay interrupted"}
