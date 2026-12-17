import asyncio

from paddock_service.live_hints import EventHints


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
