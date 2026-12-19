"""Apple sandbox alert transport. The owner handles queueing and all retries.

A 200 acknowledges acceptance by APNs only. Keep a single client per worker
and key, reuse it for successive notifications and close it on key rotation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import ssl
import time
from contextvars import ContextVar
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any, Literal
from uuid import UUID

import httpx
import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_private_key

_SANDBOX = "https://api.sandbox.push.apple.com/3/device/"
_ROTATE_AFTER = 45 * 60
_MAX_BYTES = 4096
_IN_FLIGHT = ContextVar("paddock_apns_io", default=False)
_AUTH_ERRORS = frozenset(
    {
        "BadCertificate",
        "BadCertificateEnvironment",
        "ExpiredProviderToken",
        "Forbidden",
        "InvalidProviderToken",
        "MissingProviderToken",
        "UnrelatedKeyIdInToken",
        "BadEnvironmentKeyIdInToken",
    }
)
_TOPIC_ERRORS = frozenset({"BadTopic", "DeviceTokenNotForTopic", "MissingTopic", "TopicDisallowed"})
_INPUT_ERRORS = frozenset(
    {
        "BadCollapseId",
        "BadExpirationDate",
        "BadMessageId",
        "BadPriority",
        "DuplicateHeaders",
        "InvalidPushType",
        "MissingDeviceToken",
        "PayloadEmpty",
    }
)


@dataclass(frozen=True, slots=True)
class PushResult:
    disposition: Literal["accepted", "retry", "unregistered", "blocked", "invalid"]
    reason: str
    retry_after: int = 0
    # APNs' 410 timestamp is an epoch value in milliseconds. Keep the unit
    # explicit so a re-registration in the same second is not revoked.
    invalidated_at_ms: int | None = None


def _outside_push(record: logging.LogRecord) -> bool:
    # HPACK debug traces contain the entire device path and bearer credentials.
    # Scope suppression to this async context, never silence unrelated requests.
    return not _IN_FLIGHT.get()


def _invalid_constant(_: str) -> None:
    raise ValueError("non-JSON number")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("ambiguous JSON field")
    return result


def _object(data: bytes) -> dict[str, Any]:
    if not data or len(data) > _MAX_BYTES:
        return {}
    try:
        value = json.loads(
            data.decode("utf-8"),
            parse_constant=_invalid_constant,
            object_pairs_hook=_unique_fields,
        )
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _has_alert(data: bytes) -> bool:
    aps = _object(data).get("aps")
    if not isinstance(aps, dict):
        return False
    alert = aps.get("alert")
    if isinstance(alert, str):
        return bool(alert.strip())
    return isinstance(alert, dict) and any(
        isinstance(alert.get(k), str) and alert[k].strip()
        for k in ("title", "body", "loc-key", "title-loc-key")
    )


def _retry_delay(value: str, minimum: int) -> int:
    if re.fullmatch(r"[0-9]{1,9}", value):
        return max(minimum, int(value))
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is not None:
            return max(minimum, int(date.timestamp()) - int(time.time()))
    except (ValueError, OSError, TypeError, OverflowError):
        pass
    return minimum


def _classify(status: int, data: bytes, retry: str) -> PushResult:
    # Only bounded, known diagnostics may reach the queue or caller logs.
    if status == 200 and not data:
        return PushResult("accepted", "Accepted")
    error = _object(data)
    reason = error.get("reason")
    if not isinstance(reason, str):
        reason = ""
    if status == 410 and reason in {"ExpiredToken", "Unregistered"}:
        stamp = error.get("timestamp")
        if type(stamp) is int and 0 < stamp <= int(time.time() * 1000) + 60_000:
            return PushResult("unregistered", reason, invalidated_at_ms=stamp)
        return PushResult("blocked", "InvalidRevocationTimestamp")
    if status == 400:
        if reason == "BadDeviceToken":
            return PushResult("unregistered", reason)
        if reason in _TOPIC_ERRORS:
            return PushResult("blocked", reason)
        if reason == "IdleTimeout":
            return PushResult("retry", reason, _retry_delay(retry, 5))
        if reason in _INPUT_ERRORS:
            return PushResult("invalid", reason)
    if status == 413:
        return PushResult("invalid", "PayloadTooLarge")
    if status == 403 and reason in _AUTH_ERRORS:
        return PushResult("blocked", reason)
    if status in {401, 403, 407}:
        return PushResult("blocked", "AccessDenied")
    if status == 429:
        if reason == "TooManyProviderTokenUpdates":
            return PushResult("retry", reason, _retry_delay(retry, 20 * 60))
        return PushResult("retry", "TooManyRequests", _retry_delay(retry, 60))
    if 500 <= status < 600:
        known = {"InternalServerError", "ServiceUnavailable", "Shutdown"}
        return PushResult(
            "retry",
            reason if reason in known else "ServerError",
            _retry_delay(retry, 15 * 60),
        )
    return PushResult("blocked", "UnexpectedResponse")


def _tls_error(error: BaseException) -> bool:
    # httpx may wrap ssl failures inside httpcore and anyio exceptions.
    current: BaseException | None = error
    for _ in range(10):
        if current is None:
            return False
        if isinstance(current, ssl.SSLError):
            return True
        current = current.__cause__ or current.__context__
    return False


class ApplePushClient:
    """Single-event-loop HTTP/2 client with no redirect or automatic resend path."""

    def __init__(self, team_id: str, key_id: str, private_key: bytes, topic: str) -> None:
        if not all(re.fullmatch(r"[A-Z0-9]{10}", identifier) for identifier in (team_id, key_id)):
            raise ValueError("Invalid Apple team or key identifier")
        if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", topic) or len(topic) > 255:
            raise ValueError("Invalid application topic")
        try:
            key = load_pem_private_key(private_key, password=None)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise ValueError("Invalid APNs signing key") from None
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(
            key.curve, ec.SECP256R1
        ):
            raise ValueError("APNs requires a P-256 signing key")
        self._key = key
        self._team, self._kid, self._topic = team_id, key_id, topic
        self._issued = 0
        self._bearer = ""
        self._closed = False
        # Bypass AsyncClient's INFO-level URL logging. Use only the documented
        # transport interface, with TLS verification and a fixed origin.
        self._transport: httpx.AsyncBaseTransport = httpx.AsyncHTTPTransport(
            http1=False,
            http2=True,
            trust_env=False,
            retries=0,
            limits=httpx.Limits(
                max_connections=4, max_keepalive_connections=4, keepalive_expiry=120
            ),
        )
        for name in ("hpack.hpack", "hpack.table", "httpcore.http2", "httpcore.connection"):
            logging.getLogger(name).addFilter(_outside_push)

    async def aclose(self) -> None:
        self._closed = True
        self._bearer = ""
        await self._transport.aclose()

    def _auth_header(self, now: int) -> str:
        # No await between checking the cache and publishing a new token.
        if not self._bearer or now - self._issued >= _ROTATE_AFTER:
            self._bearer = "bearer " + jwt.encode(
                {"iss": self._team, "iat": now},
                self._key,
                algorithm="ES256",
                headers={"kid": self._kid},
            )
            self._issued = now
        return self._bearer

    async def send(
        self,
        token: str,
        payload: bytes,
        *,
        collapse_id: str,
        expiration: int,
        request_id: str,
    ) -> PushResult:
        """Attempt at most one alert. Retry policy and delivery deduplication belong upstream."""
        now = int(time.time())
        if self._closed or now < self._issued:
            return PushResult("blocked", "ClientClosed" if self._closed else "ClockSkew")
        # Device tokens are variable-length binary values encoded as hex.
        if not re.fullmatch(r"(?:[0-9a-fA-F]{2})+", token):
            return PushResult("invalid", "MalformedDeviceToken")
        if not re.fullmatch(r"[!-~]{1,64}", collapse_id):
            return PushResult("invalid", "BadCollapseId")
        if type(expiration) is not int or expiration != 0 and not now < expiration <= 2**63 - 1:
            return PushResult("invalid", "BadExpirationDate")
        try:
            apns_id = str(UUID(request_id))
        except (ValueError, AttributeError, TypeError):
            return PushResult("invalid", "BadMessageId")
        if len(payload) > _MAX_BYTES:
            return PushResult("invalid", "PayloadTooLarge")
        if not _has_alert(payload):
            return PushResult("invalid", "InvalidAlert")

        guard = _IN_FLIGHT.set(True)
        try:
            request = httpx.Request(
                "POST",
                _SANDBOX + token.lower(),
                content=payload,
                headers={
                    "authorization": self._auth_header(now),
                    "apns-push-type": "alert",
                    "apns-priority": "10",
                    "apns-id": apns_id,
                    "apns-expiration": str(expiration),
                    "apns-collapse-id": collapse_id,
                    "apns-topic": self._topic,
                    "content-type": "application/json",
                    "accept-encoding": "identity",
                },
                extensions={"timeout": httpx.Timeout(10, connect=5, pool=5).as_dict()},
            )
            async with asyncio.timeout(15):
                return await self._exchange(request, apns_id)
        except httpx.InvalidURL:
            return PushResult("invalid", "MalformedDeviceToken")
        except (httpx.LocalProtocolError, httpx.UnsupportedProtocol):
            return PushResult("blocked", "InvalidTransportConfiguration")
        except (PermissionError, httpx.ProxyError, ssl.SSLError):
            return PushResult("blocked", "SecureTransportRequired")
        except (httpx.TransportError, TimeoutError, OSError) as exc:
            if _tls_error(exc):
                return PushResult("blocked", "SecureTransportRequired")
            # Do not expose exception strings containing the URL or automatically
            # retry a write whose receipt may have been lost.
            return PushResult("retry", "TransportFailure", 30)
        except (jwt.PyJWTError, UnsupportedAlgorithm, ValueError):
            return PushResult("blocked", "ProviderError")
        finally:
            _IN_FLIGHT.reset(guard)

    async def _exchange(self, request: httpx.Request, apns_id: str) -> PushResult:
        response = await self._transport.handle_async_request(request)
        try:
            if response.http_version != "HTTP/2":
                return PushResult("blocked", "Http2Required")
            if response.headers.get("apns-id", "").lower() != apns_id:
                return PushResult("blocked", "MismatchedReceipt")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                return PushResult("blocked", "UnexpectedEncoding")
            if response.is_stream_consumed:
                data = response.content
            else:
                chunks = bytearray()
                async for chunk in response.aiter_raw():
                    if len(chunks) + len(chunk) > _MAX_BYTES:
                        return PushResult("blocked", "OversizeReceipt")
                    chunks.extend(chunk)
                data = bytes(chunks)
            if len(data) > _MAX_BYTES:
                return PushResult("blocked", "OversizeReceipt")
            return _classify(response.status_code, data, response.headers.get("retry-after", ""))
        finally:
            await response.aclose()
