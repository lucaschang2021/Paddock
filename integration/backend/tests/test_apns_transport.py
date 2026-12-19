"""Offline Apple sandbox transport tests with throwaway signing material."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import ssl
import time
from collections.abc import AsyncIterator, Callable
from email.utils import formatdate
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpcore
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import DataReceived, RequestReceived, StreamEnded

from paddock_service import apns_transport as apns
from paddock_service.apns_transport import ApplePushClient, PushResult

_TEAM = "TESTTEAM01"
_KID = "TESTKEY001"
_TOPIC = "app.paddock.ios"
_DEVICE = "beef0123" * 9
_REQUEST = str(uuid4())
_ALERT = b'{"aps":{"alert":{"title":"Paddock","body":"Booking now open"}}}'


def _pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _response(
    code: int = 200,
    data: bytes = b"",
    *,
    receipt: str = _REQUEST,
    retry: str = "",
    version: bytes = b"HTTP/2",
) -> httpx.Response:
    headers = {"apns-id": receipt, "retry-after": retry}
    return httpx.Response(
        code,
        content=data,
        headers=headers,
        extensions={"http_version": version},
    )


class _Sandbox:
    def __init__(self) -> None:
        self.sent: list[httpx.Request] = []
        self.response: Callable[[httpx.Request], httpx.Response] = lambda req: _response(
            receipt=req.headers["apns-id"]
        )

    def receive(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        return self.response(request)

    def transport(self, **kwargs: Any) -> httpx.MockTransport:
        assert kwargs["http1"] is False and kwargs["http2"] is True
        assert kwargs["trust_env"] is False and kwargs["retries"] == 0
        assert kwargs.get("verify", True) is True
        return httpx.MockTransport(self.receive)


@pytest.fixture
def sandbox(monkeypatch: pytest.MonkeyPatch) -> _Sandbox:
    stub = _Sandbox()
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", stub.transport)
    return stub


@pytest.fixture
async def client(
    sandbox: _Sandbox,
    signing_key: ec.EllipticCurvePrivateKey,
) -> AsyncIterator[ApplePushClient]:
    instance = ApplePushClient(_TEAM, _KID, _pem(signing_key), _TOPIC)
    try:
        yield instance
    finally:
        await instance.aclose()


async def _send(client: ApplePushClient, **values: Any) -> PushResult:
    options: dict[str, Any] = {
        "token": _DEVICE,
        "payload": _ALERT,
        "expiration": 0,
        "request_id": _REQUEST,
        "collapse_id": "event-1:revision-2",
    }
    return await client.send(**(options | values))


async def test_sandbox_alert_and_cached_signature(
    sandbox: _Sandbox,
    client: ApplePushClient,
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = int(time.time()) - 3600
    monkeypatch.setattr(apns, "time", SimpleNamespace(time=lambda: now))
    expiry = now + 120
    assert await _send(client, token=_DEVICE.upper(), expiration=expiry) == PushResult(
        "accepted", "Accepted"
    )
    request = sandbox.sent[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.sandbox.push.apple.com/3/device/" + _DEVICE
    assert request.content == _ALERT
    assert request.headers["apns-topic"] == _TOPIC
    assert request.headers["apns-priority"] == "10"
    assert request.headers["apns-push-type"] == "alert"
    assert request.headers["apns-id"] == _REQUEST
    assert request.headers["apns-expiration"] == str(expiry)
    assert request.headers["apns-collapse-id"] == "event-1:revision-2"
    assert request.extensions["timeout"]["read"] == 10
    bearer = request.headers["authorization"]
    assert bearer.startswith("bearer ")
    encoded = bearer.split(" ")[1]
    assert jwt.get_unverified_header(encoded)["kid"] == _KID
    claims = jwt.decode(encoded, signing_key.public_key(), algorithms=["ES256"])
    assert claims == {"iss": _TEAM, "iat": now}

    now += 44 * 60
    results = await asyncio.gather(*[_send(client, request_id=str(uuid4())) for _ in range(8)])
    assert all(item.disposition == "accepted" for item in results)
    assert all(req.headers["authorization"] == bearer for req in sandbox.sent)
    now += 60
    await _send(client)
    assert sandbox.sent[-1].headers["authorization"] != bearer
    now -= 60
    assert await _send(client) == PushResult("blocked", "ClockSkew")
    assert len(sandbox.sent) == 10
    await client.aclose()
    assert await _send(client) == PushResult("blocked", "ClientClosed")
    assert len(sandbox.sent) == 10


@pytest.mark.parametrize(
    ("status", "reason", "disposition", "delay"),
    [
        (400, "BadDeviceToken", "unregistered", 0),
        (400, "DeviceTokenNotForTopic", "blocked", 0),
        (400, "BadTopic", "blocked", 0),
        (400, "TopicDisallowed", "blocked", 0),
        (400, "IdleTimeout", "retry", 5),
        (400, "PayloadEmpty", "invalid", 0),
        (403, "ExpiredProviderToken", "blocked", 0),
        (403, "Forbidden", "blocked", 0),
        (403, "InvalidProviderToken", "blocked", 0),
        (410, "Unregistered", "unregistered", 0),
        (410, "ExpiredToken", "unregistered", 0),
        (413, "PayloadTooLarge", "invalid", 0),
        (429, "TooManyRequests", "retry", 60),
        (429, "TooManyProviderTokenUpdates", "retry", 1200),
        (500, "InternalServerError", "retry", 900),
        (503, "Shutdown", "retry", 900),
        (503, "ServiceUnavailable", "retry", 900),
    ],
)
async def test_apns_dispositions(
    sandbox: _Sandbox,
    client: ApplePushClient,
    status: int,
    reason: str,
    disposition: str,
    delay: int,
) -> None:
    data = json.dumps({"reason": reason, "timestamp": 1_710_000_000_001}).encode()
    sandbox.response = lambda _: _response(status, data, retry="1")
    result = await _send(client)
    assert result.disposition == disposition and result.reason == reason
    assert result.retry_after == delay
    assert result.invalidated_at_ms == (1_710_000_000_001 if status == 410 else None)
    assert len(sandbox.sent) == 1


@pytest.mark.parametrize(
    "response",
    [
        _response(200, b'{"reason":"Unregistered"}'),
        _response(200, receipt=str(uuid4())),
        _response(200, version=b"HTTP/1.1"),
        _response(200, b"X" * 4097),
        _response(201),
        _response(301),
        _response(307),
        _response(401),
        _response(403, _DEVICE.encode()),
        _response(407),
        _response(410, b'{"reason":"Unregistered"}'),
        _response(410, b'{"reason":"Unregistered","timestamp":true}'),
        _response(410, b'{"reason":"Unregistered","timestamp":9999999999999}'),
        _response(410, b'{"reason":"Unregistered","reason":"x","timestamp":1000}'),
        _response(410, b'{"reason":{}}'),
        _response(410, b"invalid"),
        _response(410, b'{"reason":"BadDeviceToken","timestamp":1000}'),
        _response(410, b'{"reason":"Unregistered","timestamp":1000}', receipt=str(uuid4())),
    ],
)
async def test_wrong_or_ambiguous_receipt_never_accepted_or_revoked(
    client: ApplePushClient,
    sandbox: _Sandbox,
    response: httpx.Response,
) -> None:
    sandbox.response = lambda _: response
    result = await _send(client)
    assert result.disposition == "blocked" and result.invalidated_at_ms is None
    assert _DEVICE not in repr(result)
    assert len(sandbox.sent) == 1


@pytest.mark.parametrize(
    "inputs",
    [
        {"token": "abc"},
        {"token": ""},
        {"token": "/../../"},
        {"token": "ab?token=bad"},
        {"token": "ab\ncd"},
        {"expiration": -1},
        {"expiration": True},
        {"expiration": 1},
        {"request_id": "x"},
        {"collapse_id": "a" * 65},
        {"collapse_id": "\r\nabc"},
        {"payload": b""},
        {"payload": b"{bad json"},
        {"payload": b"[]"},
        {"payload": b'{"aps":{"content-available":1}}'},
        {"payload": b'{"aps":{"alert":{}}}'},
        {"payload": b'{"aps":{"alert":"x"},"key":NaN}'},
        {"payload": b'{"aps":{"alert":"x"},"aps":{}}'},
        {"payload": _ALERT.ljust(4097)},
        {"payload": b"\xff"},
    ],
)
async def test_invalid_input_stays_off_wire(
    sandbox: _Sandbox,
    client: ApplePushClient,
    inputs: dict[str, Any],
) -> None:
    result = await _send(client, **inputs)
    assert result.disposition == "invalid"
    assert not sandbox.sent


async def test_byte_boundaries(client: ApplePushClient, sandbox: _Sandbox) -> None:
    assert (await _send(client, token="00" * 65_536)).disposition == "invalid"
    assert not sandbox.sent
    result = await _send(
        client,
        token="a0" * 40,
        collapse_id="x" * 64,
        payload=b'{"aps":{"alert":"Hello"}}'.ljust(4096),
    )
    assert result == PushResult("accepted", "Accepted")
    assert len(sandbox.sent) == 1


async def test_retry_after_delta_and_date(
    client: ApplePushClient,
    sandbox: _Sandbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = int(time.time())
    monkeypatch.setattr(apns, "time", SimpleNamespace(time=lambda: now))

    def unavailable(_: httpx.Request, retry: str) -> httpx.Response:
        return _response(503, retry=retry)

    for raw, delay in [("932", 932), (formatdate(now + 2400, usegmt=True), 2400), ("bad", 900)]:
        sandbox.response = functools.partial(unavailable, retry=raw)
        assert (await _send(client)).retry_after == delay
    assert len(sandbox.sent) == 3


@pytest.mark.parametrize(
    "failure",
    [
        PermissionError("denied"),
        httpx.ProxyError("denied"),
        httpx.LocalProtocolError("invalid"),
        httpx.UnsupportedProtocol("invalid"),
    ],
)
async def test_explicit_denial_or_transport_misconfiguration_stops(
    client: ApplePushClient,
    sandbox: _Sandbox,
    failure: Exception,
) -> None:
    def deny(request: httpx.Request) -> httpx.Response:
        raise failure

    sandbox.response = deny
    assert (await _send(client)).disposition == "blocked"
    assert len(sandbox.sent) == 1


async def test_errors_do_not_expose_tokens_or_cause_blind_retries(
    sandbox: _Sandbox,
    client: ApplePushClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    def tls_denied(request: httpx.Request) -> httpx.Response:
        for name in ("httpcore.http2", "hpack.hpack", "hpack.table"):
            logging.getLogger(name).debug("%s %s", request.url, request.headers["authorization"])
        raise httpx.ConnectError(str(request.url)) from ssl.SSLCertVerificationError("denied")

    sandbox.response = tls_denied
    assert await _send(client) == PushResult("blocked", "SecureTransportRequired")
    logging.getLogger("hpack.hpack").debug("other task")
    assert "other task" in caplog.text
    assert _DEVICE not in caplog.text
    assert sandbox.sent[0].headers["authorization"] not in caplog.text

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"failed at {request.url}")

    sandbox.response = timeout
    assert await _send(client) == PushResult("retry", "TransportFailure", 30)

    def cancel(request: httpx.Request) -> httpx.Response:
        raise asyncio.CancelledError

    sandbox.response = cancel
    with pytest.raises(asyncio.CancelledError):
        await _send(client)
    assert len(sandbox.sent) == 3


class _SplitStream(httpx.AsyncByteStream):
    def __init__(self, size: int) -> None:
        self.closed = False
        self.size = size

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'{"reason":'
        yield b'"TooManyRequests"}' + b" " * self.size

    async def aclose(self) -> None:
        self.closed = True


async def test_bound_and_close_stream(client: ApplePushClient, sandbox: _Sandbox) -> None:
    def receipt(_: httpx.Request, stream: _SplitStream) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"apns-id": _REQUEST},
            stream=stream,
            extensions={"http_version": b"HTTP/2"},
        )

    for size, expected in [(0, "retry"), (4096, "blocked")]:
        stream = _SplitStream(size)
        sandbox.response = functools.partial(receipt, stream=stream)
        assert (await _send(client)).disposition == expected
        assert stream.closed


async def test_real_http2_framing_on_memory_only_wire(
    signing_key: ec.EllipticCurvePrivateKey,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Run HTTPX, HTTP Core, HPACK and HTTP/2. Replace only the network backend."""
    caplog.set_level(logging.DEBUG)
    frames: list[bytes] = []
    calls: list[dict[bytes, bytes]] = []
    received = bytearray()
    peer = H2Connection(config=H2Configuration(client_side=False))
    peer.initiate_connection()

    class Wire(httpcore.AsyncMockStream):
        async def start_tls(
            self,
            ssl_context: ssl.SSLContext,
            server_hostname: str | None = None,
            timeout: float | None = None,
        ) -> httpcore.AsyncNetworkStream:
            assert server_hostname == "api.sandbox.push.apple.com"
            assert ssl_context.check_hostname and ssl_context.verify_mode == ssl.CERT_REQUIRED
            return self

        async def write(self, buffer: bytes, timeout: float | None = None) -> None:
            for event in peer.receive_data(buffer):
                if isinstance(event, RequestReceived):
                    calls.append({bytes(k): bytes(v) for k, v in event.headers})
                elif isinstance(event, DataReceived):
                    received.extend(event.data)
                elif isinstance(event, StreamEnded):
                    peer.send_headers(
                        event.stream_id,
                        [(b":status", b"200"), (b"apns-id", calls[-1][b"apns-id"])],
                        end_stream=True,
                    )
            if outgoing := peer.data_to_send():
                frames.append(outgoing)

    class Offline(httpcore.AsyncNetworkBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            *args: Any,
            **kwargs: Any,
        ) -> httpcore.AsyncNetworkStream:
            assert (host, port) == ("api.sandbox.push.apple.com", 443)
            return Wire(frames, http2=True)

    pool = functools.partial(httpcore.AsyncConnectionPool, network_backend=Offline())
    monkeypatch.setattr(httpcore, "AsyncConnectionPool", pool)
    client = ApplePushClient(_TEAM, _KID, _pem(signing_key), _TOPIC)
    try:
        for _ in range(2):
            assert (await _send(client, request_id=str(uuid4()))).disposition == "accepted"
    finally:
        await client.aclose()
    assert received == _ALERT * 2
    assert len(calls) == 2 and calls[0][b"apns-id"] != calls[1][b"apns-id"]
    assert calls[0][b":path"] == b"/3/device/" + _DEVICE.encode()
    assert _DEVICE not in caplog.text
    assert calls[0][b"authorization"].decode() not in caplog.text


def test_reject_wrong_identity_topic_and_signing_key(
    signing_key: ec.EllipticCurvePrivateKey,
    sandbox: _Sandbox,
) -> None:
    secret = b"private-material-not-for-logs"
    for team, key, topic, material in [
        ("short", _KID, _TOPIC, _pem(signing_key)),
        (_TEAM, "short", _TOPIC, _pem(signing_key)),
        (_TEAM, _KID, "app.name\nx", _pem(signing_key)),
        (_TEAM, _KID, _TOPIC, secret),
        (_TEAM, _KID, _TOPIC, _pem(ec.generate_private_key(ec.SECP384R1()))),
    ]:
        with pytest.raises(ValueError) as exc:
            ApplePushClient(team, key, material, topic)
        assert secret.decode() not in str(exc.value)
    assert not sandbox.sent
