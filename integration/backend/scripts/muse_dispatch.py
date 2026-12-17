"""One approved drop from the isolated Muse directory. No cookies, tokens or queue writes.

A successful return means inbox receipt only. Publication is confirmed separately
by muse_relay. Never use this helper to send a social queue or a production event.
"""

import argparse
import hashlib
import hmac
import http.client
import json
import re
import secrets
import socket
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from typing import Any

Receipt = tuple[int, str]
Sender = Callable[[str, bytes, float], Receipt]
HOST = re.compile(r"https://([a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com)/v1/drop")


class DropFailed(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str,
        headers: Message, newurl: str,
    ) -> urllib.request.Request | None:
        return None


def _exchange(request: urllib.request.Request, timeout: float) -> tuple[int, Message]:
    # Respect the runtime's managed HTTPS gateway. Never fall back to a direct
    # connection on denial. No cookies, application credentials or redirects.
    opener = urllib.request.build_opener(
        NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context())
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            return int(response.status), response.headers
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 403:
            # A marker assists diagnosis only. Never echo an error body or trust
            # an intermediary header as a receipt or permission to retry.
            marked = exc.headers is not None and exc.headers.get("X-Paddock-Inbox") == "v1"
            raise DropFailed(
                "rejected_403_inbox_marker" if marked else "rejected_403_origin_unknown"
            ) from exc
        return exc.code, Message()
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.gaierror):
            raise DropFailed("dns_unavailable") from exc
        if isinstance(exc.reason, (ssl.SSLError, TimeoutError, ConnectionError)):
            raise exc.reason from exc
        raise DropFailed("gateway_error") from exc


def probe(endpoint: str, timeout: float) -> None:
    """Check routing, not POST permission. No packet, digest, cookies or receipt."""
    if not HOST.fullmatch(endpoint) or not 0 < timeout <= 180:
        raise DropFailed("invalid_target_or_timeout")
    nonce = secrets.token_hex(16)
    request = urllib.request.Request(
        endpoint, method="HEAD", headers={"X-Paddock-Probe": nonce, "Cache-Control": "no-store"},
    )
    try:
        status, headers = _exchange(request, timeout)
    except DropFailed as exc:
        raise DropFailed("probe_" + str(exc)) from exc
    except ssl.SSLError as exc:
        raise DropFailed("probe_tls_error") from exc
    if 500 <= status < 600:
        raise ConnectionError("temporary probe failure")
    if status != 204:
        raise DropFailed(f"probe_rejected_{status}")
    if (headers.get("X-Paddock-Inbox") != "v1"
            or headers.get("X-Paddock-Probe") != nonce
            or headers.get("X-Paddock-Received-SHA256") is not None):
        raise DropFailed("probe_marker_mismatch")


def post(host: str, body: bytes, timeout: float) -> Receipt:
    endpoint = f"https://{host}/v1/drop"
    deadline = time.monotonic() + timeout
    probe(endpoint, min(10.0, timeout))
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    request = urllib.request.Request(
        endpoint, data=body, method="POST", headers={"Content-Type": "application/json"},
    )
    status, headers = _exchange(request, remaining)
    return status, headers.get("X-Paddock-Received-SHA256", "")


def dispatch(
    endpoint: str, path: Path, digest: str, until: int, *,
    send: Sender = post, pause: Callable[[float], None] = time.sleep,
    timeout_seconds: float = 10.0,
) -> dict[str, int | str]:
    match = HOST.fullmatch(endpoint)
    if not match or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise DropFailed("invalid_target_or_digest")
    if not 0 < timeout_seconds <= 180:
        raise DropFailed("invalid_timeout")
    if not 0 < until - time.time() <= 900:
        raise DropFailed("invalid_window")
    if path.is_symlink() or not path.is_file():
        raise DropFailed("invalid_packet")
    with path.open("rb") as source:
        data = source.read(4097)
    if not 0 < len(data) <= 4096 or not hmac.compare_digest(
        hashlib.sha256(data).hexdigest(), digest
    ):
        raise DropFailed("unapproved_bytes")
    started = time.time_ns() // 1_000_000
    for attempt in range(1, 4):
        remaining = until - time.time()
        if remaining <= 0:
            raise DropFailed("expired")
        try:
            status, received = send(match[1], data, min(remaining, timeout_seconds))
        except ssl.SSLError as exc:
            raise DropFailed("tls_error") from exc
        except (TimeoutError, ConnectionError, http.client.IncompleteRead):
            pass
        else:
            if status in (200, 202):
                if not hmac.compare_digest(received.encode(), digest.encode()):
                    raise DropFailed("missing_or_wrong_receipt")
                return {
                    "state": "received_only",
                    "http_status": status, "attempts": attempt,
                    "start_ms": started, "received_ms": time.time_ns() // 1_000_000,
                }
            if not 500 <= status < 600:
                raise DropFailed(f"rejected_{status}")
        if attempt < 3 and until - time.time() > 5:
            pause(5)
        else:
            break
    raise DropFailed("retry_limit_or_deadline")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, nargs="?")
    parser.add_argument("--probe-only", action="store_true", help="Zero-payload route check")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--sha256")
    parser.add_argument("--until", type=int, required=True, help="Deadline as UTC Unix seconds")
    parser.add_argument(
        "--timeout-seconds", type=float, default=120.0,
        help="Allow time for a one-time transfer decision, bounded by --until.",
    )
    args = parser.parse_args()
    try:
        if args.probe_only:
            if args.packet or args.sha256 or not 0 < args.until - time.time() <= 900:
                raise DropFailed("invalid_probe_arguments")
            probe(args.endpoint, min(10, args.until - time.time()))
            print(json.dumps({"state": "route_only", "http_status": 204}))
            return 0
        if not args.packet or not args.sha256:
            raise DropFailed("missing_packet_or_digest")
        receipt = dispatch(
            args.endpoint, args.packet, args.sha256, args.until,
            timeout_seconds=args.timeout_seconds,
        )
        print(json.dumps(receipt))
        return 0
    except (DropFailed, OSError, http.client.HTTPException) as exc:
        error = str(exc) if isinstance(exc, DropFailed) else "network_or_io"
        print(json.dumps({"error": error}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
