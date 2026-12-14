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
import ssl
import time
from collections.abc import Callable
from pathlib import Path

Receipt = tuple[int, str]
Sender = Callable[[str, bytes, float], Receipt]
HOST = re.compile(r"https://([a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com)/v1/drop")


class DropFailed(Exception):
    pass


def post(host: str, body: bytes, timeout: float) -> Receipt:
    connection = http.client.HTTPSConnection(
        host, timeout=timeout, context=ssl.create_default_context()
    )
    try:
        connection.request("POST", "/v1/drop", body, {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            return response.status, response.getheader("X-Paddock-Received-SHA256") or ""
    finally:
        connection.close()


def dispatch(
    endpoint: str, path: Path, digest: str, until: int, *,
    send: Sender = post, pause: Callable[[float], None] = time.sleep,
) -> dict[str, int | str]:
    match = HOST.fullmatch(endpoint)
    if not match or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise DropFailed("invalid_target_or_digest")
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
            status, received = send(match[1], data, min(remaining, 10.0))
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
    parser.add_argument("packet", type=Path)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--until", type=int, required=True, help="Deadline as UTC Unix seconds")
    args = parser.parse_args()
    try:
        print(json.dumps(dispatch(args.endpoint, args.packet, args.sha256, args.until)))
        return 0
    except (DropFailed, OSError, http.client.HTTPException) as exc:
        print(json.dumps({"error": str(exc) if isinstance(exc, DropFailed) else "network_or_io"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
