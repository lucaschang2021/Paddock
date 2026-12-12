"""Run the five staging checks on a loopback-only, disposable PostgreSQL replay."""

from __future__ import annotations

import asyncio
import os
import socket
import sys

import httpx
import uvicorn
from sqlalchemy.engine import make_url

from acquirers import (
    DEFAULT_CAPTURES_PATH,
    DEFAULT_REGISTRY_PATH,
    load_and_verify_non_race_captures,
    provision_non_race_sources,
    submit_observations_to_api,
)
from alembic import command
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from tests.conftest import get_test_database_url, make_alembic_config


async def replay(url: str) -> int:
    db = DatabaseManager(url)
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            base = f"http://127.0.0.1:{sock.getsockname()[1]}"
            app = create_app(
                settings=Settings(database_url=url, environment="test", log_level="WARNING"),
                db_manager=db,
            )
            server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(10):
                    while not server.started:
                        if task.done():
                            await task
                            raise RuntimeError("Loopback startup failed")
                        await asyncio.sleep(0.03)
                observations = load_and_verify_non_race_captures(DEFAULT_CAPTURES_PATH)
                async with db.session_factory() as session:
                    tokens = await provision_non_race_sources(session, DEFAULT_REGISTRY_PATH)
                async with httpx.AsyncClient(base_url=base, trust_env=False) as client:
                    receipts = await submit_observations_to_api(client, observations, tokens)
                if any(r.state != "applied" or not r.event_id for r in receipts):
                    raise RuntimeError("Incomplete replay, inspect the local review queue")
                distinct = len({r.event_id for r in receipts})
                print(f"{len(receipts)} observations, {distinct} public events", flush=True)
                if (len(receipts), distinct) != (8, 7):
                    raise RuntimeError("Unexpected resolution of the retained Sprint 002 captures")
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q",
                    "--tb=short", "tests/test_ios_staging_e2e.py",
                    env={**os.environ, "PADDOCK_STAGING_BASE_URL": base},
                )
                return await proc.wait()
            finally:
                server.should_exit = True
                await asyncio.wait_for(task, timeout=10)
    finally:
        await db.dispose()


def main() -> int:
    url = get_test_database_url()
    target = make_url(url)
    if target.host != "127.0.0.1" or target.database != "paddock_staging_test":
        raise RuntimeError("Use the disposable 127.0.0.1/paddock_staging_test database only")
    command.upgrade(make_alembic_config(url), "head")
    return asyncio.run(replay(url))


if __name__ == "__main__":
    raise SystemExit(main())
