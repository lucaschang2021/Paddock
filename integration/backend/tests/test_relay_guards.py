"""Prove that a blank response is not a positive scan or permission to send again."""
import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

from scripts import muse_relay as relay


def test_unknown_login_never_becomes_a_successful_scan(tmp_path: Path) -> None:
    stamp = datetime.now(UTC).isoformat()
    scan = {"started_at": stamp, "finished_at": stamp, "accounts_scanned": 1,
            "fetched_count": 0, "status": "success", "empty_verified": True}
    with closing(relay.ledger(tmp_path / "jobs", "https://example.invalid")) as db:
        relay.record_scan(db, scan)
        relay.record_scan(db, scan)
        (job,) = db.execute("SELECT body FROM jobs").fetchall()
        body = json.loads(job["body"])
        assert body["status"] == "failed" and body["error_code"] == "unverified_scan"
        assert body["checkpoint"]["accounts_scanned"] == 0


def test_denial_delay_persists_after_restart(tmp_path: Path) -> None:
    path = tmp_path / "jobs"
    remote = Mock(origin="https://example.invalid")
    remote.request.side_effect = relay.Problem("http_403", stop=True, permanent=True)
    stamp = datetime.now(UTC).isoformat()
    with closing(relay.ledger(path, remote.origin)) as db:
        relay.record_scan(db, {"started_at": stamp, "finished_at": stamp,
                               "accounts_scanned": 1, "fetched_count": 1, "status": "success"})
    for tick in (100, 160, 220, 519):
        with closing(relay.ledger(path, remote.origin)) as db:
            relay.flush(db, remote, {}, Mock(return_value=tick))
    assert remote.request.call_count == 3
    with closing(relay.ledger(path, remote.origin)) as db:
        assert relay.metrics(db)["deferred_until"] == 520
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
