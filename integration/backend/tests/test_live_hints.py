import asyncio

import pytest
from starlette.types import Message

from paddock_service.live_hints import EventHints, LiveStream


async def test_two_subscribers_reconnect_and_coalesce() -> None:
    values = iter([0, 2, 7, 7])
    reads = 0

    async def read() -> int:
        nonlocal reads
        reads += 1
        return next(values)

    hub = EventHints(read)
    first, slow = hub.stream(), hub.stream()
    async with asyncio.timeout(4):
        assert await anext(first) == await anext(slow) == b": connected\n\n"
        assert await anext(first) == b": keepalive\n\n"
        assert reads == 1
        for expected in (2, 7):
            for _ in range(20):
                hub.signal()
            assert await anext(first) == f"data: {expected}\n\n".encode()
        assert await anext(slow) == b"data: 7\n\n"
        await first.aclose()
        assert hub.worker is not None
        await slow.aclose()
        assert not hub.slots and hub.worker is None
        resumed = hub.stream()
        assert await anext(resumed) == b": connected\n\n"
        assert await anext(resumed) == b"data: 7\n\n"
        await resumed.aclose()
        assert reads == 4


async def test_storage_error_disconnects_without_sending_success() -> None:
    async def error() -> int:
        raise RuntimeError("private")

    hub = EventHints(error)
    assert [line async for line in hub.stream()] == [b": connected\n\n"]
    assert not hub.slots and hub.worker is None


@pytest.mark.parametrize("stage", ["http.response.start", "http.response.body"])
async def test_slow_stream_reserves_a_slot_until_disconnect(stage: str) -> None:
    async def read() -> int:
        return 3

    hub = EventHints(read, limit=1)
    waiting = asyncio.Event()
    never = asyncio.Event()
    scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
    events: list[Message] = []

    async def receive() -> Message:
        await never.wait()
        return {"type": "http.disconnect"}

    async def stalled(message: Message) -> None:
        if message["type"] == stage:
            waiting.set()
            await never.wait()

    async def record(message: Message) -> None:
        events.append(message)

    for _ in range(2):
        task = asyncio.create_task(LiveStream(hub)(scope, receive, stalled))
        try:
            async with asyncio.timeout(3):
                await waiting.wait()
                waiting.clear()
                assert hub.connections == 1
                events.clear()
                await LiveStream(hub)(scope, receive, record)
                assert events[0]["status"] == 503
                assert dict(events[0]["headers"])[b"retry-after"] == b"30"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert not hub.connections and not hub.slots and not hub.worker


async def test_full_subscriber_group_needs_one_read_per_commit_burst() -> None:
    reads = 0

    async def read() -> int:
        nonlocal reads
        reads += 1
        return reads

    hub = EventHints(read)
    subscribers = [hub.stream() for _ in range(hub.limit)]
    try:
        async with asyncio.timeout(5):
            await asyncio.gather(*(anext(stream) for stream in subscribers))
            initial = await asyncio.gather(*(anext(stream) for stream in subscribers))
            assert set(initial) == {b"data: 1\n\n"}
            for _ in range(100):
                hub.signal()
            batch = await asyncio.gather(*(anext(stream) for stream in subscribers))
            assert set(batch) == {b"data: 2\n\n"} and reads == 2
    finally:
        await asyncio.gather(*(stream.aclose() for stream in subscribers))
    assert not hub.slots and hub.worker is None
