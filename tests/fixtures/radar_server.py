"""Loopback HTTPS fixture for the Paddock iOS simulator's real HTTP client."""

import argparse
import json
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


EVENT_ID = "82966a76-4601-4ebb-b95c-32aeebdb601a"


class RadarHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            self.send_json({"ready": True})
            return
        if path in ("/booking/watch-party", "/source/watch-party"):
            page = b"<!doctype html><title>Paddock test fixture</title><p>Synthetic watch party fixture</p>"
            self.respond(200, "text/html; charset=utf-8", page)
            if path == "/booking/watch-party" and self.server.booking_receipt:
                self.server.booking_receipt.write_text(path, encoding="utf-8")
            return
        if path.startswith(("/replay/", "/klcc/")):
            # Keep the social producer's private attribution metadata out of this repo.
            # KLCC cites the public event page. Woking is an exact first-party replay.
            prefix, name = (("/klcc", "klcc.json") if path.startswith("/klcc/")
                            else ("/replay", "muse-readback.json"))
            page = json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))
            event, = page["items"]
            if path == prefix + "/v1/events":
                self.send_json(page)
            elif path == prefix + "/v1/events/" + event["id"]:
                self.send_json(event)
            else:
                self.send_error(404)
            return
        cancelled = path.startswith("/revised/")
        completed = path.startswith("/completed/")
        if cancelled:
            path = path.removeprefix("/revised")
        elif completed:
            path = path.removeprefix("/completed")
        detail = path == "/v1/events/" + EVENT_ID
        native = path == "/v1/ios/drop-events"
        if not native and not detail and path != "/v1/events":
            self.send_error(404)
            return

        origin = f"https://localhost:{self.server.server_port}"
        event = {
            "id": EVENT_ID,
            "revision": 3 if cancelled else (2 if detail else 1),
            "kind": "watch_party",
            "lifecycle": "cancelled" if cancelled else ("completed" if completed else "scheduled"),
            "title": "测试围场观赛夜",
            "location": "模拟器测试会场",
            "summary": "详情核验完成，观赛入口已更新。" if detail else "列表中的测试观赛活动。",
            "start_date": "2025-10-03" if completed else "2099-10-03",
            "end_date": "2025-10-04" if completed else "2099-10-04",
            "time_zone": "Asia/Shanghai",
            "accent_hex": "E44C2F",
            "booking_at": "2025-09-01T09:00:00Z" if completed else "2099-09-01T09:00:00Z",
            "booking_channel": origin + "/booking/watch-party",
            "sources": [{"source_id": "simulator-fixture", "source_url": origin + "/source/watch-party",
                         "observed_at": "2026-12-02T12:00:00Z" if detail else "2026-12-01T12:00:00Z"}],
        }
        if native:
            self.send_json([{"id": EVENT_ID, "title": event["title"], "revision": event["revision"],
                             "category": "watchParty", "location": event["location"], "bookingChannel": event["booking_channel"],
                             "posterURL": "", "accentHex": event["accent_hex"], "summary": event["summary"],
                             "coverTitle": event["title"], "edition": "TEST FIXTURE", "timeZoneID": event["time_zone"]}])
        else:
            self.send_json(event if detail else {"items": [event], "next_cursor": None})

    def send_json(self, document):
        self.respond(200, "application/json; charset=utf-8", json.dumps(document, ensure_ascii=False).encode())

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--port", type=int, default=18443)
    parser.add_argument("--booking-receipt", type=Path)
    args = parser.parse_args()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(args.cert, args.key)
    with ThreadingHTTPServer(("127.0.0.1", args.port), RadarHandler) as server:
        server.booking_receipt = args.booking_receipt
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.serve_forever()
