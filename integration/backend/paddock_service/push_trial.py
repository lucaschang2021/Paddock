"""Opt-in Apple sandbox only. A companion outbox for an isolated PostgreSQL trial.

No production migration or change to the canonical event schema. The notification
ledger is authoritative. Overlapping reads tolerate late commits and restarts.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from paddock_service.apns_transport import PushResult
from paddock_service.trial_wakeup import TrialWakeup, isolated

_log = logging.getLogger(__name__)
_TOPIC = "app.paddock.ios"
_TITLES = {
    "event_created": ("新 F1 活动", "新 F1 活動", "New F1 event"),
    "event_postponed": ("活动已延期", "活動已延期", "Event postponed"),
    "event_cancelled": ("活动已取消", "活動已取消", "Event cancelled"),
    "schedule_revised": ("活动时间或场地有变", "活動時間或場地有變", "Event details changed"),
    "booking_opened": ("活动预约已开放", "活動預約已開放", "Booking is open"),
    "booking_reopened": ("重新开放预约", "重新開放預約", "Booking has reopened"),
}
_SCHEMA = (
    "CREATE SCHEMA IF NOT EXISTS paddock_push",
    """CREATE TABLE IF NOT EXISTS paddock_push.pairing (
         digest text PRIMARY KEY, used_at timestamptz NOT NULL DEFAULT clock_timestamp())""",
    """CREATE TABLE IF NOT EXISTS paddock_push.device (
         owner text PRIMARY KEY, token_id text NOT NULL UNIQUE, sealed bytea NOT NULL,
         locale text NOT NULL, since timestamptz NOT NULL DEFAULT clock_timestamp(),
         updated timestamptz NOT NULL DEFAULT clock_timestamp(), generation uuid NOT NULL
         DEFAULT gen_random_uuid())""",
    """CREATE TABLE IF NOT EXISTS paddock_push.job (
         id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
         owner text NOT NULL REFERENCES paddock_push.device(owner) ON DELETE CASCADE,
         event_id uuid NOT NULL, revision integer NOT NULL, kind text NOT NULL,
         status text NOT NULL DEFAULT 'ready', attempts integer NOT NULL DEFAULT 0,
         due timestamptz NOT NULL DEFAULT clock_timestamp(), lease uuid,
         expires timestamptz NOT NULL, UNIQUE (owner, event_id, revision))""",
    """CREATE INDEX IF NOT EXISTS push_pending ON paddock_push.job (due)
        WHERE status IN ('ready','retry','sending')""",
    """CREATE TABLE IF NOT EXISTS paddock_push.pause (
         singleton boolean PRIMARY KEY CHECK(singleton), reason text NOT NULL,
         paused_at timestamptz NOT NULL DEFAULT clock_timestamp())""",
)

# Keep the triggering revision as the dedupe key, enrollment cutoff and expiry
# anchor. A title edit can update the rendered card but must not erase a pending
# alert or resurrect one already delivered. Check every intermediate revision:
# comparing just the endpoints could replay a cancellation after a reopening.
_STILL_CURRENT = """
r.revision <= e.current_revision
AND NOT EXISTS (
  SELECT 1 FROM paddock.event_revision newer
  WHERE newer.event_id=r.event_id
    AND newer.revision>r.revision AND newer.revision<=e.current_revision
    AND (newer.decided_by='admin-withdraw' OR newer.conflict_evidence<>'[]'::jsonb
      OR (newer.kind,newer.activity_category,newer.lifecycle,newer.start_date,newer.end_date,
          newer.starts_at,newer.ends_at,newer.time_zone,newer.location,newer.venue,newer.region,
          newer.booking_status,newer.booking_at,newer.booking_channel,newer.booking_url)
      IS DISTINCT FROM
         (r.kind,r.activity_category,r.lifecycle,r.start_date,r.end_date,
          r.starts_at,r.ends_at,r.time_zone,r.location,r.venue,r.region,
          r.booking_status,r.booking_at,r.booking_channel,r.booking_url))
)
"""

# One bounded lookup instead of scanning the notification ledger per timer,
# subscriber or connected phone. This cursor is an in-process optimisation.
_QUEUE_STATE = """
SELECT EXISTS(SELECT FROM paddock_push.device) AS active,
       EXISTS(SELECT FROM paddock_push.pause) AS paused,
       COALESCE((SELECT max(seq) FROM paddock.event_notification),0) AS head,
       (SELECT extract(epoch FROM min(due)-clock_timestamp())
        FROM paddock_push.job WHERE status IN ('ready','retry','sending')) AS delay
"""

_ENQUEUE = f"""
WITH changes AS (
  SELECT DISTINCT ON (n.event_id)
    n.event_id, n.revision, n.notification_type AS kind, n.created_at
  FROM paddock.event_notification n
  JOIN paddock.event e ON e.id=n.event_id
  JOIN paddock.event_revision r ON r.event_id=n.event_id AND r.revision=n.revision
  LEFT JOIN paddock.event_revision old
    ON old.event_id=n.event_id AND old.revision=n.revision-1
  WHERE n.seq <= :head
    AND n.created_at > now()-interval '6 hours' AND n.created_at <= clock_timestamp()
    AND (:audit OR n.event_id IN (
      SELECT event_id FROM paddock.event_notification
      WHERE seq > :since AND seq <= :head
    ))
    AND r.decided_by <> 'admin-withdraw'
    AND r.kind <> 'race_weekend' AND r.activity_category <> 'race_weekend'
    AND r.conflict_evidence = '[]'::jsonb
    AND ({_STILL_CURRENT})
    AND (
      (n.notification_type='event_cancelled' AND r.lifecycle='cancelled') OR
      (n.notification_type='event_postponed' AND r.lifecycle='postponed') OR
      (r.lifecycle='scheduled' AND (
        (n.notification_type='event_created' AND r.revision=1) OR
        (n.notification_type IN ('booking_opened','booking_reopened')
          AND r.booking_status IN ('open','reopened') AND r.booking_url LIKE 'https://%') OR
        (n.notification_type='schedule_revised' AND old.revision IS NOT NULL
          AND (old.lifecycle,old.start_date,old.end_date,old.starts_at,old.ends_at,
               old.time_zone,old.location,old.venue,old.region)
           IS DISTINCT FROM
              (r.lifecycle,r.start_date,r.end_date,r.starts_at,r.ends_at,
               r.time_zone,r.location,r.venue,r.region))
      )))
  ORDER BY n.event_id, CASE n.notification_type
    WHEN 'event_cancelled' THEN 1 WHEN 'event_postponed' THEN 2
    WHEN 'booking_reopened' THEN 3 WHEN 'booking_opened' THEN 4
    WHEN 'schedule_revised' THEN 5 ELSE 6 END, n.seq DESC
)
INSERT INTO paddock_push.job(owner,event_id,revision,kind,expires)
SELECT d.owner,c.event_id,c.revision,c.kind,c.created_at+interval '6 hours'
FROM changes c JOIN paddock_push.device d ON c.created_at >= d.since
ON CONFLICT (owner,event_id,revision) DO NOTHING
"""
_CLAIM = f"""
WITH ready AS (
 SELECT j.id FROM paddock_push.job j
 WHERE j.status IN ('ready','retry','sending') AND j.due<=clock_timestamp()
 AND NOT EXISTS(SELECT 1 FROM paddock_push.pause)
 ORDER BY j.due,j.id LIMIT 1 FOR UPDATE SKIP LOCKED
), claimed AS (
 UPDATE paddock_push.job j SET status='sending', attempts=attempts+1,
   lease=gen_random_uuid(),due=clock_timestamp()+interval '60 seconds'
 FROM ready WHERE j.id=ready.id RETURNING j.*
)
SELECT c.*,d.sealed,d.locale,d.updated,d.generation,shown.title,shown.location,shown.venue,
       shown.time_zone,shown.start_date,shown.end_date,shown.ends_at,shown.decided_by,
       shown.revision AS display_revision,e.current_revision
FROM claimed c JOIN paddock_push.device d ON d.owner=c.owner
LEFT JOIN paddock.event e ON e.id=c.event_id
LEFT JOIN paddock.event_revision r ON r.event_id=c.event_id AND r.revision=c.revision
LEFT JOIN paddock.event_revision shown
  ON shown.event_id=c.event_id AND shown.revision=e.current_revision AND ({_STILL_CURRENT})
"""


class Sender(Protocol):
    async def send(
        self, token: str, payload: bytes, *, collapse_id: str, expiration: int, request_id: str
    ) -> PushResult: ...
    async def aclose(self) -> None: ...


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _visible(job: Mapping[str, Any], now: datetime) -> bool:
    if (
        job["expires"] <= now
        or job["display_revision"] != job["current_revision"]
        or not job["title"]
        or job["decided_by"] == "admin-withdraw"
    ):
        return False
    if job["kind"] in ("event_cancelled", "event_postponed"):
        return True
    if job["ends_at"]:
        return bool(job["ends_at"] > now)
    last_day = job["end_date"] or job["start_date"]
    if not last_day:
        return True
    try:
        return bool(last_day >= now.astimezone(ZoneInfo(job["time_zone"] or "UTC")).date())
    except (ValueError, ZoneInfoNotFoundError):
        return False


_CONTACT = re.compile(
    r"(?:@|://|www\.|(?:mailto|tel|data|sms|javascript):|"
    r"(?:[\w-]+\.)+[a-z]{2,}\b|[\u202a-\u202e\u2066-\u2069])", re.I,
)


def _public_label(text: str | None) -> str:
    if not text or _CONTACT.search(text):
        return ""
    line = " ".join(text.split())
    return line if len(line) <= 110 else line[:109] + "…"


def alert_payload(job: Mapping[str, Any]) -> bytes:
    """Only public display text and navigation identifiers. Never put a URL in a push."""
    event = str(UUID(str(job["event_id"])))
    kind = job["kind"]
    language = ("zh-Hans", "zh-Hant", "en").index(job["locale"])
    title = _public_label(job["title"])
    place = _public_label(job["venue"] or job["location"])
    summary = " · ".join(part for part in (title, place) if part)
    alert = {"title": _TITLES[kind][language]}
    if summary:
        alert["body"] = summary
    # Civil dates are already in the venue's calendar. Don't invent
    # midnight, use the article time, or repeat a withdrawn schedule.
    first, last = job.get("start_date"), job.get("end_date")
    if first and kind not in {"event_cancelled", "event_postponed"}:
        alert["subtitle"] = first.isoformat()
        if last and last > first:
            alert["subtitle"] += " – " + last.isoformat()
    payload = {
        "aps": {
            "alert": alert,
            "thread-id": event,
            "sound": "default",
        },
        "event_id": event,
        "revision": job["display_revision"],
        "kind": kind,
        "paddock": 1,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()


class PushTrial:
    """One service per trial. Caller supplies the transport, deadline and enrollment capability."""

    def __init__(
        self, sender: Sender, *, sealed_key: bytes, pairing_digest: str, until: int
    ) -> None:
        if not re.fullmatch(r"[a-f0-9]{64}", pairing_digest):
            raise ValueError("invalid trial pairing digest")
        if not time.time() < until <= time.time() + 7 * 86400:
            raise ValueError("trial deadline must be within seven days")
        self.sender = sender
        self.cipher = Fernet(sealed_key)
        self.pairing_digest = pairing_digest
        self.until = until
        self.dirty = asyncio.Event()
        self.worker: asyncio.Task[None] | None = None
        self.listener: TrialWakeup | None = None
        self.stopping = False
        self.on_pause: Callable[[str, datetime], None] | None = None
        self._head: int | None = None
        self._audit_at = 0.0
        self._enrollment = 0
        self.db: AsyncEngine
        self.started = False

    async def initialize(self, engine: AsyncEngine) -> None:
        url = engine.url
        if not isolated(url):
            raise RuntimeError("push rehearsal requires disposable loopback PostgreSQL")
        self.db = engine
        async with engine.begin() as conn:
            await conn.execute(text("SELECT pg_advisory_xact_lock(14051926)"))
            for ddl in _SCHEMA:
                await conn.execute(text(ddl))
            if self.on_pause:
                pause = (
                    await conn.execute(
                        text("SELECT reason, paused_at FROM paddock_push.pause WHERE singleton")
                    )
                ).first()
                if pause is not None:
                    self.on_pause(pause.reason, pause.paused_at)
        self.stopping = False
        self._head = None
        self.started = True

    async def start(self, engine: AsyncEngine, hint: Callable[[], None] | None = None) -> None:
        await self.initialize(engine)

        def wake() -> None:
            self.dirty.set()
            if hint:
                hint()

        self.listener = TrialWakeup(engine.url, wake, self.until)
        self.listener.start()
        self.worker = asyncio.create_task(self.run())

    async def close(self) -> None:
        # Stop taking leases first. Give an in-flight provider request and its
        # receipt transaction time to complete before falling back to recovery.
        self.stopping = True
        self.dirty.set()
        if self.listener:
            await self.listener.close()
            self.listener = None
        if self.worker:
            worker, self.worker = self.worker, None
            _, pending = await asyncio.wait(
                {worker}, timeout=max(0, min(17, self.until - time.time()))
            )
            if pending:
                worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
        self.started = False
        await self.sender.aclose()

    def install(self, app: FastAPI) -> None:
        if app.state.settings.environment != "test":
            raise RuntimeError("push rehearsal is test only")
        app.add_api_route(
            "/v1/push/device", self.device, methods=["POST", "DELETE"], include_in_schema=False
        )

    async def device(self, request: Request) -> Response:
        if not self.started or request.url.scheme != "https":
            raise HTTPException(status_code=503)
        header = request.headers.get("authorization", "")
        if not re.fullmatch(r"Bearer [0-9a-f]{64}", header):
            raise HTTPException(status_code=401)
        owner = _digest(header[7:])
        response = Response(status_code=204, headers={"Cache-Control": "no-store"})
        if request.method == "DELETE":
            async with self.db.begin() as conn:
                await conn.execute(text("SELECT pg_advisory_xact_lock(14051927)"))
                await conn.execute(
                    text("DELETE FROM paddock_push.device WHERE owner=:owner"), {"owner": owner}
                )
            return response
        if time.time() >= self.until:
            raise HTTPException(status_code=410)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(status_code=415)
        length = request.headers.get("content-length", "")
        if not re.fullmatch("[0-9]{1,4}", length) or int(length) > 2048:
            raise HTTPException(status_code=413)
        # Read the bounded request before holding a database connection or lock.
        try:
            raw = bytearray()
            async with asyncio.timeout(8):
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > int(length):
                        raise HTTPException(status_code=413)
                    raw.extend(chunk)
            if len(raw) != int(length):
                raise HTTPException(status_code=400)
            data = json.loads(raw)
        except TimeoutError:
            raise HTTPException(status_code=408) from None
        except (ValueError, RecursionError):
            raise HTTPException(status_code=422) from None
        if (
            not isinstance(data, dict)
            or set(data) != {"token", "locale"}
            or data["locale"] not in ("zh-Hans", "zh-Hant", "en")
            or not isinstance(data["token"], str)
            or not re.fullmatch(r"(?:[0-9a-f]{2}){16,256}", data["token"])
        ):
            raise HTTPException(status_code=422)
        async with self.db.begin() as conn:
            # Serialize pairing, rotation and expiry. Check again after waiting.
            await conn.execute(text("SELECT pg_advisory_xact_lock(14051927)"))
            if time.time() >= self.until:
                raise HTTPException(status_code=410)
            known = await conn.scalar(
                text("SELECT 1 FROM paddock_push.device WHERE owner=:owner"), {"owner": owner}
            )
            if not known:
                code = request.headers.get("x-paddock-pairing", "")
                if not (
                    re.fullmatch(r"[a-zA-Z0-9_-]{20,64}", code)
                    and hmac.compare_digest(_digest(code), self.pairing_digest)
                ):
                    raise HTTPException(status_code=403)
                used = await conn.scalar(
                    text("""
                    INSERT INTO paddock_push.pairing(digest) VALUES(:digest)
                    ON CONFLICT DO NOTHING RETURNING 1"""),
                    {"digest": self.pairing_digest},
                )
                if not used:
                    raise HTTPException(status_code=403)
            token = data["token"]
            token_id = _digest(token)
            if await conn.scalar(
                text("""
                SELECT 1 FROM paddock_push.device WHERE token_id=:token AND owner<>:owner"""),
                {"token": token_id, "owner": owner},
            ):
                raise HTTPException(status_code=409)
            await conn.execute(
                text("""
                INSERT INTO paddock_push.device AS current(owner,token_id,sealed,locale)
                  VALUES(:owner,:token_id,:sealed,:locale)
                ON CONFLICT(owner) DO UPDATE SET token_id=EXCLUDED.token_id,
                  sealed=EXCLUDED.sealed,locale=EXCLUDED.locale,updated=clock_timestamp(),
                  generation=CASE WHEN current.token_id=EXCLUDED.token_id
                    THEN current.generation ELSE gen_random_uuid() END"""),
                {
                    "owner": owner,
                    "token_id": token_id,
                    "locale": data["locale"],
                    "sealed": self.cipher.encrypt(token.encode()),
                },
            )
        if not known:
            self._enrollment += 1
            self._head = None
        self.dirty.set()
        return response

    async def enqueue(self) -> float:
        """Return seconds to the next lease, zero when work could be ready."""
        since, generation = self._head, self._enrollment
        async with self.db.begin() as conn:
            if time.time() >= self.until:
                # The trial schema contains only opt-in test devices. Revoke and forget them.
                await conn.execute(text("SELECT pg_advisory_xact_lock(14051927)"))
                await conn.execute(text("DELETE FROM paddock_push.device"))
                return 10.0
            state = (await conn.execute(text(_QUEUE_STATE))).one()
            if not state.active or state.paused:
                self._head = None
                return 10.0
            head = int(state.head)
            audit = since is None or head < since or time.monotonic() >= self._audit_at
            delay = 10.0 if state.delay is None else max(0.0, min(float(state.delay), 10.0))
            if not audit and head == since:
                return delay
            if audit:
                await conn.execute(
                    text("DELETE FROM paddock_push.job WHERE expires<now()-interval '1 day'")
                )
            # Recheck the history of affected events, not only their last
            # notification. A title-only edit may follow a pending cancellation.
            if head:
                await conn.execute(
                    text(_ENQUEUE), {"since": since or 0, "head": head, "audit": audit}
                )
        # Never move past a rolled-back insert. A registration racing this
        # transaction needs its own read. Restart also begins with a full audit.
        if generation == self._enrollment:
            self._head = head
            if audit:
                self._audit_at = time.monotonic() + 300
        return 0.0 if head else delay

    async def send_one(self) -> str | None:
        if self.stopping or time.time() >= self.until:
            return None
        async with self.db.begin() as conn:
            row = (await conn.execute(text(_CLAIM))).mappings().first()
        if row is None:
            return None
        args = {
            "id": row["id"],
            "lease": row["lease"],
            "owner": row["owner"],
            "generation": row["generation"],
        }
        job = dict(row)
        now = datetime.now(UTC)
        expiration = min(self.until, int(job["expires"].timestamp()))
        if not _visible(job, now) or expiration <= now.timestamp() or job["attempts"] > 6:
            result = PushResult("invalid", "Superseded")
        else:
            try:
                token = self.cipher.decrypt(job["sealed"]).decode("ascii")
                result = await self.sender.send(
                    token,
                    alert_payload(job),
                    collapse_id=str(job["event_id"]),
                    expiration=expiration,
                    request_id=str(job["id"]),
                )
            except InvalidToken:
                result = PushResult("blocked", "TrialStorageKey")
            except (TimeoutError, OSError):
                result = PushResult("retry", "Unavailable")
        status = result.disposition
        delay = max(result.retry_after, min(900, 2 ** job["attempts"]) + secrets.randbelow(5))
        if status == "retry" and (job["attempts"] >= 6 or time.time() + delay >= expiration):
            status = "invalid"
        async with self.db.begin() as conn:
            # A late reply cannot revoke a new installation or complete another worker's lease.
            registration = await conn.scalar(
                text("""
                SELECT d.updated FROM paddock_push.job j JOIN paddock_push.device d USING (owner)
                WHERE j.id=:id AND j.lease=:lease AND d.generation=:generation
                FOR UPDATE OF d,j"""),
                args,
            )
            if registration is None:
                return "stale"
            if status == "unregistered":
                invalidation = result.invalidated_at_ms
                if (
                    invalidation is None
                    or datetime.fromtimestamp(invalidation / 1000, UTC) >= registration
                ):
                    await conn.execute(
                        text("""
                        DELETE FROM paddock_push.device WHERE owner=:owner
                        AND generation=:generation"""),
                        args,
                    )
                    return status
                status = "invalid"
            paused_at = None
            if status == "blocked":
                paused_at = await conn.scalar(
                    text("""
                    INSERT INTO paddock_push.pause(singleton,reason) VALUES(true,:reason)
                    ON CONFLICT DO NOTHING RETURNING paused_at"""),
                    {"reason": result.reason},
                )
            await conn.execute(
                text("""
                UPDATE paddock_push.job SET status=:status, lease=NULL,
                    due=clock_timestamp()+make_interval(secs=>:delay)
                WHERE id=:id AND lease=:lease"""),
                {**args, "status": "retry" if status == "blocked" else status, "delay": delay},
            )
        if paused_at is not None and self.on_pause:
            self.on_pause(result.reason, paused_at)
        return status

    async def run(self) -> None:
        while not self.stopping:
            self.dirty.clear()
            wait = 10.0
            try:
                delay = await self.enqueue()
                if time.time() >= self.until:
                    return
                if delay > 0:
                    wait = delay
                else:
                    for i in range(32):
                        if await self.send_one() in (None, "blocked"):
                            # SKIP LOCKED may return nothing while another
                            # worker commits. Never hot-loop on a held lease.
                            wait = 0.25 if i == 0 else 0.1
                            break
                    else:
                        self.dirty.set()
            except Exception:
                _log.warning("push_trial_iteration_failed")
            if self.stopping:
                break
            try:
                await asyncio.wait_for(
                    self.dirty.wait(), max(0.1, min(wait, self.until - time.time()))
                )
            except TimeoutError:
                pass
