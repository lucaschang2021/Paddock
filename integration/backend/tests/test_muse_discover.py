"""Muse public export → read-only queue → real HTTPS API/PostgreSQL → optional simulator.

Only this test substitutes the checked public announcement for the private permalink.
The production verifier and app do not accept test controls.
"""

import asyncio
import json
import os
import secrets
import socket
import ssl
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
        with closing(relay.ledger(self.root / "relay.sqlite", self.remote.origin)) as db:
            stats = relay.reconcile(source, db, self.remote, tickets)
            if n == 1 and isinstance(self.remote, LostReply):
                assert stats["states"] == {"retry": 1}
                assert (
                    relay.reconcile(source, db, self.remote, tickets)["publication_attempts_24h"]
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
            if control:
                (root / "muse-ready").touch()
                await asyncio.wait_for(done.wait(), timeout=420)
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
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)
