"""Real isolated PG outbox and reviewed event import. Apple network is replaced."""

import asyncio
import hashlib
import json
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from paddock_service.apns_transport import PushResult
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from paddock_service.push_trial import PushTrial, alert_payload
from tests.conftest import SeedSourceFn
from tests.test_muse_booking_replay import inject_update
from tests.test_muse_direct import deliver, isolated_service, simulate_sender

PATH = "/v1/push/device"


def test_notification_only_uses_public_civil_dates_and_plain_display_fields() -> None:
    from datetime import date

    row: dict[str, Any] = {
        "event_id": "00000000-0000-4000-8000-000000000001", "display_revision": 7,
        "kind": "event_created", "locale": "zh-Hans", "title": "F1\nFan Day",
        "venue": "Meeting hall https://example.invalid/?access=hidden",
        "start_date": date(2027, 2, 18), "end_date": date(2027, 2, 18),
    }
    assert json.loads(alert_payload(row))["aps"]["alert"] == {
        "title": "新 F1 活动", "body": "F1 Fan Day", "subtitle": "2027-02-18",
    }
    row.update(end_date=date(2027, 2, 19), venue="Hall A")
    assert json.loads(alert_payload(row))["aps"]["alert"]["subtitle"] == "2027-02-18 – 2027-02-19"
    for bad in ("www.example.invalid", "user@host.invalid", "sms:123", "\u202ehidden"):
        row.update(title=bad, venue="Hall A", kind="event_postponed")
        assert json.loads(alert_payload(row))["aps"]["alert"] == {
            "title": "活动已延期", "body": "Hall A",
        }
    row.update(kind="event_created", locale="en", start_date=None, title="F1" * 2000)
    result = json.loads(alert_payload(row))["aps"]["alert"]
    assert "subtitle" not in result and len(result["body"]) < 130


class Recorder:
    def __init__(self) -> None:
        self.sends: list[tuple[bytes, str, str]] = []
        self.response = PushResult("accepted", "Accepted")
        self.started = asyncio.Event()
        self.gate = asyncio.Event()
        self.gate.set()
        self.closed = False

    async def send(
        self, token: str, payload: bytes, *, collapse_id: str, expiration: int, request_id: str
    ) -> PushResult:
        assert token and expiration >= time.time()
        self.sends.append((payload, request_id, collapse_id))
        self.started.set()
        await self.gate.wait()
        return self.response

    async def aclose(self) -> None:
        self.closed = True


def build(sender: Recorder, code: str, key: bytes) -> PushTrial:
    return PushTrial(
        sender,
        pairing_digest=hashlib.sha256(code.encode()).hexdigest(),
        sealed_key=key,
        until=int(time.time()) + 3600,
    )


@asynccontextmanager
async def client_for(
    manager: DatabaseManager, trial: PushTrial
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(Settings(environment="test", log_level="WARNING"), manager, push=trial)
    await trial.initialize(manager.engine)
    async with manager.engine.begin() as conn:
        await conn.execute(
            text("TRUNCATE paddock_push.device, paddock_push.pairing, paddock_push.pause CASCADE")
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://testserver"
    ) as client:
        yield client
    await trial.close()


def headers(code: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + secrets.token_hex(32), "X-Paddock-Pairing": code}


def body() -> dict[str, str]:
    return {"token": secrets.token_hex(32), "locale": "zh-Hans"}


async def test_no_trust_by_default(db_manager: DatabaseManager) -> None:
    default = create_app(Settings(environment="test"), db_manager)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=default), base_url="https://testserver"
    ) as c:
        assert (await c.post(PATH)).status_code == 404
    tr = build(Recorder(), secrets.token_urlsafe(), Fernet.generate_key())
    with pytest.raises(RuntimeError):
        create_app(Settings(environment="production"), db_manager, push=tr)
    for bad in ("localhost/live", "untrusted.invalid/test_test", "localhost/ok_test?host=x"):
        engine = create_async_engine("postgresql+asyncpg://" + bad)
        with pytest.raises(RuntimeError):
            await tr.initialize(engine)
        await engine.dispose()


async def test_one_use_pairing_rotation_revoke(db_manager: DatabaseManager) -> None:
    code, key = secrets.token_urlsafe(), Fernet.generate_key()
    tr = build(Recorder(), code, key)
    h, data = headers(code), body()
    async with client_for(db_manager, tr) as c:
        assert (await c.post(PATH, json=data)).status_code == 401
        assert (await c.post(PATH, json=data, headers=headers("incorrect"))).status_code == 403
        assert (await c.post(PATH, json={**data, "user": 1}, headers=h)).status_code == 422
        assert (await c.post(PATH, json={**data, "token": "abc"}, headers=h)).status_code == 422
        assert (await c.post("http://testserver" + PATH, json=data, headers=h)).status_code == 503
        assert (await c.post(PATH, json=data, headers=h)).status_code == 204
        assert (await c.post(PATH, json=data, headers=headers(code))).status_code == 403
        del h["X-Paddock-Pairing"]
        rotated = body()
        assert (await c.post(PATH, json=rotated, headers=h)).status_code == 204
        assert (await c.delete(PATH, headers=headers(code))).status_code == 204
        async with db_manager.engine.begin() as conn:
            row = (await conn.execute(text("SELECT * FROM paddock_push.device"))).one()
            assert rotated["token"] not in str(row) and h["Authorization"][7:] not in str(row)
            assert Fernet(key).decrypt(row.sealed).decode() == rotated["token"]
        assert (await c.delete(PATH, headers=h)).status_code == 204
        assert (await c.delete(PATH, headers=h)).status_code == 204
        assert (await c.post(PATH, json=data, headers=headers(code))).status_code == 403


async def publish_first(h: Any, directory: Path) -> None:
    inbox = directory / "push.json"
    digest = await simulate_sender(inbox)
    await asyncio.to_thread(deliver, h, inbox, digest)


async def test_alerts_follow_real_published_revisions_only(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    code, key, transport = secrets.token_urlsafe(), Fernet.generate_key(), Recorder()
    tr = build(transport, code, key)
    async with client_for(db_manager, tr) as c:
        assert (await c.post(PATH, headers=headers(code), json=body())).status_code == 204
        async with isolated_service(db_manager, seed_source, tmp_path) as (h, root):
            await publish_first(h, root)
            for n, kind in enumerate(("event_created", "event_postponed", "event_cancelled"), 1):
                if n > 1:
                    await asyncio.to_thread(
                        inject_update, h, n, "postponed" if n == 2 else "cancelled"
                    )
                await asyncio.gather(tr.enqueue(), tr.enqueue())
                statuses = await asyncio.gather(tr.send_one(), tr.send_one())
                assert sorted(str(s) for s in statuses) == ["None", "accepted"]
                assert len(transport.sends) == n
                raw, _, event = transport.sends[-1]
                data = json.loads(raw)
                assert data["event_id"] == event == transport.sends[0][2]
                assert data["revision"] == n and data["kind"] == kind
                assert "Munich" in data["aps"]["alert"]["body"] and b"https:" not in raw
                await tr.enqueue()
                assert await tr.send_one() is None


async def test_restart_blocking_backoff_and_lease_recovery(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    code, key, transport = secrets.token_urlsafe(), Fernet.generate_key(), Recorder()
    tr = build(transport, code, key)
    async with client_for(db_manager, tr) as c:
        h = headers(code)
        assert (await c.post(PATH, headers=h, json=body())).status_code == 204
        async with isolated_service(db_manager, seed_source, tmp_path) as (producer, root):
            await publish_first(producer, root)
            await tr.enqueue()
            transport.response = PushResult("retry", "TooManyRequests", 90)
            assert await tr.send_one() == "retry"
            restart = build(transport, code, key)
            await restart.initialize(db_manager.engine)
            assert await restart.send_one() is None
            async with db_manager.engine.begin() as conn:
                assert await conn.scalar(
                    text("SELECT due>now()+interval '80 seconds' FROM paddock_push.job")
                )
                await conn.execute(text("UPDATE paddock_push.job SET due=now()"))
            transport.response = PushResult("blocked", "InvalidProviderToken")
            assert await restart.send_one() == "blocked"
            assert transport.sends[0] == transport.sends[1]
            async with db_manager.engine.begin() as conn:
                await conn.execute(text("UPDATE paddock_push.job SET due=now()"))
            assert await tr.send_one() is None
            async with db_manager.engine.begin() as conn:
                await conn.execute(text("DELETE FROM paddock_push.pause"))
            transport.gate.clear()
            transport.started.clear()
            active = asyncio.create_task(tr.send_one())
            await asyncio.wait_for(transport.started.wait(), timeout=3)
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)
            assert await restart.send_one() is None
            async with db_manager.engine.begin() as conn:
                await conn.execute(text("UPDATE paddock_push.job SET due=now()"))
            transport.gate.set()
            transport.response = PushResult("accepted", "Accepted")
            assert await restart.send_one() == "accepted"
            assert len({x[1] for x in transport.sends}) == 1
            await restart.close()


async def test_no_backlog_stale_revision_or_revoking_rotated_install(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    code, key, transport = secrets.token_urlsafe(), Fernet.generate_key(), Recorder()
    tr = build(transport, code, key)
    async with client_for(db_manager, tr) as c:
        async with isolated_service(db_manager, seed_source, tmp_path) as (h, root):
            await publish_first(h, root)
            auth = headers(code)
            assert (await c.post(PATH, headers=auth, json=body())).status_code == 204
            await tr.enqueue()
            assert await tr.send_one() is None
            await asyncio.to_thread(inject_update, h, 2, "postponed")
            await tr.enqueue()
            await asyncio.to_thread(inject_update, h, 3, "cancelled")
            await tr.enqueue()
            assert await tr.send_one() == "invalid"
            assert not transport.sends
            transport.gate.clear()
            transport.response = PushResult("unregistered", "Unregistered")
            active = asyncio.create_task(tr.send_one())
            await asyncio.wait_for(transport.started.wait(), 3)
            assert (await c.post(PATH, headers=auth, json=body())).status_code == 204
            transport.gate.set()
            assert await active == "stale"
            async with db_manager.engine.begin() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM paddock_push.device")) == 1
                await conn.execute(text("UPDATE paddock_push.job SET due=now()"))
            assert await tr.send_one() == "unregistered"
            async with db_manager.engine.begin() as conn:
                assert await conn.scalar(text("SELECT count(*) FROM paddock_push.device")) == 0


async def test_registration_retry_during_delivery_does_not_resend(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    code, key, transport = secrets.token_urlsafe(), Fernet.generate_key(), Recorder()
    tr = build(transport, code, key)
    auth, device = headers(code), body()
    async with client_for(db_manager, tr) as c:
        assert (await c.post(PATH, headers=auth, json=device)).status_code == 204
        async with isolated_service(db_manager, seed_source, tmp_path) as (h, root):
            await publish_first(h, root)
            await tr.enqueue()
            transport.gate.clear()
            active = asyncio.create_task(tr.send_one())
            try:
                await asyncio.wait_for(transport.started.wait(), 3)
                device["locale"] = "en"
                assert (await c.post(PATH, headers=auth, json=device)).status_code == 204
                assert await tr.send_one() is None
            finally:
                transport.gate.set()
            assert await active == "accepted"
            await tr.enqueue()
            async with db_manager.engine.begin() as conn:
                await conn.execute(text("UPDATE paddock_push.job SET due=now()"))
                assert await conn.scalar(text("SELECT locale FROM paddock_push.device")) == "en"
            assert await tr.send_one() is None
            assert len(transport.sends) == 1


async def test_registration_straddling_deadline_cannot_repopulate(
    db_manager: DatabaseManager,
) -> None:
    code = secrets.token_urlsafe()
    tr = build(Recorder(), code, Fernet.generate_key())
    auth = headers(code)
    content = json.dumps(body()).encode()
    auth.update({"Content-Type": "application/json", "Content-Length": str(len(content))})

    async def slow_body() -> AsyncIterator[bytes]:
        yield content[:3]
        tr.until = 1
        await tr.enqueue()
        yield content[3:]

    async with client_for(db_manager, tr) as client:
        truncated = await client.post(PATH, headers=auth, content=content[:-1])
        assert truncated.status_code == 400
        extra = await client.post(PATH, headers=auth, content=content + b" ")
        assert extra.status_code == 413
        late = await client.post(PATH, headers=auth, content=slow_body())
        assert late.status_code == 410
        async with db_manager.engine.begin() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM paddock_push.device")) == 0
            assert await conn.scalar(text("SELECT count(*) FROM paddock_push.pairing")) == 0


async def test_expiry_stops_send_and_forgets_tokens(db_manager: DatabaseManager) -> None:
    code, key = secrets.token_urlsafe(), Fernet.generate_key()
    tr = build(Recorder(), code, key)
    async with client_for(db_manager, tr) as c:
        auth = headers(code)
        assert (await c.post(PATH, headers=auth, json=body())).status_code == 204
        tr.until = 1
        assert (await c.post(PATH, headers=auth, json=body())).status_code == 410
        await tr.enqueue()
        assert await tr.send_one() is None
        async with db_manager.engine.begin() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM paddock_push.device")) == 0
