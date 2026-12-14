"""Single reviewed HTTPS delivery via an isolated loopback listener.

Only the exact, precommitted byte sequence can enter the inbox. No application,
database, producer credentials, URL fetching, shell or file reads on this port.
"""

import argparse
import hashlib
import hmac
import os
import re
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import TCPServer


def listener(inbox: Path, expected: str, port: int = 0) -> HTTPServer:
    if not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("a pre-approved digest is required")

    class Receiver(BaseHTTPRequestHandler):
        def setup(self) -> None:
            self.request.settimeout(5)
            super().setup()

        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            sizes = self.headers.get_all("Content-Length") or []
            if (
                self.path != "/v1/drop"
                or self.headers.get_content_type() != "application/json"
                or "Transfer-Encoding" in self.headers
                or len(sizes) != 1
                or not re.fullmatch(r"[1-9][0-9]{0,3}", sizes[0])
                or int(sizes[0]) > 4096
            ):
                self.reply(400)
                return
            size = int(sizes[0])
            data = self.rfile.read(size)
            if len(data) != size or not hmac.compare_digest(
                hashlib.sha256(data).hexdigest(), expected
            ):
                self.reply(403)
                return
            with tempfile.NamedTemporaryFile(dir=inbox.parent, delete=False) as temp:
                temp.write(data)
                temp.flush()
                os.fsync(temp.fileno())
            # HTTPServer is serial. Only this process owns this private inbox.
            if inbox.exists():
                os.unlink(temp.name)
                # A duplicate must match the bytes still in the isolated inbox.
                with inbox.open("rb") as stored:
                    identical = hmac.compare_digest(data, stored.read(4097))
                self.reply(200 if identical else 409)
                return
            os.replace(temp.name, inbox)
            print("MUSE_ARRIVAL_MS", time.time_ns() // 1_000_000, flush=True)
            self.reply(202)

        def reply(self, code: int) -> None:
            self.send_response(code)
            if code in (200, 202):
                self.send_header("X-Paddock-Received-SHA256", expected)
            self.send_header("Content-Length", "0")
            self.end_headers()

    class LoopbackServer(HTTPServer):
        def server_bind(self) -> None:
            # No hostname resolution needed for a fixed loopback-only port.
            TCPServer.server_bind(self)
            self.server_name = "localhost"
            self.server_port = self.server_address[1]

    return LoopbackServer(("127.0.0.1", port), Receiver)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inbox", type=Path)
    parser.add_argument("digest")
    args = parser.parse_args()
    if args.inbox.exists():
        raise SystemExit("fresh inbox required")
    with listener(args.inbox, args.digest, 19444) as service:
        service.timeout = 1
        until = time.monotonic() + 900
        print("READY", flush=True)
        while time.monotonic() < until:
            service.handle_request()
            if args.inbox.exists():
                until = min(until, time.monotonic() + 45)


if __name__ == "__main__":
    main()
