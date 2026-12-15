"""Unit and replay tests for WP-2 Instagram adapters and high-signal account registry."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from acquirers.instagram import (
    AccountCategory,
    AdapterConfigError,
    AdapterKind,
    BusinessDiscoveryConfig,
    ConnectorAdapterConfig,
    InstagramAccountRegistry,
    InstagramBusinessDiscoveryAdapter,
    InstagramCheckpoint,
    InstagramConnectorAdapter,
    InstagramSourceAdapter,
    MediaType,
    MuseAdapterConfig,
    MuseInstagramAdapter,
    PermissionBoundaryError,
    RateLimitBackoffError,
    assert_allowed_platform_url,
    normalize_handle,
)


def test_adapters_conform_to_protocol_and_exclude_disallowed_platforms() -> None:
    muse = MuseInstagramAdapter(MuseAdapterConfig())
    biz = InstagramBusinessDiscoveryAdapter(BusinessDiscoveryConfig())
    conn = InstagramConnectorAdapter(ConnectorAdapterConfig())

    assert isinstance(muse, InstagramSourceAdapter)
    assert isinstance(biz, InstagramSourceAdapter)
    assert isinstance(conn, InstagramSourceAdapter)
    assert muse.adapter_kind is AdapterKind.MUSE
    assert biz.adapter_kind is AdapterKind.BUSINESS_DISCOVERY
    assert conn.adapter_kind is AdapterKind.CONNECTOR

    # Valid 24-hex Xiaohongshu direct post URL is allowed & canonicalized via social_sources
    assert (
        assert_allowed_platform_url(
            "https://xiaohongshu.com/discovery/item/6758a1b2c3d4e5f601234567"
        )
        == "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567"
    )

    for bad_domain in (
        "https://www.xiaohongshu.com/explore/123",
        "https://xhslink.com/abc",
        "https://v.douyin.com/abc",
        "https://mp.weixin.qq.com/s/xyz",
        "https://weixin.qq.com/r/123",
    ):
        with pytest.raises(PermissionBoundaryError):
            assert_allowed_platform_url(bad_domain)

    for bad_handle in ("xhslink_official", "wechat_f1", "weixin_f1"):
        with pytest.raises(PermissionBoundaryError):
            normalize_handle(bad_handle)


def test_adapters_are_mutually_isolated() -> None:
    import inspect

    import acquirers.instagram.business_discovery_adapter as bd_mod
    import acquirers.instagram.connector_adapter as conn_mod
    import acquirers.instagram.muse_adapter as muse_mod

    muse_src = inspect.getsource(muse_mod)
    bd_src = inspect.getsource(bd_mod)
    conn_src = inspect.getsource(conn_mod)

    assert "business_discovery_adapter" not in muse_src
    assert "connector_adapter" not in muse_src
    assert "muse_adapter" not in bd_src
    assert "connector_adapter" not in bd_src
    assert "muse_adapter" not in conn_src
    assert "business_discovery_adapter" not in conn_src


def test_account_registry_encodes_non_team_signal_insight() -> None:
    registry = InstagramAccountRegistry()

    sponsors = {a.handle for a in registry.list_by_category(AccountCategory.SPONSOR)}
    expected_sponsors = {
        "tagheuer",
        "heineken",
        "pirelli",
        "lego",
        "puma",
        "adidas",
        "hilton",
        "kitkat",
        "hotwheelsofficial",
        "louisvuitton",
        "peroni",
        "tommyhilfiger",
    }
    assert expected_sponsors.issubset(sponsors)

    venues = {a.handle for a in registry.list_by_category(AccountCategory.VENUE_CIRCUIT)}
    expected_venues = {
        "f1arcade",
        "f1arcadeusa",
        "f1exhibition",
        "ymcofficial",
        "silverstonemuseum",
        "f1nightrace",
        "f1lasvegas",
        "cota_official",
    }
    assert expected_venues.issubset(venues)

    high_signal = registry.list_high_signal()
    assert len(high_signal) >= 20
    assert all(a.account_category is not AccountCategory.OFFICIAL_TEAM for a in high_signal)
    official_teams = registry.list_by_category(AccountCategory.OFFICIAL_TEAM)
    assert official_teams
    assert max(a.priority for a in official_teams) < min(a.priority for a in high_signal)


async def test_muse_adapter_export_dir_incremental_checkpoint_zero_duplicates(
    tmp_path: Path,
) -> None:
    unconfigured = MuseInstagramAdapter(MuseAdapterConfig())
    health = unconfigured.startup_check()
    assert not health.configured
    assert not health.ready
    with pytest.raises(AdapterConfigError):
        await unconfigured.fetch_since("tagheuer")

    export_file = tmp_path / "tagheuer.ndjson"
    rows = [
        {
            "post_id": "3501001",
            "account_handle": "tagheuer",
            "caption": "TAG Heuer Monaco Pop-Up Boutique opens 15 May 2026 in Monte Carlo",
            "media_type": "CAROUSEL_ALBUM",
            "media_urls": ["https://cdn.example.com/tag1.jpg"],
            "permalink": "https://www.instagram.com/p/C_tag1/",
            "published_at": "2026-05-01T10:00:00Z",
            "location_name": "Monte Carlo, Monaco",
        },
        {
            "post_id": "3501002",
            "account_handle": "tagheuer",
            "caption": "Meet Max Verstappen at TAG Heuer London Flagship on 2 July 2026",
            "media_type": "IMAGE",
            "media_urls": ["https://cdn.example.com/tag2.jpg"],
            "permalink": "https://www.instagram.com/p/C_tag2/",
            "published_at": "2026-06-15T12:00:00Z",
            "location_name": "Oxford Street, London",
        },
    ]
    export_file.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    adapter = MuseInstagramAdapter(MuseAdapterConfig(export_dir=tmp_path))
    assert adapter.startup_check().ready

    res1 = await adapter.fetch_since("tagheuer")
    assert [p.post_id for p in res1.posts] == ["3501001", "3501002"]
    assert all(p.adapter_kind is AdapterKind.MUSE for p in res1.posts)
    assert res1.posts[0].media_type is MediaType.CAROUSEL
    assert res1.posts[0].account_tier == 5
    assert len(res1.posts[0].raw_sha256) == 64
    assert res1.next_checkpoint.last_post_id == "3501002"

    # Re-ingesting overlapping export yields zero duplicates
    res2 = await adapter.fetch_since("tagheuer", checkpoint=res1.next_checkpoint)
    assert res2.posts == ()

    # Adding one new post at same timestamp with higher ID emits only the new post
    rows.append(
        {
            "post_id": "3501003",
            "account_handle": "tagheuer",
            "caption": "Extra slots released for TAG Heuer London Flagship!",
            "media_type": "IMAGE",
            "media_urls": ["https://cdn.example.com/tag3.jpg"],
            "permalink": "https://www.instagram.com/p/C_tag3/",
            "published_at": "2026-06-15T12:00:00Z",
        }
    )
    export_file.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    res3 = await adapter.fetch_since("tagheuer", checkpoint=res2.next_checkpoint)
    assert [p.post_id for p in res3.posts] == ["3501003"]


async def test_muse_adapter_http_api_endpoint() -> None:
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "posts": [
                    {
                        "id": "m_900",
                        "username": "f1arcade",
                        "caption": "Watch Party for Silverstone GP at F1 Arcade London",
                        "media_type": "IMAGE",
                        "media_url": "https://cdn.example.com/arcade.jpg",
                        "permalink": "https://www.instagram.com/p/C_arcade/",
                        "timestamp": "2026-06-20T09:00:00Z",
                    }
                ],
                "next_cursor": "cursor-page-2",
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = MuseInstagramAdapter(
        MuseAdapterConfig(api_url="http://127.0.0.1:8787/muse/posts", api_token="local-test"),
        http_client=client,
    )
    cp = InstagramCheckpoint(
        handle="f1arcade",
        last_post_id="m_800",
        last_published_at=datetime(2026, 6, 10, 0, 0, tzinfo=UTC),
        cursor="cursor-page-1",
    )
    res = await adapter.fetch_since("f1arcade", checkpoint=cp)
    await client.aclose()

    assert len(res.posts) == 1
    assert res.posts[0].post_id == "m_900"
    assert res.next_checkpoint.cursor == "cursor-page-2"
    assert seen_params[0]["handle"] == "f1arcade"
    assert seen_params[0]["cursor"] == "cursor-page-1"


async def test_business_discovery_personal_account_fail_closed_and_pagination_and_rate_limit() -> (
    None
):
    # Personal account fails closed
    personal_adapter = InstagramBusinessDiscoveryAdapter(
        BusinessDiscoveryConfig(
            ig_business_user_id="17841400000000001",
            access_token="secret-token",
            account_type="personal",
        )
    )
    p_health = personal_adapter.startup_check()
    assert not p_health.ready
    assert "Personal Instagram accounts DO NOT" in p_health.reason
    with pytest.raises(PermissionBoundaryError):
        await personal_adapter.fetch_since("f1arcade")

    # Missing config fails closed
    missing_adapter = InstagramBusinessDiscoveryAdapter(BusinessDiscoveryConfig())
    assert not missing_adapter.startup_check().ready
    with pytest.raises(AdapterConfigError):
        await missing_adapter.fetch_since("f1arcade")

    # Valid business account with 2-page pagination + X-App-Usage soft warning
    call_count = 0

    def graph_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        fields = request.url.params.get("fields", "")
        assert "business_discovery.username(f1arcade)" in fields
        if ".after(" not in fields:
            return httpx.Response(
                200,
                headers={
                    "X-App-Usage": json.dumps(
                        {"call_count": 40, "total_cputime": 12, "total_time": 10}
                    )
                },
                json={
                    "business_discovery": {
                        "id": "1784149999",
                        "username": "f1arcade",
                        "media": {
                            "data": [
                                {
                                    "id": "ig_202",
                                    "caption": "F1 Arcade Boston GP Watch Party on 25 October 2026",
                                    "media_type": "CAROUSEL_ALBUM",
                                    "media_url": "https://cdn.example.com/bd202.jpg",
                                    "permalink": "https://www.instagram.com/p/bd202/",
                                    "timestamp": "2026-10-05T14:00:00+0000",
                                    "children": {
                                        "data": [
                                            {"media_type": "IMAGE", "media_url": "https://cdn.example.com/bd202_2.jpg"}
                                        ]
                                    },
                                }
                            ],
                            "paging": {"cursors": {"after": "AFTER_1"}, "next": "https://graph.facebook.com/next"},
                        },
                    }
                },
            )
        return httpx.Response(
            200,
            headers={
                "X-App-Usage": json.dumps(
                    {"call_count": 88, "total_cputime": 15, "total_time": 12}
                )
            },
            json={
                "business_discovery": {
                    "id": "1784149999",
                    "username": "f1arcade",
                    "media": {
                        "data": [
                            {
                                "id": "ig_201",
                                "caption": "F1 Arcade London Sim Night 2026-09-20",
                                "media_type": "IMAGE",
                                "media_url": "https://cdn.example.com/bd201.jpg",
                                "permalink": "https://www.instagram.com/p/bd201/",
                                "timestamp": "2026-09-10T10:00:00+0000",
                            }
                        ],
                        "paging": {"cursors": {"after": "AFTER_2"}},
                    },
                }
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(graph_handler))
    biz = InstagramBusinessDiscoveryAdapter(
        BusinessDiscoveryConfig(ig_business_user_id="17841400000000001", access_token="EAAG-test"),
        http_client=client,
    )
    res = await biz.fetch_since("f1arcade")
    await client.aclose()

    assert call_count == 2
    assert [p.post_id for p in res.posts] == ["ig_201", "ig_202"]
    assert res.posts[1].media_urls == (
        "https://cdn.example.com/bd202.jpg",
        "https://cdn.example.com/bd202_2.jpg",
    )
    assert res.warnings and "88.0%" in res.warnings[0]
    assert res.rate_limit_remaining == 24

    # Hard rate-limit header triggers RateLimitBackoffError
    def throttled_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "X-Business-Use-Case-Usage": json.dumps(
                    {
                        "17841400000000001": [
                            {"call_count": 99, "estimated_time_to_regain_access": 15}
                        ]
                    }
                )
            },
            json={"business_discovery": {"media": {"data": []}}},
        )

    throttled_client = httpx.AsyncClient(transport=httpx.MockTransport(throttled_handler))
    biz_throttled = InstagramBusinessDiscoveryAdapter(
        BusinessDiscoveryConfig(ig_business_user_id="17841400000000001", access_token="EAAG-test"),
        http_client=throttled_client,
    )
    with pytest.raises(RateLimitBackoffError) as exc_info:
        await biz_throttled.fetch_since("f1arcade")
    await throttled_client.aclose()
    assert exc_info.value.retry_after_seconds == 900.0


async def test_business_discovery_target_personal_account_error_raises_permission_boundary() -> (
    None
):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "(#803) Cannot query personal target account via business_discovery",
                    "type": "OAuthException",
                    "code": 803,
                    "error_subcode": 2207013,
                }
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    biz = InstagramBusinessDiscoveryAdapter(
        BusinessDiscoveryConfig(ig_business_user_id="17841400000000001", access_token="EAAG-test"),
        http_client=client,
    )
    with pytest.raises(PermissionBoundaryError):
        await biz.fetch_since("some_personal_user")
    await client.aclose()


async def test_connector_adapter_webhook_hmac_and_feed_pull(tmp_path: Path) -> None:
    secret = "whsec-paddock-test"
    conn = InstagramConnectorAdapter(
        ConnectorAdapterConfig(feed_dir=tmp_path, webhook_secret=secret)
    )
    assert conn.startup_check().ready

    body = json.dumps(
        {
            "handle": "pumamotorsport",
            "items": [
                {
                    "post_id": "conn_1",
                    "caption": "PUMA Motorsport Shanghai Pop-Up Store opens 10 April 2026",
                    "media_type": "IMAGE",
                    "media_urls": ["https://cdn.example.com/puma1.jpg"],
                    "permalink": "https://www.instagram.com/p/conn_1/",
                    "published_at": "2026-04-01T08:00:00Z",
                }
            ],
        }
    ).encode("utf-8")

    with pytest.raises(PermissionBoundaryError):
        conn.ingest_webhook_payload(body, signature_header="sha256=deadbeef")

    sig = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    res = conn.ingest_webhook_payload(body, signature_header=sig)
    assert len(res.posts) == 1
    assert res.posts[0].adapter_kind is AdapterKind.CONNECTOR
    assert res.posts[0].account_handle == "pumamotorsport"

    # Pull from feed_dir
    feed_file = tmp_path / "pumamotorsport.json"
    feed_file.write_bytes(body)
    pull_res = await conn.fetch_since("pumamotorsport")
    assert len(pull_res.posts) == 1
    assert pull_res.posts[0].post_id == "conn_1"
