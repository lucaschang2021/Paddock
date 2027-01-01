"""Loopback-only HTTPS edition of the public signed-source batch.
The three API rows are captured public projections, not social posts. No scheduling,
database, outbound network, API credentials or simulator enrollment.
"""

import json
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ITEMS = json.loads(Path(__file__).with_name("reader-replay.json").read_text(encoding="utf8"))[
    "items"
]
assert [e["id"] for e in ITEMS] == [
    "4fe16460-38eb-85ed-a6e4-0293e082fd3e",
    "6c646648-1312-8028-a66e-449172cdd43d",
    "90ae0b87-455d-4d0b-9bfa-391b5707c75a",
]
assert [e["booking_url"] for e in ITEMS] == [
    "https://www.universe.com/events/w50-live-tickets-SRLPTM",
    None,
    None,
]
assert all(e["revision"] == 1 and e["lifecycle"] == "scheduled" for e in ITEMS)


def clock():
    return time.time_ns() // 1_000_000


class Replay:
    """One isolated log per server. Only the test process can inject revisions."""

    def __init__(self):
        self.change = threading.Condition()
        self.attached = threading.Event()
        self.committed = 0
        self.evidence = set()
        self.current = {}
        self.log = []
        self.floor = 0
        self.generation = 0
        self.publish(ITEMS[-1])

    def publish(self, *events):
        with self.change:
            for event in events:
                key = event["id"]
                if key in self.current and event["revision"] <= self.current[key]["revision"]:
                    continue
                self.current[key] = dict(event)
                self.log.append(key)
            self.change.notify_all()
            return len(self.log)

    def disconnect(self):
        # End existing sockets even if no new event arrives. Later subscribers
        # see only the current head, never a replay of the missing hints.
        with self.change:
            self.generation += 1
            self.change.notify_all()

    def changes(self, since, limit):
        with self.change:
            head = len(self.log)
            if not self.floor <= since <= head:
                return None
            end = min(head, since + limit)
            # Match the API: page raw sequences, collapse repeated IDs within
            # the window and project the latest committed event for each ID.
            latest = {self.log[i]: i + 1 for i in range(since, end)}
            items = [
                {"seq": seq, "event": self.current[key]}
                for key, seq in sorted(latest.items(), key=lambda pair: pair[1])
            ]
            if since == 1 and end == 3:
                self.evidence.add("batch")
            return {
                "items": items,
                "next_seq": end,
                "has_more": end < head,
                "head_seq": head,
                "removed_event_ids": [],
            }


class Reader(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def reply(self, obj, code=200, **headers):
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers.items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(data)

    def stream(self):
        state = self.server.replay
        with state.change:
            generation = state.generation
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        last = 0
        try:
            for _ in range(65):
                with state.change:
                    if generation != state.generation:
                        return
                    head = len(state.log)
                line = f"data: {head}" if head != last else ": keepalive"
                self.wfile.write((line + "\n\n").encode("ascii"))
                self.wfile.flush()
                with state.change:
                    state.attached.set()
                    if head != last:
                        state.evidence.add("sse" + str(head))
                        print("RADAR_HINT", head, clock(), flush=True)
                    last = head
                    state.change.wait_for(
                        lambda last=last: last != len(state.log) or state.generation != generation,
                        timeout=3,
                    )
        except OSError:
            pass

    def do_POST(self):
        state = self.server.replay
        if self.path != "/test/publish" or self.headers.get("Content-Length", "0") != "0":
            return self.reply({}, 404)
        if not state.attached.wait(25):
            return self.reply({}, 503)
        with state.change:
            if not state.committed:
                state.committed = clock()
                state.publish(ITEMS[1], ITEMS[0])
                print("RADAR_COMMIT", state.committed, flush=True)
            result = {"committed": state.committed, "seq": 3}
        self.reply(result)

    def do_GET(self):
        url = urlsplit(self.path)
        state = self.server.replay
        if url.path == "/health/ready":
            return self.reply({"ready": True})
        if url.path == "/v1/live/events":
            return self.stream()
        if url.path == "/v1/events/changes":
            params = parse_qs(url.query, keep_blank_values=True)
            try:
                since = int(params.get("since_seq", ["0"])[0])
                limit = int(params.get("limit", ["50"])[0])
            except ValueError:
                return self.reply({}, 400)
            if since < 0 or not 1 <= limit <= 100:
                return self.reply({}, 400)
            result = state.changes(since, limit)
            if result is None:
                return self.reply({"code": "invalid_change_cursor"}, 409)
            return self.reply(result)
        with state.change:
            if url.path == "/test/evidence":
                result = sorted(state.evidence)
            elif url.path == "/v1/events":
                head = len(state.log)
                state.evidence.add("index" + str(head))
                result = {"items": list(reversed(state.current.values())), "next_cursor": None}
            else:
                key = url.path.removeprefix("/v1/events/")
                result = state.current.get(key)
                if result:
                    state.evidence.add("detail-" + key)
        if url.path == "/v1/events":
            return self.reply(result, **{"X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": head})
        if result is None:
            return self.reply({}, 404)
        self.reply(result)


class ReaderServer(ThreadingHTTPServer):
    def __init__(self, port=0):
        self.replay = Replay()
        super().__init__(("127.0.0.1", port), Reader)


if __name__ == "__main__":
    with ReaderServer(19443) as server:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*sys.argv[1:3])
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.serve_forever()
