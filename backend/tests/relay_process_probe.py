"""Explicit 60-second restart drill. Run with pytest -qs tests/relay_process_probe.py."""

import asyncio
import json
import os
import secrets
import socket
import sqlite3
import ssl
import sys
import time
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import Request, Response
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from scripts import muse_relay as relay
from scripts.review_muse import issue
from tests.conftest import SeedSourceFn
from tests.relay_support import cert, queued, seal
from tests.test_intelligence_relay import decision, fixture


async def test_three_processes(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    _, token = await seed_source(
        source_id=relay.SOURCE,
        allowed_hosts=["www.instagram.com"],
        tier=5,
        source_type="api",
        raw_token=secrets.token_hex(20),
    )
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    app = create_app(settings=settings, db_manager=db_manager)
    calls = []
    from collections.abc import Awaitable, Callable

    @app.middleware("http")
    async def lost_reply(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path == "/v1/observations" and request.method == "POST":
            assert response.status_code in (200, 202)
            calls.append(request.headers["idempotency-key"])
            if len(calls) == 1:
                return Response(status_code=503)
        return response

    raw = seal(dict(fixture(), event_type="pop-up"))
    ticket = issue(raw, decision(raw), secret.encode())
    reviews = tmp_path / "reviews"
    reviews.mkdir()
    (reviews / "signed.json").write_text(json.dumps(ticket))
    src = tmp_path / "producer.sqlite"
    path = tmp_path / "ledger.sqlite"
    queued(src, raw)
    with closing(sqlite3.connect(src)) as db:
        db.executescript("""
        CREATE TABLE accounts(username,last_read_at,last_read_status,last_read_count,anomaly_count);
        CREATE TABLE seen_posts(username,first_seen_at);
        CREATE TABLE candidates(status);""")
    pem, key = cert(tmp_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"https://127.0.0.1:{sock.getsockname()[1]}"
        client = relay.Receiver(base, token, ssl.create_default_context(cafile=str(pem)))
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
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"SYSTEMROOT", "PATH", "HOME", "TMPDIR", "TEMP", "TMP", "USERPROFILE", "LANG"}
        }
        env.update(
            PADDOCK_API_BASE_URL=base,
            PADDOCK_MUSE_TOKEN=token,
            SSL_CERT_FILE=str(pem),
            PYTHONUTF8="1",
        )

        async def run(expected: int) -> relay.Json:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "scripts.muse_relay",
                str(src),
                "--send",
                "--tickets",
                str(reviews),
                "--ledger",
                str(path),
                env=env,
                stdout=asyncio.subprocess.PIPE,
            )
            data, _ = await proc.communicate()
            assert proc.returncode == expected
            report: relay.Json = json.loads(data)
            print("worker", proc.pid, report["states"], "posts", len(calls), flush=True)
            return report

        try:
            async with asyncio.timeout(10):
                while not server.started:
                    assert not task.done()
                    await asyncio.sleep(0.02)
            started = time.monotonic()
            assert (await run(2))["states"] == {"retry": 1}
            (first,) = (await asyncio.to_thread(client.request, "/v1/events"))["items"]
            assert first["kind"] == "popup" and first["revision"] == 1
            assert (await run(2))["states"] == {"retry": 1} and len(calls) == 1
            with closing(relay.readonly(path)) as db:
                due = db.execute("SELECT due FROM jobs").fetchone()[0]
            await asyncio.sleep(max(0, due - time.time()) + 0.05)
            assert (await run(0))["states"] == {"published": 1}
            assert len(calls) == 2 and calls[0] == calls[1]
            assert (await asyncio.to_thread(client.request, "/v1/events"))["items"] == [first]
            assert len(relay.snapshot(src)) == 1
            print("restart_to_recovery_total_s", round(time.monotonic() - started, 3))
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)
