"""Run with python3 -B -m unittest discover -s integration/radar -v."""

import json
import threading
import unittest
from http.client import HTTPConnection

from reader import ITEMS, ReaderServer


class ReaderRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.server = ReaderServer()
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.state = self.server.replay
        self.addCleanup(self.state.disconnect)

    def request(self, path, status=200, method="GET"):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, path)
            with conn.getresponse() as response:
                self.assertEqual(response.status, status, path)
                return json.load(response), response.headers
        finally:
            conn.close()

    def stream(self, head):
        conn = HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        conn.request("GET", "/v1/live/events", headers={"Accept": "text/event-stream"})
        response = conn.getresponse()
        self.addCleanup(response.close)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Content-Type"), "text/event-stream")
        self.hint(response, head)
        return response

    def hint(self, response, head):
        self.assertEqual(response.readline(), f"data: {head}\n".encode())
        self.assertEqual(response.readline(), b"\n")

    def test_existing_simulator_batch_and_evidence(self):
        self.assertEqual(self.request("/v1/events")[0]["items"], ITEMS[-1:])
        stream = self.stream(1)
        result, _ = self.request("/test/publish", method="POST")
        self.assertEqual(result["seq"], 3)
        self.assertEqual(self.request("/test/publish", method="POST")[0], result)
        self.hint(stream, 3)
        feed, _ = self.request("/v1/events/changes?since_seq=1")
        self.assertEqual([row["event"] for row in feed["items"]], [ITEMS[1], ITEMS[0]])
        self.assertEqual(self.request("/v1/events")[0]["items"], ITEMS)
        key = ITEMS[0]["id"]
        self.assertEqual(self.request("/v1/events/" + key)[0], ITEMS[0])
        expected = {"index1", "index3", "sse3", "batch", "detail-" + key}
        self.assertLessEqual(expected, set(self.request("/test/evidence")[0]))

    def test_socket_eof_missed_batch_restart_and_new_revision(self):
        first, headers = self.request("/v1/events")
        cursor = int(headers["X-Paddock-Base-Seq"])
        stream = self.stream(cursor)
        (event,) = first["items"]
        self.assertEqual(self.state.publish(event), cursor)
        sale = dict(
            event, revision=2, booking_status="open", booking_url="https://tickets.invalid/a"
        )
        self.state.publish(sale)
        self.hint(stream, 2)
        # Process dies before committing the delta. A real socket EOF precedes
        # both lost changes. Only the saved REST checkpoint can resume the read.
        self.state.disconnect()
        self.assertEqual(stream.read(), b"")
        moved = dict(
            event, revision=3, lifecycle="postponed", booking_status="closed", booking_url=None
        )
        cancelled = dict(moved, revision=4, lifecycle="cancelled")
        self.assertEqual(self.state.publish(moved, cancelled, sale, cancelled), 4)
        reconnected = self.stream(4)
        seen = {}
        for expected in (3, 4):
            feed, _ = self.request(f"/v1/events/changes?since_seq={cursor}&limit=2")
            self.assertEqual(
                (feed["next_seq"], feed["head_seq"], feed["has_more"]), (expected, 4, expected < 4)
            )
            (change,) = feed["items"]
            self.assertEqual(change, {"seq": expected, "event": cancelled})
            row = change["event"]
            seen[(row["id"], row["revision"])] = row
            cursor = feed["next_seq"]
        self.assertEqual(list(seen.values()), [cancelled])
        self.assertEqual(self.request(f"/v1/events/changes?since_seq={cursor}")[0]["items"], [])
        self.assertEqual(self.request("/v1/events")[0]["items"], [cancelled])
        # An old notice carries only the identity. The detail must now be cancelled.
        self.assertEqual(self.request("/v1/events/" + sale["id"])[0], cancelled)
        correction = dict(cancelled, revision=5, summary="Synthetic cancellation correction")
        self.state.publish(correction)
        self.hint(reconnected, 5)
        page, _ = self.request(f"/v1/events/changes?since_seq={cursor}")
        self.assertEqual(page["items"], [{"seq": 5, "event": correction}])

    def test_expired_cursor_rebase_and_next_change(self):
        base = ITEMS[-1]
        self.state.publish(dict(base, revision=2, lifecycle="postponed"))
        self.state.floor = 2
        for query, status in [
            ("since_seq=1", 409),
            ("since_seq=99", 409),
            ("since_seq=bad", 400),
            ("limit=0", 400),
        ]:
            self.request("/v1/events/changes?" + query, status)
        _, headers = self.request("/v1/events")
        self.assertEqual(headers["X-Paddock-Base-Seq"], "2")
        self.state.publish(
            dict(base, revision=3, lifecycle="cancelled", booking_status="closed", booking_url=None)
        )
        delta, _ = self.request("/v1/events/changes?since_seq=2")
        self.assertEqual(delta["items"][0]["event"]["lifecycle"], "cancelled")
        self.assertEqual(delta["next_seq"], 3)


if __name__ == "__main__":
    unittest.main()
