"""An empty commit signal for test writers and their sandbox reader.

No database objects or event data live on this channel. Database snapshots
remain authoritative during disconnects, missed notifications and restarts.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

import asyncpg
from sqlalchemy import text
from sqlalchemy.engine import URL, Connection

_CHANNEL = "paddock_sandbox_changed_v1"
_LOG = logging.getLogger(__name__)


def isolated(url: URL) -> bool:
    return (
        url.drivername == "postgresql+asyncpg"
        and url.host in ("127.0.0.1", "::1", "localhost")
        and not url.query
        and (url.database or "").endswith("_test")
    )


def notification_inserted(_mapper: Any, connection: Connection, _row: Any) -> None:
    # PostgreSQL merges repeats in a single transaction and discards a rollback.
    # Do not make any SQL calls for normal, remote or non-test databases.
    if isolated(connection.engine.url):
        connection.execute(text("SELECT pg_notify(:channel, '')"), {"channel": _CHANNEL})


class TrialWakeup:
    """One connection per test server, independent of the pool used for event reads."""

    def __init__(self, url: URL, wake: Callable[[], None], until: int) -> None:
        if not isolated(url):
            raise ValueError("trial listener requires a disposable loopback database")
        self.url = url
        self.wake = wake
        self.until = until
        self.connected = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    def _notice(self, _connection: Any, _pid: int, channel: str, message: str) -> None:
        if channel == _CHANNEL and not message and time.time() < self.until:
            self.wake()

    async def _run(self) -> None:
        delay = 0.5
        while time.time() < self.until:
            conn = None
            try:
                # Use the already-validated local database host, user and port only.
                conn = await asyncpg.connect(
                    **self.url.translate_connect_args(username="user"),
                    ssl=False, timeout=4, command_timeout=4,
                )
                lost = asyncio.Event()
                conn.add_termination_listener(lambda _, signal=lost: signal.set())
                await conn.add_listener(_CHANNEL, self._notice)
                self.connected.set()
                self.wake()  # Drain commits from before LISTEN took effect.
                delay = 0.5
                while (remaining := self.until - time.time()) > 0:
                    try:
                        await asyncio.wait_for(lost.wait(), timeout=min(30, remaining))
                        break
                    except TimeoutError:
                        if time.time() < self.until:
                            await conn.fetchval("SELECT 1")
            except Exception:
                _LOG.warning("trial_listener_disconnected")
            finally:
                self.connected.clear()
                if conn is not None and not conn.is_closed():
                    try:
                        await conn.close(timeout=2)
                    except Exception:
                        conn.terminate()
            await asyncio.sleep(max(0, min(delay, self.until - time.time())))
            delay = min(delay * 2, 15)
