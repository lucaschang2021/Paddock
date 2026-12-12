"""Offline replay of a retained first-party capture via the actual Muse sender + local HTTP."""

import asyncio
import json
import os
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import pytest
import uvicorn
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from acquirers import DEFAULT_CAPTURES_PATH, load_and_verify_non_race_captures
from acquirers.instagram.muse_cloud_client import MuseCloudClient, MuseCloudConfig, MuseEventPayload
from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.main import create_app
from paddock_service.schemas import FactsIn
from scripts.check_muse_publication import PublicationError, check_publication, validate_permalink
from tests.conftest import SeedSourceFn


async def test_muse_to_public_reader(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    capture = next(
        row
        for row in load_and_verify_non_race_captures(DEFAULT_CAPTURES_PATH)
        if row.source_id == "mclaren-fan-events"
    )
    facts = capture.facts.model_dump(mode="json", exclude_none=True)
    event = MuseEventPayload(
        post_id=capture.external_key,
        account_handle="local-replay",
        permalink=capture.source_url,
        observed_at=capture.observed_at,
        **{
            k: facts[k]
            for k in (
                "title",
                "kind",
                "activity_category",
                "organizer",
                "team",
                "location",
                "start_date",
                "end_date",
                "time_zone",
                "lifecycle",
                "booking_status",
            )
        },
    )
    await replay(db_manager, seed_source, tmp_path, event, historical=True)


class RedactedCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    post_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    account_handle: str = Field(pattern=r"^@?[A-Za-z0-9_.]{1,30}$")
    permalink: str
    observed_at: AwareDatetime
    facts: FactsIn

    def event(self) -> MuseEventPayload:
        validate_permalink(self.permalink)
        facts = self.facts.model_dump(mode="json", exclude_unset=True, exclude_none=True)
        if self.facts.kind.value == "race_weekend" or self.facts.activity_category is None:
            raise ValueError("Require an explicit non-race activity category")
        if set(facts) - MuseEventPayload.__dataclass_fields__.keys():
            raise ValueError("Extra facts cannot be represented by the Muse transport")
        return MuseEventPayload(
            post_id=self.post_id, account_handle=self.account_handle,
            permalink=self.permalink, observed_at=self.observed_at, **facts
        )


async def test_local_muse_export(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path
) -> None:
    # No credentials, raw social data, file-supplied API address or outbound platform request.
    if filename := os.getenv("PADDOCK_REDACTED_CANDIDATE"):
        path = Path(filename)
        if not path.is_file() or path.stat().st_size > 65536:
            raise ValueError("Supply one redacted candidate file of at most 64 KiB")
        candidate = RedactedCandidate.model_validate_json(path.read_bytes())
    else:
        candidate = RedactedCandidate.model_validate({
            "post_id": "fixture", "account_handle": "local_replay",
            "permalink": "https://www.instagram.com/p/local_fixture/",
            "observed_at": "2026-12-01T12:30:00Z",
            "facts": {"title": "Synthetic export", "kind": "popup",
                      "activity_category": "popup_store"},
        })
    await replay(db_manager, seed_source, tmp_path, candidate.event(), historical=False)


@pytest.mark.parametrize("bad", ["/", "/account/", "/reel/", "/p/id/?tracking=1", "/p/a/b/"])
def test_require_a_post_permalink(bad: str) -> None:
    with pytest.raises(PublicationError):
        validate_permalink("https://www.instagram.com" + bad)


async def replay(
    db_manager: DatabaseManager, seed_source: SeedSourceFn, tmp_path: Path,
    event: MuseEventPayload, *, historical: bool,
) -> None:
    # This replay must never impersonate the production Instagram connector.
    source, token = await seed_source(
        source_id="muse-local-replay",
        tier=5,
        publisher="Local replay",
        allowed_hosts=[urlsplit(event.permalink).hostname or ""],
        source_type="api",
    )
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
    )
    app = create_app(settings=settings, db_manager=db_manager)
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Loopback startup failed")
                    await asyncio.sleep(0.02)
            config = MuseCloudConfig(
                api_base_url=base,
                bearer_token=token,
                source_id=source.id,
                state_db_path=tmp_path / "muse.db",
            )
            first = await asyncio.to_thread(
                MuseCloudClient(config).sync_cycle,
                accounts_scanned=1,
                posts_scanned=1,
                candidate_events=[event],
            )
            (receipt,) = first.observation_receipts
            assert receipt["state"] == "applied" and receipt["event_id"]
            retry = await asyncio.to_thread(
                MuseCloudClient(config).sync_cycle,
                accounts_scanned=1,
                posts_scanned=1,
                candidate_events=[event],
            )
            assert retry.run_status == "not_modified" and not retry.observation_receipts
            async with httpx.AsyncClient(base_url=base, trust_env=False) as reader:
                index = (await reader.get("/v1/events?limit=100")).raise_for_status()
                page = index.json()
                (row,) = page["items"]
                assert row["id"] == receipt["event_id"] and row["revision"] == 1
                assert row["sources"][0]["source_url"] == event.permalink
                assert row["title"] == event.title.strip()
                if historical:
                    assert row["booking_status"] == "sold_out" and row["starts_at"] is None
                detail = (await reader.get("/v1/events/" + row["id"])).raise_for_status().json()
                assert detail == row
                cached = await reader.get(
                    "/v1/events?limit=100", headers={"If-None-Match": index.headers["etag"]}
                )
                assert cached.status_code == 304
                health = (await reader.get("/v1/scheduler/health")).json()
                assert health["total_runs_24h"] == 2
                assert health["status"] == "healthy"
                assert health["http_304_hit_rate"] == 0.0

                def verify() -> None:
                    with httpx.Client(base_url=base, trust_env=False) as client:
                        result = check_publication(
                            client,
                            event_id=UUID(row["id"]),
                            source_id=source.id,
                            source_url=event.permalink,
                        )
                        assert result["revision"] == 1

                await asyncio.to_thread(verify)
                export = "PADDOCK_EXPORT_REPLAY" if historical else "PADDOCK_EXPORT_CANDIDATE"
                if output := os.getenv(export):
                    with Path(output).open("x", encoding="utf-8") as f:
                        json.dump(page, f, indent=2, ensure_ascii=False)
                        f.write("\n")
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=10)


@pytest.mark.parametrize("case", ["stale", "empty", "wrong_url", "repeated", "drift", "second"])
def test_readback_requires_recent_source_and_matching_public_detail(case: str) -> None:
    now = datetime.now(UTC)
    success = now - timedelta(days=5) if case == "stale" else now
    sid = "muse-instagram-cloud"
    event_id = UUID("d7afe3da-691b-4596-aa03-a05728c19ca6")
    permalink = "https://www.instagram.com/p/local_fixture/"
    row = {
        "id": str(event_id),
        "kind": "popup",
        "title": "Local",
        "revision": 1,
        "lifecycle": "scheduled",
        "booking_status": "unknown",
        "start_date": None,
        "time_zone": None,
        "sources": [{"source_id": sid, "source_url": permalink}],
    }

    def mock(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and "authorization" not in request.headers
        if request.url.path == "/health/ready":
            return httpx.Response(200, json={"status": "ready"})
        if request.url.path == "/v1/scheduler/health":
            return httpx.Response(
                200,
                json={
                    "sources": [
                        {
                            "source_id": sid,
                            "enabled": True,
                            "health_status": "healthy",
                            "last_success_at": success.isoformat(),
                            "poll_interval_seconds": 3600,
                        }
                    ]
                },
            )
        if request.url.path == "/v1/events":
            if case == "empty":
                return httpx.Response(200, json={"items": [], "next_cursor": None})
            if case == "repeated" or "cursor" not in request.url.params:
                return httpx.Response(200, json={"items": [], "next_cursor": "page+2"})
            assert request.url.params["cursor"] == "page+2"
            return httpx.Response(200, json={"items": [row], "next_cursor": None})
        assert request.url.path == f"/v1/events/{event_id}"
        return httpx.Response(200, json={**row, "revision": 2 if case == "drift" else 1})

    with httpx.Client(base_url="https://local.invalid", transport=httpx.MockTransport(mock)) as c:
        if case == "second":
            result = check_publication(c, event_id=event_id, source_url=permalink, now=now)
            assert result["page"] == 2
        else:
            with pytest.raises(PublicationError):
                check_publication(
                    c,
                    event_id=event_id,
                    now=now,
                    source_url=permalink + "other" if case == "wrong_url" else permalink,
                )
