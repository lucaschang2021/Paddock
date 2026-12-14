"""No live social requests. Each platform has a separate test identity and scope."""

import secrets
from urllib.parse import urlsplit

import httpx
import pytest
from pydantic import SecretStr

from paddock_service.config import Settings
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import REVIEWED_FEEDS
from paddock_service.main import create_app
from scripts import muse_relay as relay
from scripts.review_muse import issue
from tests.conftest import SeedSourceFn
from tests.relay_support import seal
from tests.test_intelligence_relay import decision, fixture

POSTS = {
    "instagram": "https://www.instagram.com/p/example1/",
    "xiaohongshu": "https://www.xiaohongshu.com/explore/0123456789abcdef01234567",
    "douyin": "https://www.douyin.com/video/1234567890123456789",
    "threads": "https://www.threads.com/@example/post/example1",
}


@pytest.mark.parametrize("platform", list(POSTS))
def test_post_never_approves_itself(platform: str) -> None:
    key = secrets.token_bytes(32)
    raw = seal(dict(fixture(), source_platform=platform, post_url=POSTS[platform]))
    assert issue(raw, decision(raw), key)["body"]["source_url"] == POSTS[platform]
    approval = decision(raw)
    approval.announcement = POSTS[platform]
    with pytest.raises(ValueError):
        issue(raw, approval, key)
    for url in [
        POSTS[platform] + "?share=1",
        POSTS[platform] + "#tag",
        "https://example.org/p/fake",
        next(v for p, v in POSTS.items() if p != platform),
    ]:
        changed = seal(dict(raw, post_url=url))
        with pytest.raises(ValueError):
            issue(changed, decision(changed), key)


async def test_four_social_feeds_one_verified_activity(
    db_manager: DatabaseManager, seed_source: SeedSourceFn
) -> None:
    secret = secrets.token_hex(32)
    settings = Settings(
        database_url=db_manager.engine.url.render_as_string(hide_password=False),
        environment="test",
        log_level="WARNING",
        muse_review_key=SecretStr(secret),
    )
    app = create_app(settings=settings, db_manager=db_manager)
    sources = set()
    ids = set()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for n, (platform, url) in enumerate(POSTS.items()):
            raw = seal(
                dict(
                    fixture(),
                    source_platform=platform,
                    post_url=url,
                    event_id=f"evt-{platform}-123",
                    last_checked_at=f"2026-12-09T10:0{n}:00Z",
                )
            )
            ticket = issue(raw, decision(raw), secret.encode())
            body = ticket["body"]
            source = relay.source_for(raw)
            assert source == f"muse-{platform}-cloud" and body["source_id"] == source
            sources.add(source)
            _, token = await seed_source(
                source_id=source,
                tier=5,
                allowed_hosts=[urlsplit(url).netloc],
                raw_token=secrets.token_hex(24),
            )
            for _ in range(2):
                response = await client.post(
                    "/v1/observations",
                    json=body,
                    headers={
                        "Authorization": "Bearer " + token,
                        "Idempotency-Key": "muse-v2-" + relay.digest(body),
                        "X-Paddock-Review": ticket["proof"],
                    },
                )
                assert response.status_code == 202
                assert response.json()["state"] == "applied"
                ids.add(response.json()["event_id"])
        (event,) = (await client.get("/v1/events")).json()["items"]
        assert ids == {event["id"]} and event["revision"] == 1
        assert sources | {relay.OFFICIAL} == REVIEWED_FEEDS
        assert {s["source_id"] for s in event["sources"]} == sources
        assert {s["source_url"] for s in event["sources"]} == set(POSTS.values())
        assert event["booking_url"] is None
