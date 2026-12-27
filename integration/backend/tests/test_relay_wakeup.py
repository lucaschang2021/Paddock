"""Local notifications can bring forward a tick but never replace the fallback."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from scripts import muse_relay as relay


def test_wait_fallback_and_changes_during_cycle(tmp_path: Path) -> None:
    tickets = tmp_path / "reviews"
    source = tmp_path / "queue"
    scan = tmp_path / "scan.json"
    tickets.mkdir()
    paths = (source, Path(str(source) + "-wal"), tickets, scan)
    now = [0.0]

    def sleep(seconds: float) -> None:
        assert seconds > 0
        now[0] += seconds

    with patch.object(time, "monotonic", lambda: now[0]), patch.object(
        time, "sleep", sleep
    ):
        before = relay.input_stamp(paths)
        relay.wait_for_input(paths, before, 15.0)
        assert now[0] == 15.0
        (tmp_path / "pending").touch()
        (tmp_path / "pending").replace(tickets / "latest.json")
        relay.wait_for_input(paths, before, 30.0)
        assert now[0] == 15.5
        before = relay.input_stamp(paths)
        scan.write_text("{}")
        relay.wait_for_input(paths, before, 30.0)
        assert now[0] == 16.0
        relay.wait_for_input((), (), 30.0)
        assert now[0] == 30.0


def test_wal_commit_wakes_even_if_main_db_has_not_changed(tmp_path: Path) -> None:
    source = tmp_path / "queue.sqlite"
    paths = (source, Path(str(source) + "-wal"))
    with closing(sqlite3.connect(source)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE events (n INTEGER)")
        db.commit()
        before = relay.input_stamp(paths)
        db.execute("INSERT INTO events VALUES (1)")
        db.commit()
        after = relay.input_stamp(paths)
        assert after[0] == before[0]
        assert after[1] != before[1]


def test_sleep_respects_actual_retry_and_producer_cooldown(tmp_path: Path) -> None:
    path = tmp_path / "relay.sqlite"
    with closing(relay.ledger(path, "https://example.invalid")) as db, patch.object(
        time, "time", lambda: 1000.0
    ), patch.object(time, "monotonic", lambda: 10.0):
        assert relay.retry_deadline(path, 80.0) == 80.0
        with db:
            db.executemany(
                "INSERT INTO jobs(fingerprint, state, reason, due) VALUES(?,?,?,?)",
                [
                    ("done", "published", None, 0),
                    ("bad", "blocked", "booking_url_mismatch", 0),
                    ("unknown", "waiting_review", None, 0),
                    ("network", "retry", "http_503", 1060),
                    ("leased", "queued", None, 1120),
                ],
            )
        assert 70 <= relay.retry_deadline(path, 80.0) < 70.1
        assert relay.retry_deadline(path, 20.0) == 20.0
        with db:
            db.execute("UPDATE config SET paused=1150")
        assert 160 <= relay.retry_deadline(path, 200.0) < 160.1
        with db:
            db.execute("UPDATE jobs SET state='published'")
            db.execute(
                "INSERT INTO jobs(fingerprint,state,reason,due) "
                "VALUES('auth','blocked','http_403',0)"
            )
        assert 160 <= relay.retry_deadline(path, 200.0) < 160.1
        with db:
            db.execute("UPDATE config SET paused=0")
        assert relay.retry_deadline(path, 200.0) == 10.5
        auth = db.execute("SELECT state FROM jobs WHERE fingerprint='auth'").fetchone()
        assert auth[0] == "blocked"


def reviewed_event(slot: int = 0) -> tuple[relay.Json, relay.Json]:
    event = {
        "event_id": f"evt-test-{slot}",
        "post_url": "https://example.invalid/test",
        "last_checked_at": "2026-01-01T00:00:00Z",
        "source_platform": "official",
    }
    fp = relay.digest(event)
    body = {
        "source_id": relay.OFFICIAL,
        "source_url": event["post_url"],
        "external_key": event["event_id"],
        "observed_at": event["last_checked_at"],
        "body_sha256": fp,
        "facts": {"title": "Local rehearsal"},
    }
    return event, {"fingerprint": fp, "body": body, "proof": "a" * 64}


@pytest.mark.parametrize(
    ("status", "header", "expected", "paused"),
    [
        (502, None, 5, False),
        (503, None, 5, False),
        (504, None, 5, False),
        (503, "0", 5, True),
        (503, " 17 ", 17, True),
        (503, "Thu, 01 Jan 1970 01:00:00 GMT", 3500, True),
        (503, "invalid", 60, True),
        (429, None, 60, True),
        (429, "1", 60, True),
        (429, "137", 137, True),
        (500, None, 60, False),
        (408, None, 60, False),
    ],
)
def test_first_gateway_failure_and_restart(
    tmp_path: Path, status: int, header: str | None, expected: int, paused: bool
) -> None:
    path = tmp_path / "jobs"
    event, ticket = reviewed_event()
    tickets = {ticket["fingerprint"]: ticket}
    remote = relay.Receiver("https://example.invalid", "test", clock=lambda: 100.25)
    with patch("http.client.HTTPSConnection") as connection:
        response = connection.return_value.getresponse.return_value
        response.status = status
        response.getheader.return_value = header
        with closing(relay.ledger(path, remote.origin)) as db:
            assert relay.stage(db, event, ticket) == "queued"
            relay.flush(db, remote, tickets, lambda: 100.25)
            due = 100.25 + expected
            assert db.execute("SELECT due FROM jobs").fetchone()[0] == due
            assert relay.metrics(db)["deferred_until"] == (due if paused else 0)
        with closing(relay.ledger(path, remote.origin)) as db:
            relay.flush(db, remote, tickets, lambda: due - 0.01)
            assert connection.call_count == 1
            response.getheader.return_value = None
            relay.flush(db, remote, tickets, lambda: due)
            assert connection.call_count == 2
            assert db.execute("SELECT due FROM jobs").fetchone()[0] == due + 120


def test_batch_outage_overrides_early_retry(tmp_path: Path) -> None:
    remote = Mock(origin="https://example.invalid")
    remote.request.side_effect = relay.Problem("http_503")
    tickets = {}
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        for slot in range(3):
            event, ticket = reviewed_event(slot)
            tickets[ticket["fingerprint"]] = ticket
            assert relay.stage(db, event, ticket) == "queued"
        relay.flush(db, remote, tickets, lambda: 100)
        assert relay.metrics(db)["deferred_until"] == 160
        relay.flush(db, remote, tickets, lambda: 159)
        assert remote.request.call_count == 2


def test_early_retry_checks_review_again(tmp_path: Path) -> None:
    remote = Mock(origin="https://example.invalid")
    remote.request.side_effect = relay.Problem("http_503")
    event, ticket = reviewed_event()
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        relay.stage(db, event, ticket)
        relay.flush(db, remote, {ticket["fingerprint"]: ticket}, lambda: 100)
        relay.flush(db, remote, {}, lambda: 105)
        assert relay.metrics(db)["states"] == {"waiting_review": 1}
        assert remote.request.call_count == 1


@pytest.mark.parametrize("code", ["http_503", "rate_limited"])
def test_late_retry_after_applies_to_replacement(tmp_path: Path, code: str) -> None:
    path = tmp_path / "jobs"
    remote = Mock(origin="https://example.invalid")
    event, ticket = reviewed_event()

    def replace_while_waiting(*args: object) -> None:
        with closing(relay.ledger(path, remote.origin)) as other:
            later = dict(event, last_checked_at="2026-01-02T00:00:00Z")
            assert relay.stage(other, later, None) == "waiting_review"
        raise relay.Problem(code, stop=True, delay=300)

    remote.request.side_effect = replace_while_waiting
    with closing(relay.ledger(path, remote.origin)) as db:
        relay.stage(db, event, ticket)
        relay.flush(db, remote, {ticket["fingerprint"]: ticket}, lambda: 100)
        assert relay.metrics(db)["states"] == {"superseded": 1, "waiting_review": 1}
        assert relay.metrics(db)["deferred_until"] == 400
        next_event, current = reviewed_event(1)
        relay.stage(db, next_event, current)
        relay.flush(db, remote, {current["fingerprint"]: current}, lambda: 399)
        assert remote.request.call_count == 1
