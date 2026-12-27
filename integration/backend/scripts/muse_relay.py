"""Standalone Python 3.11+ relay beside Muse. Default mode audits, without network or ACK."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import math
import os
import re
import sqlite3
import ssl
import time
import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

SOURCE = "muse-instagram-cloud"
OFFICIAL = "muse-official-cloud"
FIELDS = (
    "event_name event_type organizer country city venue start_datetime end_datetime "
    "timezone drivers booking_url booking_status event_status"
).split()
Json = dict[str, Any]


def source_for(event: Json) -> str:
    platform = event.get("source_platform", "instagram")
    if platform == "official":
        return OFFICIAL
    if platform == "instagram":
        return SOURCE
    raise ValueError("unreviewed source platform")


def digest(data: Json) -> str:
    body = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def identity(raw: Json) -> tuple[str, str]:
    # Producer uses Python default separators for this particular subset.
    data = json.dumps({k: raw.get(k) for k in FIELDS}, sort_keys=True, ensure_ascii=False)
    content = hashlib.sha256(data.encode()).hexdigest()
    key = hashlib.sha256(f"{raw['event_id']}:{content}".encode()).hexdigest()[:32]
    return content, key


def parse(raw: Json) -> Json:
    if "schema_version" in raw:
        if (
            raw["schema_version"] != "paddock-event/1"
            or raw.get("producer") != "muse-paddock-collector"
            or raw.get("revision") not in ("fresh", "revision")
        ):
            raise ValueError("wrong contract")
        item = dict(raw["event"])
        if item.get("event_id", raw["event_id"]) != raw["event_id"]:
            raise ValueError("conflicting identity")
        item.update({k: raw[k] for k in ("event_id", "content_hash", "idempotency_key")})
    else:
        item = dict(raw)
    if not re.fullmatch(r"evt-[A-Za-z0-9_-]{1,72}", item["event_id"]):
        raise ValueError("bad identity")
    if identity(item) != (item["content_hash"], item["idempotency_key"]):
        raise ValueError("bad digest")
    return item


def timestamp(value: str) -> float:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("missing timezone")
    return dt.timestamp()


def readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def inventory(path: Path) -> Json:
    with closing(readonly(path)) as src:
        src.execute("BEGIN")
        accounts = [
            dict(row)
            for row in src.execute(
                """SELECT username,last_read_at,last_read_status,last_read_count,anomaly_count,
            (SELECT count(*) FROM seen_posts s WHERE s.username=a.username
            AND julianday(s.first_seen_at)>=julianday('now','-24 hours')) AS new_24h
            FROM accounts a ORDER BY username"""
            )
        ]
        stages = dict(src.execute("SELECT status,count(*) FROM outbox GROUP BY status"))
        pending = src.execute(
            "SELECT count(*) FROM candidates WHERE status='pending_analysis'"
        ).fetchone()[0]
        return {"accounts": accounts, "upstream": stages, "pending_analysis": pending}


def snapshot(path: Path) -> list[Json]:
    rows = []
    with closing(readonly(path)) as src:
        for row in src.execute(
            """SELECT id,event_id,content_hash,idempotency_key,payload_json
            FROM outbox WHERE status='queued' ORDER BY id"""
        ):
            try:
                if len(row["payload_json"]) > 65536:
                    raise ValueError
                event = parse(json.loads(row["payload_json"]))
                if any(row[k] != event[k] for k in ("event_id", "content_hash", "idempotency_key")):
                    raise ValueError
                rows.append({"row": row["id"], "event": event, "fingerprint": digest(event)})
            except (TypeError, KeyError, ValueError, RecursionError):
                rows.append({"row": row["id"], "error": "invalid_snapshot"})
    return rows


class Problem(Exception):
    def __init__(self, code: str, *, stop: bool = False, delay: int = 0, permanent: bool = False):
        self.code, self.stop, self.delay, self.permanent = code, stop, delay, permanent


def retry_after(value: str, now: float) -> int:
    """Honor a receiver's wait in seconds or HTTP date, rounding up."""
    value = value.strip()
    try:
        if value.isascii() and value.isdecimal():
            seconds = int(value)
        else:
            deadline = parsedate_to_datetime(value)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=UTC)
            seconds = math.ceil(deadline.timestamp() - now)
        if seconds > 2**53:
            raise ValueError("delay exceeds clock precision")
    except (ValueError, TypeError, OverflowError, OSError):
        return 60
    return max(0, seconds)


class Receiver:
    def __init__(
        self,
        base: str,
        token: str,
        context: ssl.SSLContext | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ):
        self.clock = clock
        url = urlsplit(base)
        if (
            url.scheme != "https"
            or url.path not in ("", "/")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or not token.strip()
        ):
            raise ValueError("require HTTPS origin and credential")
        self.origin = base.rstrip("/")
        self.host, self.port = url.hostname, url.port
        self.context = context or ssl.create_default_context()
        if not self.context.check_hostname or self.context.verify_mode != ssl.CERT_REQUIRED:
            raise ValueError("TLS verification required")
        self.token = token

    def request(self, path: str, payload: Json | None = None, proof: str = "") -> Json:
        headers = {"Accept": "application/json"}
        if payload or path.startswith("/v1/observations/") or path.startswith("/v1/producer-runs/"):
            headers["Authorization"] = "Bearer " + self.token
        if payload:
            headers.update(
                {
                    "Idempotency-Key": "muse-v2-" + digest(payload),
                    "Content-Type": "application/json",
                }
            )
        if proof:
            headers["X-Paddock-Review"] = proof
        with closing(
            http.client.HTTPSConnection(self.host, self.port, context=self.context, timeout=12)
        ) as conn:
            conn.request(
                "POST" if payload else "GET",
                path,
                json.dumps(payload).encode() if payload else None,
                headers,
            )
            reply = conn.getresponse()
            if (
                path == "/health/ready"
                and reply.status == 200
                and reply.getheader("X-Paddock-Review-Policy") != "muse-hmac-v1"
            ):
                raise Problem("review_gate_not_deployed", stop=True)
            if reply.status == 429:
                seconds = retry_after(reply.getheader("Retry-After") or "", self.clock())
                raise Problem("rate_limited", stop=True, delay=max(60, seconds))
            if reply.status in (502, 503, 504):
                wait = reply.getheader("Retry-After")
                if wait is not None:
                    raise Problem(
                        f"http_{reply.status}", stop=True, delay=retry_after(wait, self.clock())
                    )
            if reply.status not in ({200, 202} if payload else {200}):
                transient = reply.status >= 500 or reply.status in (408, 425)
                raise Problem(
                    f"http_{reply.status}",
                    stop=reply.status in (401, 403),
                    permanent=not transient and not (not payload and reply.status == 404),
                )
            raw = reply.read(2_000_001)
            if len(raw) > 2_000_000:
                raise Problem("oversized_response")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise Problem("malformed_reply")
            return data


def confirm(
    remote: Receiver,
    job: Json,
    proof: str,
    *,
    saved: Json | None = None,
    checkpoint: Callable[[Json], None] | None = None,
) -> tuple[str, Json]:
    if remote.request("/health/ready").get("status") != "ready":
        raise Problem("not_ready", stop=True)
    if "facts" not in job:
        report = remote.request("/v1/producer-runs", job)
        run = str(uuid.UUID(report["run_id"]))
        if (
            any(report.get(k) != job[k] for k in job if k not in ("started_at", "finished_at"))
            or remote.request("/v1/producer-runs/" + run) != report
        ):
            raise Problem("run_mismatch")
        return "reported", {"run_id": run}
    receipt = saved if saved is not None else remote.request("/v1/observations", job, proof)
    oid = str(uuid.UUID(receipt["observation_id"]))
    if saved is None and checkpoint and receipt.get("state") == "applied":
        # Only persist the approved wire fields. A checkpoint alone cannot trigger ACK.
        if receipt.get("review_task_id") is not None or set(receipt) - {
            "observation_id",
            "event_id",
            "state",
            "review_task_id",
        }:
            raise Problem("malformed_receipt")
        uuid.UUID(receipt["event_id"])
        checkpoint(receipt)
    if remote.request("/v1/observations/" + oid) != receipt:
        raise Problem("receipt_mismatch")
    if receipt["state"] == "needs_review" and receipt.get("event_id") is None:
        return "backend_review", {
            "observation_id": oid,
            "review_task_id": str(uuid.UUID(receipt["review_task_id"])),
        }
    if receipt["state"] != "applied" or receipt.get("review_task_id") is not None:
        raise Problem("not_applied")
    eid = str(uuid.UUID(receipt["event_id"]))
    detail = remote.request("/v1/events/" + eid)
    if detail["id"] != eid or type(detail["revision"]) is not int or detail["revision"] < 1:
        raise Problem("wrong_publication")
    # The public view keeps only the latest attribution per source, not per alias.
    # An applied receipt may only be supporting evidence. Never ACK it as published.
    sources = [s for s in detail["sources"] if s["source_id"] == job.get("source_id", SOURCE)]
    if len(sources) != 1:
        raise Problem("wrong_publication")
    observed = timestamp(sources[0]["observed_at"])
    expected = timestamp(job["observed_at"])
    if observed > expected:
        raise Problem("newer_source_evidence", permanent=True)
    if observed < expected or sources[0]["source_url"] != job["source_url"]:
        raise Problem("wrong_publication")
    facts = job["facts"]
    if detail.get("booking_url") != facts.get("booking_url") or (
        facts.get("lifecycle") == "cancelled" and detail.get("booking_url") is not None
    ):
        raise Problem("booking_url_mismatch")
    for key, value in facts.items():
        actual = detail.get(key)
        if key in ("starts_at", "ends_at", "booking_at") and value and actual:
            actual, value = timestamp(actual), timestamp(value)
        if actual != value:
            raise Problem("unsynced_revision")
    params = {"limit": "100"}
    cursors: set[str] = set()
    for _ in range(25):
        page = remote.request("/v1/events?" + urlencode(params))
        if any(row == detail for row in page["items"]):
            return "published", {
                "event_id": eid,
                "observation_id": oid,
                "revision": detail["revision"],
            }
        cursor = page["next_cursor"]
        if not cursor or len(cursor) > 512 or cursor in cursors:
            break
        cursors.add(cursor)
        params["cursor"] = cursor
    raise Problem("not_indexed")


def ledger(path: Path, origin: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS config(origin TEXT PRIMARY KEY, paused REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS jobs(
            fingerprint TEXT PRIMARY KEY, entity TEXT, observed REAL, state TEXT,
            body TEXT, attempts INTEGER DEFAULT 0, due REAL DEFAULT 0,
            reason TEXT, receipt TEXT, confirmed REAL, UNIQUE(entity,observed));
        CREATE TABLE IF NOT EXISTS attempts(
            fingerprint TEXT, at REAL, outcome TEXT);
        CREATE INDEX IF NOT EXISTS attempts_by_job ON attempts(fingerprint,outcome);
    """)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO config(origin) SELECT ? WHERE NOT EXISTS(SELECT 1 FROM config)", (origin,)
        )
        if db.execute("SELECT origin FROM config").fetchone()[0] != origin:
            raise ValueError("use a separate ledger per environment")
    return db


def matches_review(ticket: Json | None, fp: str, body: Json) -> bool:
    return bool(
        ticket
        and ticket.get("fingerprint") == fp
        and ticket.get("body") == body
        and isinstance(ticket.get("proof"), str)
        and re.fullmatch("[a-f0-9]{64}", ticket["proof"])
    )


def stage(db: sqlite3.Connection, event: Json, ticket: Json | None) -> str:
    fingerprint = digest(event)
    entity = event["event_id"]
    observed = timestamp(event["last_checked_at"])
    if observed > time.time() + 300:
        raise ValueError("future evidence")
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT * FROM jobs WHERE entity=? ORDER BY observed DESC LIMIT 1", (entity,)
        ).fetchone()
        if previous and previous["observed"] >= observed:
            if previous["observed"] > observed:
                return "stale"
            if previous["fingerprint"] != fingerprint:
                return "stale_or_conflicting"
            # A second poll can observe withdrawal during a lease. Fence the
            # previous worker immediately, even if its retry deadline is in the future.
            if previous["state"] in ("queued", "retry") and not matches_review(
                ticket, fingerprint, json.loads(previous["body"])
            ):
                db.execute(
                    "UPDATE jobs SET state='waiting_review' WHERE fingerprint=?", (fingerprint,)
                )
                return "waiting_review"
            if previous["state"] != "waiting_review":
                return str(previous["state"])
        else:
            db.execute(
                """UPDATE jobs SET state='superseded' WHERE entity=?
                AND (state IN ('waiting_review','queued','retry')
                 OR (state='blocked' AND reason IN ('http_401','http_403')))""",
                (entity,),
            )
            db.execute(
                """INSERT INTO jobs(fingerprint,entity,observed,state)
                       VALUES(?,?,?,'waiting_review')""",
                (fingerprint, entity, observed),
            )
        if not ticket:
            return "waiting_review"
        body = ticket["body"]
        if (
            ticket["fingerprint"] != fingerprint
            or body["source_id"] != source_for(event)
            or body["source_url"] != event["post_url"]
            or body["external_key"] != entity
            or timestamp(body["observed_at"]) != observed
            or body["body_sha256"] != fingerprint
            or not body.get("facts")
            or not re.fullmatch("[a-f0-9]{64}", ticket["proof"])
        ):
            raise ValueError("wrong review")
        # A temporarily unavailable ticket does not invalidate an applied
        # receipt. Only reuse it for the identical request, regardless of JSON key order.
        retained = None
        if previous and previous["fingerprint"] == fingerprint and previous["body"]:
            if digest(json.loads(previous["body"])) == digest(body):
                retained = previous["receipt"]
        db.execute(
            "UPDATE jobs SET body=?,state='queued',receipt=? WHERE fingerprint=?",
            (json.dumps(body), retained, fingerprint),
        )
        return "queued"


def flush(
    db: sqlite3.Connection,
    remote: Receiver,
    tickets: dict[str, Json],
    clock: Callable[[], float] = time.time,
) -> None:
    # Claim by attempt number and expiry. Network calls never own a SQLite write lock.
    # A crashed worker leaves either a readback checkpoint or an idempotent POST.
    consecutive_failures = 0
    # Leave later arrivals alone unless we also have their review.
    last_row = db.execute("SELECT coalesce(max(rowid),0) FROM jobs").fetchone()[0]
    for _ in range(25):
        with db:
            db.execute("BEGIN IMMEDIATE")
            origin, paused = db.execute("SELECT origin,paused FROM config").fetchone()
            if remote.origin != origin:
                raise ValueError("environment mismatch")
            now = clock()
            if paused > now:
                return
            # Auth failures block this producer until cooldown. Retry the affected
            # item first so a revoked token does not consume the remaining queue.
            db.execute(
                """UPDATE jobs SET state='retry' WHERE state='blocked'
                AND reason IN ('http_401','http_403')"""
            )
            # An expired credential affects the producer. A recurring forbidden
            # response can also be specific to one event. Give other work a turn.
            eligible = db.execute(
                """SELECT rowid,* FROM jobs WHERE state IN ('queued','retry') AND due<=?
                  ORDER BY CASE
                    WHEN reason='http_401' THEN 0
                    WHEN reason='http_403' THEN CASE WHEN
                      (SELECT count(*) FROM attempts a WHERE a.fingerprint=jobs.fingerprint
                       AND a.outcome='http_403') < 3 THEN 0 ELSE 2 END
                    ELSE 1 END, observed""",
                (now,),
            )
            with closing(eligible):
                row = next(
                    (r for r in eligible if r["rowid"] <= last_row or r["fingerprint"] in tickets),
                    None,
                )
            if not row:
                return
            fp = row["fingerprint"]
            encoded_body: str = row["body"]
            body = json.loads(encoded_body)
            proof = ""
            if "facts" in body:
                ticket = tickets.get(fp)
                if not ticket or not matches_review(ticket, fp, body):
                    db.execute("UPDATE jobs SET state='waiting_review' WHERE fingerprint=?", (fp,))
                    continue
                proof = ticket["proof"]
            attempt = row["attempts"] + 1
            db.execute(
                "UPDATE jobs SET attempts=?,due=? WHERE fingerprint=?",
                (attempt, now + 120, fp),
            )

        def save(
            receipt: Json, key: str = fp, number: int = attempt, original: str = encoded_body
        ) -> None:
            with db:
                updated = db.execute(
                    """UPDATE jobs SET receipt=? WHERE fingerprint=? AND attempts=?
                    AND state IN ('queued','retry') AND body=?""",
                    (json.dumps(receipt), key, number, original),
                )
                if not updated.rowcount:
                    raise Problem("claim_lost")

        failure: Problem | None = None
        try:
            state, receipt = confirm(
                remote,
                body,
                proof,
                saved=json.loads(row["receipt"]) if row["receipt"] else None,
                checkpoint=save,
            )
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OSError,
            http.client.HTTPException,
            Problem,
        ) as exc:
            failure = exc if isinstance(exc, Problem) else Problem(type(exc).__name__)
            outage = (
                failure.code.startswith("http_5")
                or failure.code in ("http_408", "http_425")
                or isinstance(exc, (OSError, http.client.HTTPException))
            )
            consecutive_failures = consecutive_failures + 1 if outage else 0
        else:
            consecutive_failures = 0

        with db:
            db.execute("BEGIN IMMEDIATE")
            # A newer review can supersede this job while the request is in
            # flight. The receiver's cooldown still applies to the whole origin.
            if failure and failure.stop and failure.delay:
                db.execute("UPDATE config SET paused=max(paused,?)", (clock() + failure.delay,))
            if not db.execute(
                """SELECT 1 FROM jobs WHERE fingerprint=? AND attempts=?
                AND state IN ('queued','retry') AND body=?""",
                (fp, attempt, encoded_body),
            ).fetchone():
                continue
            if failure is None and state == "published":
                prior = db.execute(
                    """SELECT receipt FROM jobs WHERE entity=?
                    AND state='published' ORDER BY observed DESC LIMIT 1""",
                    (row["entity"],),
                ).fetchone()
                if prior:
                    old = json.loads(prior[0])
                    if (
                        old["event_id"] != receipt["event_id"]
                        or old["revision"] > receipt["revision"]
                    ):
                        failure = Problem("identity_drift", permanent=True)
            if failure is not None:
                # A persistent stale reservation link must surface for correction.
                if (
                    failure.code == "booking_url_mismatch"
                    and db.execute(
                        """SELECT 1 FROM attempts WHERE fingerprint=?
                    AND outcome='booking_url_mismatch' LIMIT 1""",
                        (fp,),
                    ).fetchone()
                ):
                    failure = Problem(failure.code, permanent=True)
                retry_delay = min(21600, 60 * 2 ** min(row["attempts"], 9))
                # Allow one early retry for a reviewed event after a transient
                # gateway failure. Never accelerate scans, denied access, 429s,
                # ambiguous transport errors, a second failure or a batch outage.
                if (
                    attempt == 1
                    and "facts" in body
                    and failure.code in ("http_502", "http_503", "http_504")
                    and consecutive_failures == 1
                ):
                    retry_delay = 5
                failed_at = clock()
                due = 0.0 if failure.permanent else failed_at + max(failure.delay, retry_delay)
                state = "blocked" if failure.permanent else "retry"
                db.execute(
                    """UPDATE jobs SET state=?,due=?,reason=? WHERE fingerprint=?""",
                    (state, due, failure.code, fp),
                )
                db.execute("INSERT INTO attempts VALUES(?,?,?)", (fp, now, failure.code))
                if failure.stop or consecutive_failures >= 2:
                    pause = due if failure.stop and not failure.permanent else failed_at + 60
                    if failure.code in ("http_401", "http_403"):
                        # One credential covers the entire receiver. Preserve the two
                        # initial recovery probes, then back off across jobs/restarts.
                        denied = 0
                        for entry in db.execute(
                            "SELECT outcome FROM attempts ORDER BY rowid DESC LIMIT 10"
                        ):
                            if entry[0] not in ("http_401", "http_403"):
                                break
                            denied += 1
                        if denied >= 3:
                            pause = max(pause, failed_at + min(21600, 300 * 2 ** (denied - 3)))
                    db.execute("UPDATE config SET paused=max(paused,?)", (pause,))
                    return
            else:
                db.execute(
                    """UPDATE jobs SET state=?,receipt=?,due=0,
                     reason=NULL,confirmed=? WHERE fingerprint=?""",
                    (state, json.dumps(receipt), clock(), fp),
                )
                db.execute("INSERT INTO attempts VALUES(?,?,?)", (fp, now, state))


def record_scan(db: sqlite3.Connection, scan: Json) -> None:
    """Only invoked with a real collector result. Starting the relay is not a scan."""
    now = time.time()
    start, end = (timestamp(scan[k]) for k in ("started_at", "finished_at"))
    count, accounts = scan["fetched_count"], scan["accounts_scanned"]
    if (
        not start <= end <= now + 300
        or type(count) is not int
        or count < 0
        or type(accounts) is not int
        or accounts < 1
        or scan["status"] not in ("success", "not_modified", "failed")
    ):
        raise ValueError("invalid scan")
    status = scan["status"]
    # This file is also shipped on its own. Match the two Muse clients without
    # importing the backend or copying any per-account data into the ledger.
    expected, returned = scan.get("account_key"), scan.get("returned_account_key")
    captured = scan.get("observed_at_epoch")
    code = None
    if status == "failed" or scan.get("error_code"):
        code = scan.get("error_code")
        if code not in ("auth_required", "platform_blocked", "rate_limited_429", "browser_timeout"):
            code = "collection_failed"
    elif scan.get("authenticated") is False:
        code = "login_invalid"
    elif scan.get("response_ok") is False:
        code = "response_failed"
    elif returned and returned != expected:
        code = "account_mismatch"
    elif not -60 <= now - end <= 3600:
        code = "stale_scan"
    elif captured is not None and (
        type(captured) not in (int, float) or not 0 < captured < 253402300800
    ):
        code = "unverified_scan"
    elif captured is not None and (not -60 <= now - captured <= 3600 or captured > end + 60):
        code = "stale_scan"
    elif (not count or any(k in scan for k in (
        "authenticated", "response_ok", "complete", "reported_count", "observed_at_epoch",
    ))) and (
        accounts != 1 or not isinstance(expected, str)
        or not re.fullmatch(r"instagram:[a-z0-9_.]{1,30}", expected) or expected != returned
        or scan.get("authenticated") is not True or scan.get("response_ok") is not True
        or scan.get("complete") is not True or type(scan.get("reported_count")) is not int
        or scan["reported_count"] != count or captured is None
        or (not count and scan.get("empty_verified") is not True)
    ):
        code = "unverified_scan"

    assessment = "observed" if count else "quiet"
    if code:
        assessment = {"unverified_scan": "unverified", "stale_scan": "stale"}.get(code, "failed")
        status, count = "failed", 0
    elif not count:
        status = "not_modified"
    if captured is not None and type(captured) in (int, float) and 0 < captured < 253402300800:
        end = min(captured, end)
    body = {
        "source_id": SOURCE,
        "started_at": datetime.fromtimestamp(min(start, end), UTC).isoformat(),
        "finished_at": datetime.fromtimestamp(end, UTC).isoformat(),
        "fetched_count": count,
        "status": status,
        "checkpoint": {"accounts_scanned": 0 if code else accounts, "scan_assessment": assessment},
        "error_code": code,
    }
    fp = digest(body)
    with db:
        # Re-reading the same scan file after its freshness window expires
        # must not rewrite an existing job or create a second heartbeat.
        if code == "stale_scan" and db.execute(
            "SELECT 1 FROM jobs WHERE entity='scan' AND observed=?", (end,)
        ).fetchone():
            return
        db.execute(
            """INSERT INTO jobs(fingerprint,entity,observed,state,body)
            VALUES(?,?,?,'queued',?) ON CONFLICT(fingerprint) DO NOTHING""",
            (fp, "scan", end, json.dumps(body)),
        )


def acknowledge(source: Path, db: sqlite3.Connection, row: Json) -> bool:
    """Opt-in, compare-and-set only this revision. No global scan cursor."""
    confirmed = db.execute(
        """SELECT confirmed FROM jobs WHERE fingerprint=?
        AND state='published' AND receipt IS NOT NULL""",
        (row["fingerprint"],),
    ).fetchone()
    if not confirmed:
        return False
    with (
        closing(
            sqlite3.connect(source.resolve(strict=True).as_uri() + "?mode=rw", uri=True)
        ) as src,
        src,
    ):
        src.execute("BEGIN IMMEDIATE")
        current = src.execute(
            """SELECT payload_json FROM outbox WHERE id=?
            AND event_id=? AND content_hash=? AND idempotency_key=? AND status='queued'""",
            (row["row"], row["event"]["event_id"], *identity(row["event"])),
        ).fetchone()
        if not current or digest(parse(json.loads(current[0]))) != row["fingerprint"]:
            return False
        stamp = datetime.fromtimestamp(confirmed[0], UTC).isoformat()
        src.execute(
            "UPDATE outbox SET status='sent',delivered_at=?,last_error=NULL WHERE id=?",
            (stamp, row["row"]),
        )
        return True


def metrics(db: sqlite3.Connection) -> Json:
    counts = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state"))
    total, success = db.execute(
        """SELECT count(*),sum(outcome='published') FROM attempts
        JOIN jobs USING(fingerprint) WHERE entity!='scan' AND at>=?""",
        (time.time() - 86400,),
    ).fetchone()
    return {
        "states": counts,
        "publication_attempts_24h": total,
        "published_per_attempt_24h": success / total if total else None,
        "last_publication": db.execute(
            "SELECT max(confirmed) FROM jobs WHERE state='published'"
        ).fetchone()[0],
        "deferred_until": db.execute("SELECT paused FROM config").fetchone()[0],
    }


def reconcile(
    source: Path,
    db: sqlite3.Connection,
    receiver: Receiver,
    tickets: dict[str, Json],
    *,
    scan: Json | None = None,
    ack_source: bool = False,
    refresh_reviews: Callable[[], dict[str, Json]] | None = None,
) -> Json:
    """One scheduled tick. Re-read the producer and reviews on every cycle, including retries."""
    rows = snapshot(source)
    stats: Json = {"invalid": sum("error" in r for r in rows), "stale": 0}
    # Resolve the whole snapshot before sending. Row order must not break a tie.
    by_entity: dict[str, list[tuple[float, Json]]] = {}
    for row in rows:
        if "error" in row:
            continue
        try:
            event = row["event"]
            observed = timestamp(event["last_checked_at"])
            if observed > time.time() + 300:
                raise ValueError("future evidence")
            by_entity.setdefault(event["event_id"], []).append((observed, row))
        except (TypeError, KeyError, ValueError):
            stats["invalid"] += 1
    current: set[str] = set()
    for group in by_entity.values():
        latest = max(t for t, _ in group)
        newest = [r for t, r in group if t == latest]
        stats["stale"] += len(group) - len(newest)
        fp = newest[0]["fingerprint"]
        if any(r["fingerprint"] != fp for r in newest):
            stats["invalid"] += len(newest)
            continue
        try:
            state = stage(db, newest[0]["event"], tickets.get(fp))
            if state == "stale":
                stats["stale"] += len(newest)
            elif state == "stale_or_conflicting":
                stats["invalid"] += len(newest)
            else:
                current.add(fp)
        except (TypeError, KeyError, ValueError):
            stats["invalid"] += len(newest)
    if scan is not None:
        record_scan(db, scan)
    # Never send a previously prepared revision once it disappears
    # from the producer queue or is replaced by a corrupt snapshot.
    flush(db, receiver, {k: v for k, v in tickets.items() if k in current})
    stats.update(metrics(db))
    if ack_source:
        # Publication can precede settlement by many polls. Check approval
        # again immediately before any opt-in write to the producer.
        active = refresh_reviews() if refresh_reviews else tickets
        stats["settled"] = stats["ack_held"] = 0
        for entry in rows:
            key = entry.get("fingerprint")
            if not key or key not in current:
                continue
            job = db.execute(
                "SELECT body FROM jobs WHERE fingerprint=? AND state='published'", (key,)
            ).fetchone()
            if job:
                if matches_review(active.get(key), key, json.loads(job["body"])):
                    stats["settled"] += int(acknowledge(source, db, entry))
                else:
                    stats["ack_held"] += 1
    return stats


def cycle(args: argparse.Namespace) -> int:
    stats = inventory(args.source)
    rows = snapshot(args.source)
    stats["fingerprints"] = [(r["row"], r.get("fingerprint")) for r in rows]
    stats["invalid"] = sum("error" in r for r in rows)
    if args.send:
        if (
            not args.ledger
            or args.source.resolve() == args.ledger.resolve()
            or (args.ledger.exists() and args.ledger.samefile(args.source))
        ):
            raise ValueError("require separate ledger")
        receiver = Receiver(os.environ["PADDOCK_API_BASE_URL"], os.environ["PADDOCK_MUSE_TOKEN"])

        def read_reviews() -> dict[str, Json]:
            tickets: dict[str, Json] = {}
            if args.tickets:
                for file in args.tickets.glob("*.json"):
                    ticket = json.loads(file.read_bytes())
                    fp = ticket["fingerprint"]
                    if fp in tickets and tickets[fp] != ticket:
                        raise ValueError("conflicting reviews")
                    tickets[fp] = ticket
            return tickets

        with closing(ledger(args.ledger, receiver.origin)) as db:
            result = reconcile(
                args.source,
                db,
                receiver,
                read_reviews(),
                refresh_reviews=read_reviews,
                scan=json.loads(args.scan.read_bytes()) if args.scan else None,
                ack_source=args.ack_source,
            )
            stats.update(result)
            if result.get("settled"):
                stats.update(inventory(args.source))
    print(json.dumps(stats, sort_keys=True), flush=True)
    unresolved = {"waiting_review", "backend_review", "retry", "queued", "blocked"}
    return (
        2
        if (
            stats["invalid"]
            or stats.get("ack_held")
            or stats["pending_analysis"]
            or any(s in unresolved for s in stats.get("states", {}))
        )
        else 0
    )


def input_stamp(paths: tuple[Path, ...]) -> tuple[tuple[int, int, int] | None, ...]:
    """Cheap local hints only. Actual reads, reviews and cooldowns still run in cycle()."""
    result: list[tuple[int, int, int] | None] = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            result.append(None)
        else:
            result.append((stat.st_ino, stat.st_size, stat.st_mtime_ns))
    return tuple(result)


def retry_deadline(ledger_path: Path, deadline: float) -> float:
    """Wake at the first eligible retry, without moving any job or producer cooldown."""
    # Keep wall-clock eligibility in SQLite. Convert a single delay to monotonic
    # time only for sleeping. flush() rechecks eligibility after every wake.
    with closing(readonly(ledger_path)) as db:
        row = db.execute(
            """SELECT min(due), (SELECT paused FROM config LIMIT 1)
                 FROM jobs WHERE state IN ('queued','retry')
                    OR (state='blocked' AND reason IN ('http_401','http_403'))"""
        ).fetchone()
    if not row or row[0] is None:
        return deadline
    due = max(float(row[0]), float(row[1] or 0))
    if not math.isfinite(due):
        return deadline
    # Keep a short floor for a full batch with more than 25 jobs, and a small
    # guard against an early OS timer. A later retry never delays a normal scan.
    delay = max(0.5, due - time.time() + 0.025)
    return min(deadline, time.monotonic() + delay)


def wait_for_input(
    paths: tuple[Path, ...], before: tuple[tuple[int, int, int] | None, ...], deadline: float
) -> None:
    # Sample before reconciliation so a commit during a busy cycle cannot be lost.
    # Coalesce bursts. Never busy-loop or hold a DB connection while idle.
    if not paths:
        time.sleep(max(1.0, deadline - time.monotonic()))
        return
    time.sleep(0.5)
    while (remaining := deadline - time.monotonic()) > 0:
        if input_stamp(paths) != before:
            return
        time.sleep(min(0.25, remaining))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--tickets", type=Path)
    parser.add_argument("--scan", type=Path)
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--ack-source", action="store_true")
    parser.add_argument(
        "--interval", type=int, help="Repeat every N seconds (15..3600), Ctrl-C stops."
    )
    parser.add_argument(
        "--wake-on-change", action="store_true",
        help="Check local queue/WAL, atomic ticket replacements and scan file between ticks.",
    )
    args = parser.parse_args()
    if args.wake_on_change and args.interval is None:
        parser.error("--wake-on-change requires --interval")
    if args.interval is not None and not 15 <= args.interval <= 3600:
        parser.error("invalid interval")
    if args.ack_source and not args.send:
        parser.error("ACK requires explicit send mode")
    if args.interval is None:
        return cycle(args)
    inputs: tuple[Path, ...] = ()
    if args.wake_on_change:
        inputs = tuple(path for path in (
            args.source, Path(str(args.source) + "-wal"), args.tickets, args.scan
        ) if path is not None)
    while True:
        started = time.monotonic()
        before = input_stamp(inputs)
        deadline = started + args.interval
        try:
            cycle(args)
            if args.wake_on_change and args.send and args.ledger is not None:
                deadline = retry_deadline(args.ledger, deadline)
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            print(json.dumps({"error": type(exc).__name__}), flush=True)
        wait_for_input(inputs, before, deadline)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"error": type(exc).__name__}))
        raise SystemExit(1) from None
