"""Producer-side experiment for disposable outboxes only. No CLI or live queue binding."""

import json
import sqlite3

from scripts import muse_relay as relay
from scripts.check_muse_publication import validate_permalink


def correct_permalink(
    db: sqlite3.Connection,
    row_id: int,
    expected_fingerprint: str,
    post_url: str,
    checked_at: str,
) -> str:
    """Apply a link-only correction inside a caller-owned SQLite write transaction.

    A poll is not a revision. Preserve the source envelope, identity, and all
    other facts. Approval is bound to the new fingerprint by the relay.
    """
    if not db.in_transaction:
        raise ValueError("start a transaction before correcting the outbox")
    validate_permalink(post_url)
    observed = relay.timestamp(checked_at)
    row = db.execute(
        """SELECT event_id, content_hash, idempotency_key, status, payload_json
           FROM outbox WHERE id=?""",
        (row_id,),
    ).fetchone()
    if row is None or row[3] not in ("queued", "sent"):
        return "held"
    raw = json.loads(row[4])
    previous = relay.parse(raw)
    if (previous["event_id"], *relay.identity(previous)) != tuple(row[:3]):
        raise ValueError("outbox identity mismatch")
    if relay.digest(previous) != expected_fingerprint:
        return "changed"
    if post_url == previous["post_url"]:
        return "unchanged"
    prior = relay.timestamp(previous["last_checked_at"])
    if observed <= prior:
        return "stale" if observed < prior else "conflict"
    # Never resurrect old activity facts by repairing an obsolete source link.
    for (payload,) in db.execute(
        "SELECT payload_json FROM outbox WHERE event_id=? AND id<>?", (row[0], row_id)
    ):
        other = relay.parse(json.loads(payload))
        if other["event_id"] != row[0] or relay.timestamp(other["last_checked_at"]) >= prior:
            return "superseded"
    if "schema_version" in raw:
        raw["revision"] = "revision"
        target = raw["event"]
    else:
        target = raw
    target.update(post_url=post_url, last_checked_at=checked_at)
    relay.parse(raw)
    body = json.dumps(raw, ensure_ascii=False, allow_nan=False)
    if len(body.encode()) > 65536:
        raise ValueError("correction exceeds outbox size limit")
    changed = db.execute(
        """UPDATE outbox SET payload_json=?, status='queued', attempts=0,
               last_error=NULL, delivered_at=NULL
           WHERE id=? AND event_id=? AND content_hash=? AND idempotency_key=?
             AND status=? AND payload_json=?""",
        (body, row_id, *row),
    )
    return "updated" if changed.rowcount == 1 else "changed"
