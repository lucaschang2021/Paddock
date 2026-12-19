"""Foreground invalidations only. Existing list/change reads own event data and cursors."""

import asyncio
import time
from collections.abc import AsyncGenerator, Awaitable, Callable

from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import Receive, Scope, Send

from paddock_service.models import EventNotificationModel


async def committed_sequence(session: AsyncSession) -> int:
    return int(await session.scalar(select(func.max(EventNotificationModel.seq))) or 0)


class EventHints:
    """One reader per service process, no database connection per subscriber."""

    def __init__(self, read: Callable[[], Awaitable[int]], *, limit: int = 256) -> None:
        self.read = read
        self.limit = limit
        self.connections = 0
        self.on_emit: Callable[[int], None] | None = None
        self.slots: set[asyncio.Queue[int | None]] = set()
        self.dirty = asyncio.Event()
        self.worker: asyncio.Task[None] | None = None

    def signal(self) -> None:
        self.dirty.set()

    async def _watch(self) -> None:
        try:
            while self.slots:
                self.dirty.clear()
                async with asyncio.timeout(5):
                    value = await self.read()
                for slot in self.slots:
                    # A slow phone needs only the latest hint. The durable changes
                    # feed still contains every revision not yet acknowledged.
                    if slot.full():
                        slot.get_nowait()
                    slot.put_nowait(value)
                await asyncio.sleep(0.25)
                try:
                    await asyncio.wait_for(self.dirty.wait(), 12)
                except TimeoutError:
                    pass  # Catch commits from a different worker.
        except Exception:
            # Do not leak exception details to public clients.
            for slot in self.slots:
                if slot.full():
                    slot.get_nowait()
                slot.put_nowait(None)

    async def stream(self) -> AsyncGenerator[bytes, None]:
        slot: asyncio.Queue[int | None] = asyncio.Queue(maxsize=1)
        self.slots.add(slot)
        if not self.worker or self.worker.done():
            self.worker = asyncio.create_task(self._watch())
        self.signal()
        seen = 0
        try:
            yield b": connected\n\n"
            while True:
                value = await slot.get()
                if value is None:
                    return
                if value > seen:
                    seen = value
                    if self.on_emit is not None:
                        self.on_emit(value)
                    yield f"data: {value}\n\n".encode("ascii")
                else:
                    yield b": keepalive\n\n"
        finally:
            self.slots.discard(slot)
            if not self.slots and self.worker:
                worker, self.worker = self.worker, None
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)


class LiveStream(StreamingResponse):
    """Reserve capacity before writing headers, including slow or aborted handshakes."""

    def __init__(self, hub: EventHints) -> None:
        self.hub = hub
        self.stream_body = hub.stream()
        super().__init__(
            self.stream_body, media_type="text/event-stream",
            headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # No await between the limit check and reservation on this event loop.
        if self.hub.connections >= self.hub.limit:
            await Response(status_code=503, headers={"Retry-After": "30"})(scope, receive, send)
            return
        self.hub.connections += 1
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.hub.connections -= 1
            await self.stream_body.aclose()


def install_hints(app: FastAPI) -> EventHints:
    async def latest() -> int:
        async with app.state.db_manager.session_factory() as session:
            return await committed_sequence(session)

    hub = EventHints(latest)
    if app.state.settings.environment == "test":
        hub.on_emit = lambda n: print("LIVE_EMIT_MS", time.time_ns() // 1_000_000, n, flush=True)

    @app.get("/v1/live/events", include_in_schema=False)
    async def live() -> Response:
        return LiveStream(hub)

    return hub
