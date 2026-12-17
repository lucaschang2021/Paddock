"""Local notifications can bring forward a tick but never replace the fallback."""

import sqlite3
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

    with patch.object(relay.time, "monotonic", lambda: now[0]), patch.object(
        relay.time, "sleep", sleep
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
