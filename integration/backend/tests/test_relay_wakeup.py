"""Local notifications can bring forward a tick but never replace the fallback."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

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
