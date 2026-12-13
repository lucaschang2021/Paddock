"""Deterministic relay failure modes. All queues and receipts are synthetic."""

import json
import secrets
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from paddock_service.models import ObservationModel
from paddock_service.service import _build_attributions
from scripts import muse_relay as relay
from scripts.muse_outbox_correction import correct_permalink
from scripts.review_muse import issue
from tests.relay_support import queued, seal
from tests.test_intelligence_relay import decision, fixture


def test_retry_after_uses_utc_and_injected_clock() -> None:
    now = datetime(2026, 12, 1, 12, tzinfo=UTC).timestamp()
    receiver = relay.Receiver("https://example.invalid", "test-only", clock=lambda: now)
    with patch("http.client.HTTPSConnection") as connection:
        reply = connection.return_value.getresponse.return_value
        reply.status = 429
        reply.getheader.return_value = "Tue, 01 Dec 2026 12:02:30 -0000"
        with pytest.raises(relay.Problem) as exc:
            receiver.request("/health/ready")
        assert exc.value.delay == 150 and exc.value.stop


def test_primary_wins_ties_even_with_smaller_uuid() -> None:
    now = datetime.now(UTC)
    rows = [
        ObservationModel(
            id=uuid.UUID(int=i),
            source_id=relay.SOURCE,
            observed_at=now,
            decided_at=now,
            source_url=f"https://example.invalid/{i}",
            request_sha256=str(i) * 64,
        )
        for i in (1, 2)
    ]
    for order in (rows, rows[::-1]):
        sources, _ = _build_attributions(order, rows[0].id)
        assert len(sources) == 1 and sources[0].source_url == rows[0].source_url


@pytest.mark.parametrize("fault", ["http_408", "http_425", "http_503", "timeout"])
def test_outage_stops_batch(tmp_path: Path, fault: str) -> None:
    remote = Mock(origin="https://example.invalid")
    remote.request.side_effect = TimeoutError() if fault == "timeout" else relay.Problem(fault)
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        for i in range(5):
            when = f"2026-01-01T00:00:0{i}Z"
            relay.record_scan(
                db,
                dict(
                    started_at=when,
                    finished_at=when,
                    fetched_count=1,
                    accounts_scanned=1,
                    status="success",
                ),
            )
        relay.flush(db, remote, {}, lambda: 100)
        relay.flush(db, remote, {}, lambda: 159)
        assert remote.request.call_count == 2
        assert relay.metrics(db)["states"] == {"retry": 2, "queued": 3}
        assert relay.metrics(db)["deferred_until"] == 160


@pytest.mark.parametrize("fault", ["http_401", "http_403"])
def test_auth_cooldown_retries_one_job(tmp_path: Path, fault: str) -> None:
    remote = Mock(origin="https://example.invalid")
    remote.request.side_effect = relay.Problem(fault, stop=True, permanent=True)
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        for i in (1, 2):
            when = f"2026-01-01T00:00:0{i}Z"
            relay.record_scan(
                db,
                dict(
                    started_at=when,
                    finished_at=when,
                    fetched_count=1,
                    accounts_scanned=1,
                    status="success",
                ),
            )
        with db:
            db.execute("UPDATE jobs SET attempts=8")
        for t in (100, 160):
            relay.flush(db, remote, {}, Mock(return_value=t))
            assert relay.metrics(db)["deferred_until"] == t + 60
            assert relay.metrics(db)["states"] == {"blocked": 1, "queued": 1}
        assert [r[0] for r in db.execute("SELECT attempts FROM jobs ORDER BY observed")] == [10, 8]
        with patch.object(relay, "confirm", return_value=("reported", {"run_id": "test"})):
            relay.flush(db, remote, {}, lambda: 220)
        assert relay.metrics(db)["states"] == {"reported": 2}


@pytest.mark.parametrize(
    "fault", ["timeout", "stale_link", "superseded", "withdrawn", "intermittent"]
)
def test_checkpoint_survives_reopen_and_never_acks_early(tmp_path: Path, fault: str) -> None:
    path, src = tmp_path / "jobs", tmp_path / "producer"
    raw = seal(fixture())
    row = queued(src, raw)
    ticket = issue(raw, decision(raw), secrets.token_bytes(32))
    tickets = {row["fingerprint"]: ticket}
    body = ticket["body"]
    receipt = dict(observation_id=str(uuid.uuid4()), event_id=str(uuid.uuid4()), state="applied")
    source = {k: body[k] for k in ("source_id", "source_url", "observed_at")}
    detail = dict(body["facts"], id=receipt["event_id"], revision=1, sources=[source])
    remote = Mock(origin="https://example.invalid")
    ready = {"status": "ready"}
    broken = dict(detail, booking_url="https://example.invalid/obsolete")
    with closing(relay.ledger(path, remote.origin)) as db:
        relay.stage(db, raw, ticket)

        def readback(url: str, *args: object) -> relay.Json:
            assert not db.in_transaction
            if url == "/health/ready":
                return ready
            if url == "/v1/observations":
                return receipt
            with closing(relay.ledger(path, remote.origin)) as second:
                stored = second.execute("SELECT receipt FROM jobs").fetchone()[0]
                assert json.loads(stored) == receipt
                if fault == "withdrawn":
                    assert relay.stage(second, raw, None) == "waiting_review"
                    raise TimeoutError
                if fault == "superseded":
                    newer = seal(dict(raw, last_checked_at="2026-12-09T12:00:00Z"))
                    relay.stage(second, newer, None)
            if fault == "timeout":
                raise TimeoutError
            return receipt if url.startswith("/v1/observations/") else broken

        remote.request.side_effect = readback
        relay.flush(db, remote, tickets, lambda: 100)
        assert not relay.acknowledge(src, db, row)
        if fault == "superseded":
            assert relay.metrics(db)["states"] == {"superseded": 1, "waiting_review": 1}
            return
        if fault == "withdrawn":
            assert relay.metrics(db)["states"] == {"waiting_review": 1}
    with closing(relay.ledger(path, remote.origin)) as reopened:
        if fault == "withdrawn":
            # Reissuing the same review must reuse the original applied receipt.
            reissued = dict(ticket, body=dict(reversed(list(body.items()))))
            assert relay.stage(reopened, raw, reissued) == "queued"
        if fault == "intermittent":
            remote.request.side_effect = relay.Problem("http_503")
            relay.flush(reopened, remote, tickets, lambda: 160)
            assert relay.metrics(reopened)["states"] == {"retry": 1}
        stale = fault in ("stale_link", "intermittent")
        remote.request.side_effect = [
            ready,
            receipt,
            broken if stale else detail,
            {"items": [detail], "next_cursor": None},
        ]
        relay.flush(reopened, remote, tickets, lambda: 300)
        assert sum(c.args[0] == "/v1/observations" for c in remote.request.call_args_list) == 1
        if stale:
            assert relay.metrics(reopened)["states"] == {"blocked": 1}
            assert not relay.acknowledge(src, reopened, row)
        else:
            assert relay.acknowledge(src, reopened, row)


def test_recheck_review_before_writing_source(tmp_path: Path) -> None:
    src = tmp_path / "producer"
    raw = seal(fixture())
    fp = queued(src, raw)["fingerprint"]
    ticket = issue(raw, decision(raw), secrets.token_bytes(32))
    tickets = {fp: ticket}
    remote = Mock(origin="https://example.invalid")
    receipt = {"event_id": str(uuid.uuid4()), "revision": 1}
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        with patch.object(relay, "confirm", return_value=("published", receipt)) as send:
            changed = {fp: dict(ticket, body=dict(ticket["body"], facts={"title": "other"}))}
            for active in ({}, changed):
                report = relay.reconcile(
                    src,
                    db,
                    remote,
                    tickets,
                    ack_source=True,
                    refresh_reviews=Mock(return_value=active),
                )
                assert report["ack_held"] == 1 and report["settled"] == 0
                assert relay.snapshot(src)[0]["fingerprint"] == fp
            report = relay.reconcile(src, db, remote, tickets, ack_source=True)
            assert report["settled"] == 1 and not relay.snapshot(src)
            send.assert_called_once()


@pytest.mark.parametrize("status", ["held", "queued", "sent"])
@pytest.mark.parametrize("link_changed", [False, True])
def test_poll_preserves_outbox_until_a_real_correction(
    tmp_path: Path, status: str, link_changed: bool
) -> None:
    src = tmp_path / "producer"
    raw = seal(fixture())
    first = queued(src, raw)
    url = "https://www.instagram.com/p/example2/" if link_changed else raw["post_url"]
    with closing(sqlite3.connect(src)) as db, db:
        db.execute("UPDATE outbox SET status=?, attempts=3, last_error='hold'", (status,))
        before = db.execute("SELECT * FROM outbox").fetchone()
        outcome = correct_permalink(db, 1, first["fingerprint"], url, "2026-12-10T01:00:00Z")
        if status == "held" or not link_changed:
            assert outcome == ("held" if status == "held" else "unchanged")
            assert db.execute("SELECT * FROM outbox").fetchone() == before
        else:
            assert outcome == "updated"
            assert db.execute("SELECT status, attempts, last_error FROM outbox").fetchone() == (
                "queued",
                0,
                None,
            )


def test_correction_cannot_revive_superseded_facts(tmp_path: Path) -> None:
    src = tmp_path / "producer"
    raw = seal(fixture())
    first = queued(src, raw)
    newer = seal(dict(raw, event_status="cancelled", last_checked_at="2026-12-10T01:00:00Z"))
    with closing(sqlite3.connect(src)) as db, db:
        db.execute(
            """INSERT INTO outbox(event_id,content_hash,idempotency_key,status,payload_json)
               VALUES(?,?,?,'sent',?)""",
            (raw["event_id"], *relay.identity(newer), json.dumps(newer)),
        )
        assert (
            correct_permalink(
                db,
                1,
                first["fingerprint"],
                "https://www.instagram.com/p/new/",
                "2026-12-11T01:00:00Z",
            )
            == "superseded"
        )
    assert relay.snapshot(src) == [first]


def test_nested_link_correction_preserves_envelope_and_supports_rollback(tmp_path: Path) -> None:
    src = tmp_path / "producer"
    raw = seal(fixture())
    first = queued(src, raw)
    nested = dict(
        schema_version="paddock-event/1",
        producer="muse-paddock-collector",
        revision="fresh",
        event=raw,
        event_id=raw["event_id"],
        content_hash=raw["content_hash"],
        idempotency_key=raw["idempotency_key"],
    )
    with closing(sqlite3.connect(src)) as db, db:
        db.execute("UPDATE outbox SET payload_json=?", (json.dumps(nested),))
        db.commit()
        url = "https://www.instagram.com/p/new/"
        for rollback in (True, False):
            db.execute("BEGIN IMMEDIATE")
            assert (
                correct_permalink(db, 1, first["fingerprint"], url, "2026-12-10T01:00:00Z")
                == "updated"
            )
            if rollback:
                db.rollback()
                assert relay.snapshot(src) == [first]
        stored = json.loads(db.execute("SELECT payload_json FROM outbox").fetchone()[0])
        assert stored["revision"] == "revision" and stored["event"]["post_url"] == url
    assert relay.snapshot(src)[0]["event"]["post_url"] == url


def test_url_only_revision_uses_guarded_update_in_synthetic_outbox(tmp_path: Path) -> None:
    """Producer compatibility experiment only. Never mutate a live Muse queue."""
    src = tmp_path / "producer"
    raw = seal(fixture())
    first = queued(src, raw)
    updated = seal(
        dict(
            raw,
            post_url="https://www.instagram.com/p/example2/",
            last_checked_at="2026-12-09T11:00:00Z",
        )
    )
    assert relay.identity(raw) == relay.identity(updated)
    assert relay.digest(raw) != relay.digest(updated)

    def replace_if_current(old: relay.Json, newer: relay.Json) -> bool:
        with closing(sqlite3.connect(src)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            outcome = correct_permalink(
                db, first["row"], relay.digest(old), newer["post_url"], newer["last_checked_at"]
            )
            return outcome == "updated"

    key = secrets.token_bytes(32)
    ticket = issue(raw, decision(raw), key)
    with closing(relay.ledger(tmp_path / "jobs", "https://example.invalid")) as db:
        relay.stage(db, raw, ticket)
        with db:
            db.execute("UPDATE jobs SET state='published',confirmed=100,receipt='{}'")
        assert relay.acknowledge(src, db, first)
        assert not replace_if_current(raw, dict(updated, last_checked_at=raw["last_checked_at"]))
        assert replace_if_current(raw, updated)
        assert not replace_if_current(raw, updated)
        assert not relay.acknowledge(src, db, first)
        (changed,) = relay.snapshot(src)
        assert changed["fingerprint"] == relay.digest(updated)
        assert relay.stage(db, updated, None) == "waiting_review"
        with pytest.raises(ValueError, match="wrong review"):
            relay.stage(db, updated, ticket)
        replacement = issue(updated, decision(updated), key)
        assert relay.stage(db, updated, replacement) == "queued"
        assert relay.digest(replacement["body"]) != relay.digest(ticket["body"])


def test_conflicting_queue_rows_are_order_independent(tmp_path: Path) -> None:
    remote = Mock(origin="https://example.invalid")
    rows = []
    tickets = {}
    for venue in ("First", "Second"):
        raw = seal(dict(fixture(), venue=venue))
        fp = relay.digest(raw)
        rows.append({"fingerprint": fp, "event": raw})
        tickets[fp] = issue(raw, decision(raw), secrets.token_bytes(32))
    with closing(relay.ledger(tmp_path / "jobs", remote.origin)) as db:
        for order in (rows, rows[::-1]):
            with patch.object(relay, "snapshot", return_value=order):
                report = relay.reconcile(tmp_path / "producer", db, remote, tickets)
            assert report["invalid"] == 2 and not report["states"]
            remote.request.assert_not_called()
