"""Muse public export → read-only queue → real HTTPS API/PostgreSQL → optional simulator.

Only this test substitutes the checked public announcement for the private permalink.
The production verifier and app do not accept test controls.
"""

import asyncio
import json
import os
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from scripts import muse_relay as relay
from scripts.review_muse import Decision, issue
from tests.conftest import SeedSourceFn
from tests.relay_support import LostReply, cert, queued, seal

URL = "https://www.mymesra.com.my/promotions/fromtracktoyou/"
NOTE = "公众可入场，车手见面等部分环节仅限持证者"
EXPORT = "63ccdfb0960bb91b519c19910a56c407d785108f04ce3fc19a12ac4dd7ab1cc5"


def public_link(url: str) -> None:
    assert url == URL


class Harness:
    def __init__(self, root: Path, remote: relay.Receiver, key: bytes):
        self.root, self.remote, self.key = root, remote, key
        self.eid = ""
        self.n = 0
        self.worker: subprocess.Popen[bytes] | None = None

    def watch(self, pem: Path) -> None:
        assert self.remote.origin.startswith("https://127.0.0.1:")
        assert not isinstance(self.remote, LostReply)
        source = self.root / "queue.sqlite"
        with closing(sqlite3.connect(source)) as db:
            db.executescript("""
                CREATE TABLE accounts(username,last_read_at,last_read_status,
                    last_read_count,anomaly_count);
                CREATE TABLE seen_posts(username,first_seen_at);
                CREATE TABLE candidates(status);
                CREATE TABLE outbox(id INTEGER PRIMARY KEY,event_id TEXT,content_hash TEXT,
                    idempotency_key TEXT UNIQUE,status TEXT,attempts INTEGER DEFAULT 0,
                    payload_json TEXT,created_at TEXT,delivered_at TEXT,last_error TEXT);
            """)
        (self.root / "reviews").mkdir()
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"SYSTEMROOT", "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "USERPROFILE", "LANG"}
        }
        env.update(
            PADDOCK_API_BASE_URL=self.remote.origin,
            PADDOCK_MUSE_TOKEN=self.remote.token,
            SSL_CERT_FILE=str(pem),
            PYTHONUTF8="1",
        )
        with (self.root / "worker.log").open("wb") as log:
            self.worker = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "scripts.muse_relay",
                    str(source),
                    "--send",
                    "--tickets",
                    str(self.root / "reviews"),
                    "--wake-on-change",
                    "--interval",
                    "15",
                    "--ledger",
                    str(self.root / "relay.sqlite"),
                ],
                env=env,
                stdout=log,
            )
        limit = time.monotonic() + 10
        while not (self.root / "worker.log").stat().st_size:
            assert time.monotonic() < limit and self.worker.poll() is None
            time.sleep(0.05)

    def wait_for_delivery(self, ticket: relay.Json, n: int, *, rows: int = 1) -> None:
        assert self.worker
        pending = self.root / "pending"
        pending.write_text(json.dumps(ticket))
        pending.replace(self.root / "reviews" / "latest.json")
        # A real transient failure schedules the next attempt at least 60s
        # later. Let the unchanged relay recover; never edit the queue's clock.
        rehearsing = bool(os.environ.get("PADDOCK_SIMULATOR_CONTROL")
                          or os.environ.get("PADDOCK_REPLAY_RETRY") == "503")
        limit = time.monotonic() + (230 if rehearsing else 35)
        noted = -1
        while time.monotonic() < limit:
            assert self.worker.poll() is None
            with closing(relay.readonly(self.root / "relay.sqlite")) as db:
                stats = relay.metrics(db)
                if rehearsing and "retry" in stats["states"] and noted != stats["publication_attempts_24h"]:
                    noted = stats["publication_attempts_24h"]
                    failure = db.execute(
                        "SELECT reason FROM jobs WHERE state='retry' ORDER BY observed DESC LIMIT 1"
                    ).fetchone()
                    if failure:
                        print("RELAY_RETRY", n, failure[0], time.time_ns() // 1_000_000, flush=True)
                if "blocked" in stats["states"]:
                    break
                if stats["states"] == {"published": n}:
                    if rehearsing:
                        successes = db.execute(
                            "SELECT COUNT(*), COUNT(DISTINCT fingerprint) FROM attempts "
                            "WHERE outcome='published'"
                        ).fetchone()
                        assert tuple(successes) == (n, n)
                        assert n <= stats["publication_attempts_24h"] <= 3 * n
                        print("RELAY_ACK_MS", time.time_ns() // 1_000_000, n,
                              "attempts", stats["publication_attempts_24h"], flush=True)
                    else:
                        assert stats["publication_attempts_24h"] == n
            if stats["states"] == {"published": n}:
                assert len(relay.snapshot(self.root / "queue.sqlite")) == rows
                return
            time.sleep(0.2 if "retry" in stats["states"] else 0.05)
        with closing(relay.readonly(self.root / "relay.sqlite")) as db:
            reasons = db.execute(
                "SELECT state,reason,count(*) FROM jobs GROUP BY state,reason"
            ).fetchall()
        print("RELAY_UNCONFIRMED", n, [tuple(row) for row in reasons], flush=True)
        raise AssertionError(stats)

    def deliver(self, n: int) -> relay.Json:
        assert n == self.n + 1
        export = Path(__file__).parent / "fixtures" / "klcc-public.json"
        e = json.loads(export.read_bytes())
        assert relay.digest(e) == EXPORT
        # Test identity and observation clock. Revisions after 1 are fault injections.
        life = {1: "scheduled", 2: "postponed", 3: "cancelled"}[n]
        raw = seal(
            dict(
                event_id="evt-klcc-projection",
                event_name=e["title"],
                event_type=e["type"],
                source_account="public_projection",
                organizer="PETRONAS",
                country="Malaysia",
                city=e["city"],
                venue=e["venue"],
                start_datetime=e["local_start"] + "+08:00",
                end_datetime=None,
                timezone=e["timezone"],
                drivers=[],
                booking_status=e["booking_status"],
                booking_url=None,
                confidence="medium",
                verification_status="verified",
                event_status=life,
                first_seen_at="2026-12-12T17:14:15Z",
                last_checked_at=f"2026-12-12T17:14:1{n + 4}Z",
                post_url=e["official_page"],
                post_published_at=None,
            )
        )
        review = Decision(
            event_id=raw["event_id"],
            post_url=URL,
            announcement=URL,
            first_day=e["local_start"][:10],
            last_day=e["local_end_date"],
            time_scope="session_only",
            booking_status=e["booking_status"],
            fingerprint=relay.digest(raw),
            lifecycle=life,
            admission_note=NOTE,
        )
        with patch("scripts.prepare_muse_replay.validate_permalink", public_link):
            ticket = issue(raw, review, self.key)
        tickets = {relay.digest(raw): ticket}
        source = self.root / "queue.sqlite"
        start = time.perf_counter()
        queued(source, raw)
        if self.worker:
            self.wait_for_delivery(ticket, n)
            confirmed = time.perf_counter()
        else:
            with closing(relay.ledger(self.root / "relay.sqlite", self.remote.origin)) as db:
                stats = relay.reconcile(source, db, self.remote, tickets)
                if n == 1 and isinstance(self.remote, LostReply):
                    assert stats["states"] == {"retry": 1}
                    assert (
                        relay.reconcile(source, db, self.remote, tickets)[
                            "publication_attempts_24h"
                        ]
                        == 1
                    )
                    print("LOST_REPLY waiting for real backoff", flush=True)
                else:
                    assert stats["states"] == {"published": n}, stats
            if n == 1 and isinstance(self.remote, LostReply):
                with closing(relay.ledger(self.root / "relay.sqlite", self.remote.origin)) as db:
                    due = db.execute("SELECT due FROM jobs").fetchone()[0]
                    time.sleep(max(0, due - time.time()) + 0.05)
                    stats = relay.reconcile(source, db, self.remote, tickets)
                    assert stats["states"] == {"published": 1}
                    assert stats["publication_attempts_24h"] == 2
            confirmed = time.perf_counter()
            with closing(relay.ledger(self.root / "relay.sqlite", self.remote.origin)) as db:
                assert relay.reconcile(source, db, self.remote, tickets) == stats
        (item,) = self.remote.request("/v1/events")["items"]
        self.eid = self.eid or item["id"]
        assert item["id"] == self.eid and item["revision"] == n and item["lifecycle"] == life
        assert item["official_announcement_url"] == URL and item["booking_url"] is None
        assert item["booking_status"] == "closed" and item["booking_channel"] == NOTE
        assert item["starts_at"] is None and item["end_date"] == e["local_end_date"]
        self.n = n
        print(
            "CONFIRMED",
            self.eid,
            life,
            n,
            "queue_to_confirm_ms",
            round(1000 * (confirmed - start), 2),
            "dedupe_and_read_ms",
            round(1000 * (time.perf_counter() - confirmed), 2),
            flush=True,
        )
        return {"id": self.eid, "revision": n}


async def test_muse_discover(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    _, token = await seed_source(
        source_id=relay.SOURCE,
        allowed_hosts=["www.mymesra.com.my"],
        publisher="PETRONAS",
        tier=5,
        source_type="api",
        raw_token=secrets.token_hex(24),
    )
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    app = create_app(settings=settings, db_manager=db_manager)
    control = os.environ.get("PADDOCK_SIMULATOR_CONTROL")
    if control:
        root = Path(control)
        pem, key = root / "radar.crt", root / "radar.key"
    else:
        pem, key = cert(tmp_path)
    tls = ssl.create_default_context(cafile=str(pem))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 19443 if control else 0))
        base = f"https://127.0.0.1:{sock.getsockname()[1]}"
        receiver = LostReply if os.environ.get("PADDOCK_LOST_REPLY") == "1" else relay.Receiver
        harness = Harness(tmp_path, receiver(base, token, tls), secret.encode())
        done = asyncio.Event()
        lock = asyncio.Lock()

        @app.post("/test/advance/{revision}")
        async def advance(revision: int) -> relay.Json:
            async with lock:
                result = await asyncio.to_thread(harness.deliver, revision)
                if revision == 3:
                    done.set()
                return result

        server = uvicorn.Server(
            uvicorn.Config(
                app,
                access_log=False,
                log_level="warning",
                ssl_certfile=str(pem),
                ssl_keyfile=str(key),
            )
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    assert not task.done()
                    await asyncio.sleep(0.02)
            if os.environ.get("PADDOCK_AUTO_TICKS") == "1":
                await asyncio.to_thread(harness.watch, pem)
            if control:
                (root / "muse-ready").touch()
                await asyncio.wait_for(done.wait(), timeout=900)
                async with asyncio.timeout(120):
                    while not (root / "muse-done").exists():
                        await asyncio.sleep(0.2)
            else:
                async with httpx.AsyncClient(
                    base_url=base, verify=tls, trust_env=False, timeout=90
                ) as reader:
                    for n in (1, 2, 3):
                        response = await reader.post(f"/test/advance/{n}")
                        assert response.status_code == 200 and response.json()["revision"] == n
            assert harness.n == 3
            revisions = await asyncio.to_thread(
                harness.remote.request, "/v1/events/" + harness.eid + "/revisions"
            )
            assert len(revisions["items"]) == 3
        finally:
            if harness.worker and harness.worker.poll() is None:
                harness.worker.terminate()
                await asyncio.to_thread(harness.worker.wait, timeout=10)
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)
