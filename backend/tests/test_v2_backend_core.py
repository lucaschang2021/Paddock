"""Comprehensive tests for Paddock v2 Backend Truth Core, Auto-Trust Gate, Honest Health & Muse v1.2 Client."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from acquirers.instagram.base import PermissionBoundaryError, assert_allowed_platform_url
from acquirers.instagram.muse_cloud_client import (
    HttpResponseData,
    MuseCloudClient,
    MuseCloudClientError,
    MuseCloudConfig,
    translate_paddock_event_v1,
)
from paddock_service.auth import (
    ADMIN_REVIEW_READ_SCOPES,
    ADMIN_REVIEW_WRITE_SCOPES,
    DEFAULT_PRODUCER_SCOPES,
    AuthenticatedProducer,
    AuthError,
)
from paddock_service.config import Settings
from paddock_service.intelligence import (
    AuthorityTier,
    CandidateEventRecord,
    EventFacts,
    EventKind,
    EventLifecycle,
    PaddockDomainError,
    ResolutionState,
    TeamLivery,
    ActivityCategory,
    canonicalize_city,
    check_corroboration_match,
    evaluate_automated_trust_gate,
    is_allowlisted_official_host,
    localities_compatible,
    merge_event_facts,
    resolve_observation,
    validate_social_source_url,
)
from paddock_service.main import create_app
from paddock_service.models import (
    EventRevisionModel,
    SchedulerRunLogModel,
    SourceModel,
    SourceScheduleStateModel,
)
from paddock_service.notifications import ExtendedRevisionFields
from paddock_service.scheduler import DefaultHttpSourceHandler
from paddock_service.schemas import BookingStatus, ObservationIn, ReviewResolveIn
from paddock_service.service import (
    DEFAULT_BOOTSTRAP_SOURCES,
    EventCursorKey,
    ServiceError,
    _apply_review_overrides,
    compute_scheduler_health_summary,
    decode_event_cursor,
    encode_event_cursor,
    event_sort_key_for_revision,
)
from paddock_service.social_sources import (
    SocialPlatform,
    SocialSourceValidationError,
    validate_source,
)


# ---------------------------------------------------------------------------
# 1. Unified Social Validation & Policy Alignment
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source_id", "raw_url", "expected"),
    [
        (
            "muse-instagram-cloud",
            "https://instagram.com/reels/C_AbCd12345",
            "https://www.instagram.com/reel/C_AbCd12345/",
        ),
        (
            "muse-xiaohongshu-cloud",
            "https://xiaohongshu.com/discovery/item/6758a1b2c3d4e5f601234567",
            "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
        ),
        (
            "muse-douyin-cloud",
            "https://douyin.com/video/7445123456789012345",
            "https://www.douyin.com/video/7445123456789012345",
        ),
        (
            "muse-threads-cloud",
            "https://threads.net/@F1_Official/post/C_ThR12345",
            "https://www.threads.com/@f1_official/post/C_ThR12345",
        ),
    ],
)
def test_social_validation_canonicalizes_all_four_platforms(
    source_id: str, raw_url: str, expected: str
) -> None:
    assert validate_social_source_url(source_id, raw_url) == expected
    assert assert_allowed_platform_url(raw_url) == expected


@pytest.mark.parametrize(
    ("source_id", "bad_url"),
    [
        ("muse-instagram-cloud", "https://www.instagram.com/p/C_AbCd12345/?utm_source=ig"),
        ("muse-instagram-cloud", "http://www.instagram.com/p/C_AbCd12345/"),
        ("muse-xiaohongshu-cloud", "https://xhslink.com/a/abc1234"),
        ("muse-xiaohongshu-cloud", "https://www.xiaohongshu.com/explore/not24hex"),
        ("muse-xiaohongshu-cloud", "https://www.xiaohongshu.com/user/profile/6758a1b2c3d4e5f601234567"),
        ("muse-douyin-cloud", "https://v.douyin.com/iY8AbCd/"),
        ("muse-douyin-cloud", "https://www.douyin.com/video/12345"),
        ("muse-threads-cloud", "https://www.threads.com/@f1/post/C_12345#frag"),
    ],
)
def test_social_validation_rejects_untrusted_and_shortlink_urls(
    source_id: str, bad_url: str
) -> None:
    with pytest.raises(PaddockDomainError):
        validate_social_source_url(source_id, bad_url)
    with pytest.raises(PermissionBoundaryError):
        assert_allowed_platform_url(bad_url)


def test_social_validation_rejects_cross_platform_mismatch() -> None:
    with pytest.raises(PaddockDomainError) as exc_info:
        validate_social_source_url(
            "muse-instagram-cloud",
            "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
        )
    assert exc_info.value.code == "platform_mismatch"


def test_wechat_remains_hard_blocked_while_valid_xhs_allowed() -> None:
    for wechat_url in (
        "https://mp.weixin.qq.com/s/abcdef",
        "https://weixin.qq.com/r/123",
        "https://www.wechat.com/en/",
    ):
        with pytest.raises(PermissionBoundaryError):
            assert_allowed_platform_url(wechat_url)

    assert (
        validate_source("xiaohongshu", "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567")
        == "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567"
    )
    assert set(SocialPlatform) == {
        SocialPlatform.INSTAGRAM,
        SocialPlatform.XIAOHONGSHU,
        SocialPlatform.DOUYIN,
        SocialPlatform.THREADS,
    }
    with pytest.raises(SocialSourceValidationError):
        validate_source("wechat", "https://mp.weixin.qq.com/s/abc")


# ---------------------------------------------------------------------------
# 2. CJK <-> EN City Alias Canonicalization & UTC-Instant Equivalence
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cjk", "en", "expected"),
    [
        ("上海西岸梦中心", "Shanghai, China", "shanghai"),
        ("蒙扎国家赛道", "Monza, Italy", "monza"),
        ("银石赛道博物馆", "Silverstone, UK", "silverstone"),
        ("铃鹿赛道广场", "Suzuka, Japan", "suzuka"),
        ("新加坡滨海湾", "Singapore", "singapore"),
        ("摩纳哥港口", "Monaco", "monaco"),
        ("迈阿密海滩快闪", "Miami, USA", "miami"),
        ("拉斯维加斯大道", "Las Vegas, NV", "las-vegas"),
        ("墨尔本联邦广场", "Melbourne, Australia", "melbourne"),
        ("阿布扎比亚斯岛", "Abu Dhabi, UAE", "abu-dhabi"),
        ("东京涩谷快闪", "Tokyo, Japan", "tokyo"),
        ("米兰大教堂广场", "Milan, Italy", "milan"),
        ("慕尼黑菠萝公园", "Munich, Germany", "munich"),
        ("伦敦牛津街", "London, UK", "london"),
        ("巴林萨基尔", "Bahrain", "bahrain"),
        ("吉达滨海路", "Jeddah, Saudi Arabia", "jeddah"),
        ("巴塞罗那加泰罗尼亚", "Barcelona, Spain", "barcelona"),
        ("奥斯汀市中心", "Austin, TX", "austin"),
        ("墨西哥城改革大道", "Mexico City, Mexico", "mexico-city"),
        ("圣保罗英特拉格斯", "Sao Paulo, Brazil", "sao-paulo"),
        ("吉隆坡阳光广场", "Kuala Lumpur, Malaysia", "kuala-lumpur"),
    ],
)
def test_cjk_en_city_alias_canonicalization(cjk: str, en: str, expected: str) -> None:
    assert canonicalize_city(cjk) == expected
    assert canonicalize_city(en) == expected
    left = EventFacts(kind=EventKind.POPUP, title="F1 Pop-Up", location=cjk)
    right = EventFacts(kind=EventKind.POPUP, title="F1 Pop-Up", location=en)
    assert localities_compatible(left, right) is True


def test_cross_language_cjk_and_english_sources_merge_cleanly() -> None:
    ev_id = uuid.uuid4()
    existing = CandidateEventRecord(
        event_id=ev_id,
        revision=1,
        facts=EventFacts(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.POPUP_STORE,
            title="Ferrari Shanghai Pop-Up Store",
            team=TeamLivery.FERRARI,
            location="Shanghai, China",
            start_date=date(2026, 3, 20),
            end_date=date(2026, 3, 22),
        ),
        primary_source_id="ferrari-official",
        primary_tier=AuthorityTier.CONSTRUCTOR_TEAM,
        primary_observed_at=datetime(2026, 3, 1, 10, 0, tzinfo=UTC),
        aliases=(("ferrari-official", "ferrari-2026-shanghai-popup"),),
    )
    incoming_zh = EventFacts(
        kind=EventKind.POPUP,
        activity_category=ActivityCategory.POPUP_STORE,
        title="法拉利上海限时快闪店",
        team=TeamLivery.FERRARI,
        location="上海静安嘉里中心",
        start_date=date(2026, 3, 20),
        end_date=date(2026, 3, 22),
        summary="周末车迷互动体验",
    )
    decision = resolve_observation(
        source_id="muse-xiaohongshu-cloud",
        source_tier=AuthorityTier.FAN_VENUE_RETAILER,
        external_key="xhs-6758a1b2c3d4e5f601234567",
        observed_at=datetime(2026, 3, 2, 12, 0, tzinfo=UTC),
        facts=incoming_zh,
        existing_events=[existing],
        authoritative_first_party=True,
    )
    assert decision.state is ResolutionState.APPLIED
    assert decision.matched_event_id == ev_id
    assert decision.link_new_alias is True
    assert decision.merged_facts is not None
    # Official Ferrari title wins; Chinese summary enriches missing summary
    assert decision.merged_facts.title == "Ferrari Shanghai Pop-Up Store"
    assert decision.merged_facts.summary == "周末车迷互动体验"


def test_utc_instant_equivalence_across_midnight_offset_no_split_no_conflict() -> None:
    ev_id = uuid.uuid4()
    # 2026-03-14 23:30 UTC-5 == 2026-03-15 04:30 UTC
    us_eastern_ts = datetime.fromisoformat("2026-03-14T23:30:00-05:00")
    utc_ts = datetime(2026, 3, 15, 4, 30, tzinfo=UTC)

    existing = CandidateEventRecord(
        event_id=ev_id,
        revision=1,
        facts=EventFacts(
            kind=EventKind.WATCH_PARTY,
            activity_category=ActivityCategory.F1_ARCADE_EVENT,
            title="F1 Arcade Miami Watch Party",
            location="Miami, USA",
            start_date=date(2026, 3, 14),
            starts_at=us_eastern_ts,
            time_zone="America/New_York",
        ),
        primary_source_id="f1-arcade-official",
        primary_tier=AuthorityTier.CHAMPIONSHIP_PROMOTER,
        primary_observed_at=datetime(2026, 3, 1, 10, 0, tzinfo=UTC),
        aliases=(("f1-arcade-official", "arcade-miami-1"),),
    )
    incoming_utc = EventFacts(
        kind=EventKind.WATCH_PARTY,
        activity_category=ActivityCategory.F1_ARCADE_EVENT,
        title="F1 Arcade Miami Watch Party",
        location="迈阿密",
        start_date=date(2026, 3, 15),
        starts_at=utc_ts,
        time_zone="UTC",
    )
    assert check_corroboration_match(incoming_utc, existing.facts) is True
    decision = resolve_observation(
        source_id="muse-official-cloud",
        source_tier=AuthorityTier.CHAMPIONSHIP_PROMOTER,
        external_key="muse-miami-1",
        observed_at=datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
        facts=incoming_utc,
        existing_events=[existing],
        authoritative_first_party=True,
    )
    assert decision.state is ResolutionState.APPLIED
    assert decision.matched_event_id == ev_id
    assert decision.conflict_code is None


# ---------------------------------------------------------------------------
# 3. Authority Protection & date_unknown Preservation
# ---------------------------------------------------------------------------


def test_fresh_social_rumor_never_cancels_or_overwrites_stale_official_event() -> None:
    ev_id = uuid.uuid4()
    official_existing = CandidateEventRecord(
        event_id=ev_id,
        revision=1,
        facts=EventFacts(
            kind=EventKind.WATCH_PARTY,
            activity_category=ActivityCategory.F1_ARCADE_EVENT,
            lifecycle=EventLifecycle.SCHEDULED,
            title="Silverstone Official Fan Zone",
            location="Silverstone, UK",
            start_date=date(2026, 7, 3),
            end_date=date(2026, 7, 5),
        ),
        primary_source_id="silverstone-official",
        primary_tier=AuthorityTier.CIRCUIT_PROMOTER,
        primary_observed_at=datetime(2026, 5, 1, 8, 0, tzinfo=UTC),
        aliases=(("silverstone-official", "silverstone-fanzone-2026"),),
    )
    fresh_rumor_cancel = EventFacts(
        kind=EventKind.WATCH_PARTY,
        activity_category=ActivityCategory.F1_ARCADE_EVENT,
        lifecycle=EventLifecycle.CANCELLED,
        title="Silverstone Official Fan Zone",
        location="Silverstone, UK",
        start_date=date(2026, 7, 3),
        end_date=date(2026, 7, 5),
    )
    decision = resolve_observation(
        source_id="muse-instagram-cloud",
        source_tier=AuthorityTier.FAN_VENUE_RETAILER,
        external_key="ig-rumor-cancel",
        observed_at=datetime(2026, 6, 30, 12, 0, tzinfo=UTC),
        facts=fresh_rumor_cancel,
        existing_events=[official_existing],
        authoritative_first_party=True,
    )
    assert decision.state is ResolutionState.NEEDS_REVIEW
    assert decision.conflict_code == "authority_contradiction"
    assert decision.matched_event_id == ev_id


def test_date_unknown_preserved_and_partial_followup_never_wipes_confirmed_dates() -> None:
    confirmed = EventFacts(
        kind=EventKind.POPUP,
        title="McLaren London Fan Event",
        location="London, UK",
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 2),
        starts_at=datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
        ends_at=datetime(2026, 7, 1, 18, 0, tzinfo=UTC),
        booking_at=datetime(2026, 6, 15, 9, 0, tzinfo=UTC),
    )
    partial_dateless = EventFacts(
        kind=EventKind.POPUP,
        title="McLaren London Fan Event",
        location="London, UK",
        start_date=None,
        starts_at=None,
        summary="Added free simulator sessions",
    )
    merged = merge_event_facts(
        existing=confirmed,
        existing_tier=AuthorityTier.CONSTRUCTOR_TEAM,
        incoming=partial_dateless,
        incoming_tier=AuthorityTier.CONSTRUCTOR_TEAM,
        same_alias=True,
    )
    assert merged.start_date == date(2026, 7, 1)
    assert merged.end_date == date(2026, 7, 2)
    assert merged.starts_at == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
    assert merged.ends_at == datetime(2026, 7, 1, 18, 0, tzinfo=UTC)
    assert merged.booking_at == datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
    assert merged.summary == "Added free simulator sessions"

    # Initial dateless event never fabricates a date
    unknown_decision = resolve_observation(
        source_id="mclaren-official",
        source_tier=AuthorityTier.CONSTRUCTOR_TEAM,
        external_key="mclaren-tbd",
        observed_at=datetime(2026, 6, 1, 10, 0, tzinfo=UTC),
        facts=partial_dateless,
        existing_events=[],
        authoritative_first_party=True,
    )
    assert unknown_decision.state is ResolutionState.APPLIED
    assert unknown_decision.merged_facts is not None
    assert unknown_decision.merged_facts.start_date is None
    assert unknown_decision.merged_facts.starts_at is None


# ---------------------------------------------------------------------------
# 4. Automated Trust Gate
# ---------------------------------------------------------------------------


def test_automated_trust_gate_rules() -> None:
    # 1. Official Tier 1-4 feed auto-publishes
    d_off = evaluate_automated_trust_gate(
        source_id="silverstone-official",
        source_url="https://www.silverstone.co.uk/news/popup",
    )
    assert d_off.trusted is True

    # 2. muse-official-cloud with allowlisted host auto-publishes WITHOUT HMAC
    assert is_allowlisted_official_host("https://f1exhibition.com/munich/") is True
    assert is_allowlisted_official_host("https://random-blog.example/f1") is False
    d_muse_off_ok = evaluate_automated_trust_gate(
        source_id="muse-official-cloud",
        source_url="https://f1exhibition.com/munich/",
    )
    assert d_muse_off_ok.trusted is True
    assert d_muse_off_ok.reason == "muse_official_allowlisted_host"

    d_muse_off_bad = evaluate_automated_trust_gate(
        source_id="muse-official-cloud",
        source_url="https://unlisted-blog.example/post",
    )
    assert d_muse_off_bad.trusted is False

    # 3. Single uncorroborated social claim stays quarantined
    for social_id in (
        "muse-instagram-cloud",
        "muse-xiaohongshu-cloud",
        "muse-douyin-cloud",
        "muse-threads-cloud",
    ):
        d_single = evaluate_automated_trust_gate(
            source_id=social_id,
            source_url="https://www.instagram.com/p/C_Test12345/",
        )
        assert d_single.trusted is False

    # 4. Social claim auto-promotes with official_url_verified=True on allowlisted host
    d_verified_url = evaluate_automated_trust_gate(
        source_id="muse-instagram-cloud",
        source_url="https://www.instagram.com/p/C_Test12345/",
        official_announcement_url="https://www.mclaren.com/racing/popup",
        official_url_verified=True,
    )
    assert d_verified_url.trusted is True
    assert d_verified_url.reason == "social_verified_official_url"

    # Unverified official URL or non-allowlisted host does NOT auto-promote
    assert (
        evaluate_automated_trust_gate(
            source_id="muse-instagram-cloud",
            source_url="https://www.instagram.com/p/C_Test12345/",
            official_announcement_url="https://www.mclaren.com/racing/popup",
            official_url_verified=False,
        ).trusted
        is False
    )
    assert (
        evaluate_automated_trust_gate(
            source_id="muse-instagram-cloud",
            source_url="https://www.instagram.com/p/C_Test12345/",
            official_announcement_url="https://random-rumor.example/popup",
            official_url_verified=True,
        ).trusted
        is False
    )

    # 5. Social claim auto-promotes with >=2 distinct independent sources or 1 official corroboration
    assert (
        evaluate_automated_trust_gate(
            source_id="muse-xiaohongshu-cloud",
            source_url="https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
            corroborating_source_count=1,
        ).trusted
        is True
    )
    assert (
        evaluate_automated_trust_gate(
            source_id="muse-douyin-cloud",
            source_url="https://www.douyin.com/video/7445123456789012345",
            corroborated_by_official=True,
        ).trusted
        is True
    )

    # 6. Explicit HMAC editorial approval continues to work
    assert (
        evaluate_automated_trust_gate(
            source_id="muse-threads-cloud",
            source_url="https://www.threads.com/@f1/post/C_Test12345",
            editorial_approval=True,
        ).trusted
        is True
    )


# ---------------------------------------------------------------------------
# 5. Admin Review Scope, Overrides & HTTP Auth Guards
# ---------------------------------------------------------------------------


def test_admin_review_scopes_and_override_validation() -> None:
    src = SourceModel(id="muse-instagram-cloud", enabled=True)
    regular = AuthenticatedProducer(
        token_sha256="a" * 64,
        sources_by_id={src.id: src},
        scopes_by_source={src.id: DEFAULT_PRODUCER_SCOPES},
    )
    with pytest.raises(AuthError) as exc_info:
        regular.authorize_review_access(write=False)
    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "insufficient_scope"

    reader = AuthenticatedProducer(
        token_sha256="b" * 64,
        sources_by_id={src.id: src},
        scopes_by_source={src.id: ADMIN_REVIEW_READ_SCOPES - ADMIN_REVIEW_WRITE_SCOPES},
    )
    assert reader.authorize_review_access(write=False)
    with pytest.raises(AuthError) as exc_w:
        reader.authorize_review_access(write=True)
    assert exc_w.value.status_code == 403

    writer = AuthenticatedProducer(
        token_sha256="c" * 64,
        sources_by_id={},
        scopes_by_source={"__admin__": ADMIN_REVIEW_WRITE_SCOPES},
    )
    assert writer.authorize_review_access(write=True) == "admin-token"

    base_facts = EventFacts(
        kind=EventKind.POPUP,
        title="Original Title",
        location="Shanghai",
        start_date=date(2026, 3, 20),
    )
    base_ext = ExtendedRevisionFields(booking_status=BookingStatus.UNKNOWN)
    new_facts, new_ext = _apply_review_overrides(
        base_facts,
        base_ext,
        {
            "title": "Confirmed Shanghai Pop-Up",
            "booking_status": "open",
            "booking_url": "https://feverup.com/m/12345",
        },
    )
    assert new_facts.title == "Confirmed Shanghai Pop-Up"
    assert new_facts.booking_url == "https://feverup.com/m/12345"
    assert new_ext.booking_status is BookingStatus.OPEN

    # Reject unknown override fields & contradictory date_unknown
    with pytest.raises(ServiceError) as bad_field:
        _apply_review_overrides(base_facts, base_ext, {"source_id": "hijack"})
    assert bad_field.value.status_code == 422
    assert bad_field.value.code == "invalid_override_field"

    with pytest.raises(ServiceError) as bad_date:
        _apply_review_overrides(
            base_facts, base_ext, {"date_unknown": True, "start_date": "2026-03-20"}
        )
    assert bad_date.value.status_code == 422

    # Valid ReviewResolveIn schema check
    parsed_req = ReviewResolveIn.model_validate(
        {
            "action": "override",
            "target_event_id": str(uuid.uuid4()),
            "resolved_by": "ops-reviewer",
            "note": "Verified against official site",
            "overrides": {"title": "Confirmed"},
        }
    )
    assert parsed_req.action == "override"


@pytest.mark.asyncio
async def test_admin_review_routes_require_bearer_token() -> None:
    app = create_app(
        settings=Settings(
            database_url="postgresql+asyncpg://u:p@127.0.0.1:5432/unused",
            environment="test",
            admin_token=SecretStr("super-secret-admin-token-v2"),
        )
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        r_list = await client.get("/v1/admin/reviews")
        assert r_list.status_code == 401
        r_res = await client.post(
            f"/v1/admin/reviews/{uuid.uuid4()}/resolve",
            json={"action": "reject", "resolved_by": "ops", "note": "spam"},
        )
        assert r_res.status_code == 401


# ---------------------------------------------------------------------------
# 6. Idempotent Source Bootstrap
# ---------------------------------------------------------------------------


def test_default_bootstrap_sources_and_cli_dry_run() -> None:
    ids = [s.source_id for s in DEFAULT_BOOTSTRAP_SOURCES]
    assert len(ids) == len(set(ids))
    for required_muse in (
        "muse-official-cloud",
        "muse-instagram-cloud",
        "muse-xiaohongshu-cloud",
        "muse-douyin-cloud",
        "muse-threads-cloud",
    ):
        assert required_muse in ids
    assert "fia-official" in ids
    assert "paddock-news-rss-radar" in ids

    script = Path(__file__).resolve().parents[1] / "scripts" / "bootstrap_sources.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--dry-run"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    assert data["dry_run"] is True
    assert data["total_defined"] == len(DEFAULT_BOOTSTRAP_SOURCES)


# ---------------------------------------------------------------------------
# 7. Honest Scheduler Health
# ---------------------------------------------------------------------------


def test_honest_scheduler_health_never_reports_healthy_when_stale_or_zero_runs() -> None:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    src = SourceModel(
        id="muse-instagram-cloud",
        publisher="Muse Cloud",
        tier=5,
        enabled=True,
        poll_interval_minutes=60,
    )

    # Case A: 0 runs in 24h & 8 days overdue (mirrors live prod failure mode!)
    stale_st = SourceScheduleStateModel(
        source_id=src.id,
        health_status="healthy",
        priority=40,
        poll_interval_seconds=3600,
        next_run_at=now - timedelta(days=8),
        last_run_at=now - timedelta(days=8, hours=1),
        last_success_at=now - timedelta(days=8, hours=1),
        consecutive_failures=0,
        consecutive_unchanged=0,
        requests_used_today=0,
        daily_budget_requests=500,
        items_discovered_total=0,
    )
    h_stale = compute_scheduler_health_summary(
        src_rows=[(src, stale_st)], runs_24h=[], now_utc=now
    )
    assert h_stale.status == "stale"
    assert h_stale.stale_sources == 1
    assert h_stale.healthy_sources == 0
    assert any("no_runs_24h" in a for a in h_stale.alerts)
    assert any("heartbeat_overdue" in a for a in h_stale.alerts)

    # Case B: recent last_success_at, BUT next_run_at + grace exceeded -> stale
    overdue_st = SourceScheduleStateModel(
        source_id=src.id,
        health_status="healthy",
        priority=40,
        poll_interval_seconds=3600,
        next_run_at=now - timedelta(seconds=3700),
        last_run_at=now - timedelta(seconds=5400),
        last_success_at=now - timedelta(seconds=5400),
        consecutive_failures=0,
        consecutive_unchanged=0,
        requests_used_today=1,
        daily_budget_requests=500,
        items_discovered_total=0,
    )
    recent_run = SchedulerRunLogModel(
        id=uuid.uuid4(),
        source_id=src.id,
        status="success",
        http_304_hits=0,
        duration_ms=400,
        started_at=now - timedelta(seconds=5400),
        finished_at=now - timedelta(seconds=5400),
    )
    h_overdue = compute_scheduler_health_summary(
        src_rows=[(src, overdue_st)], runs_24h=[recent_run], now_utc=now
    )
    assert h_overdue.status == "stale"
    assert h_overdue.stale_sources == 1
    assert any("next_run_overdue" in a for a in h_overdue.alerts)

    # Case C: Fresh source with >=1 run in 24h and within next_run_at -> healthy
    fresh_st = SourceScheduleStateModel(
        source_id=src.id,
        health_status="healthy",
        priority=40,
        poll_interval_seconds=3600,
        next_run_at=now + timedelta(minutes=30),
        last_run_at=now - timedelta(minutes=30),
        last_success_at=now - timedelta(minutes=30),
        consecutive_failures=0,
        consecutive_unchanged=0,
        requests_used_today=2,
        daily_budget_requests=500,
        items_discovered_total=3,
    )
    h_ok = compute_scheduler_health_summary(
        src_rows=[(src, fresh_st)], runs_24h=[recent_run], now_utc=now
    )
    assert h_ok.status == "healthy"
    assert h_ok.healthy_sources == 1
    assert h_ok.stale_sources == 0

    # Case D: Fresh timestamps, but runs_24h == 0 -> STILL stale (never healthy!)
    h_no_runs = compute_scheduler_health_summary(
        src_rows=[(src, fresh_st)], runs_24h=[], now_utc=now
    )
    assert h_no_runs.status == "stale"
    assert any("no_runs_24h" in a for a in h_no_runs.alerts)

    # Case E: Zero enabled sources -> idle
    disabled_src = SourceModel(id="paused-src", publisher="Paused", tier=5, enabled=False)
    h_idle = compute_scheduler_health_summary(
        src_rows=[(disabled_src, None)], runs_24h=[], now_utc=now
    )
    assert h_idle.status == "idle"


# ---------------------------------------------------------------------------
# 8. Smart /v1/events Ordering & Keyset Cursor
# ---------------------------------------------------------------------------


def test_smart_event_ordering_and_v2_cursor_roundtrip() -> None:
    def _rev(lifecycle: str, d: date | None, ts: datetime | None = None) -> EventRevisionModel:
        return EventRevisionModel(
            event_id=uuid.uuid4(),
            revision=1,
            kind="popup",
            activity_category="popup_store",
            lifecycle=lifecycle,
            title="Test",
            start_date=d,
            starts_at=ts,
            primary_observation_id=uuid.uuid4(),
            published_at=datetime.now(UTC),
            decided_by="test",
            reason="test",
        )

    r_cancelled = _rev("cancelled", date(2026, 3, 1))
    r_completed = _rev("completed", date(2026, 3, 2))
    r_postponed = _rev("postponed", date(2026, 3, 5))
    r_sched_nodate = _rev("scheduled", None)
    r_sched_late = _rev("scheduled", date(2026, 7, 10))
    r_sched_soon = _rev("scheduled", date(2026, 3, 15))

    ordered = sorted(
        [r_cancelled, r_completed, r_postponed, r_sched_nodate, r_sched_late, r_sched_soon],
        key=event_sort_key_for_revision,
    )
    assert ordered == [
        r_sched_soon,
        r_sched_late,
        r_sched_nodate,
        r_postponed,
        r_completed,
        r_cancelled,
    ]

    cursor = encode_event_cursor(r_sched_soon.event_id, rev=r_sched_soon)
    decoded = decode_event_cursor(cursor)
    assert isinstance(decoded, EventCursorKey)
    assert decoded.lifecycle_rank == 0
    assert decoded.date_null_rank == 0
    assert decoded.sort_date == date(2026, 3, 15)
    assert decoded.event_id == r_sched_soon.event_id

    # Legacy v1.1 cursor remains decodable
    legacy = encode_event_cursor(r_sched_late.event_id)
    assert decode_event_cursor(legacy) == r_sched_late.event_id

    with pytest.raises(ServiceError) as bad_cur:
        decode_event_cursor("not-valid-base64!!!")
    assert bad_cur.value.status_code == 400


# ---------------------------------------------------------------------------
# 9. Scheduler HTTP 304 Not Modified Clean Handling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scheduler_http_304_handled_cleanly_as_not_modified() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(304, headers={"ETag": '"etag-v2"'})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        outcome = await DefaultHttpSourceHandler().fetch_source(
            source=SourceModel(allowed_hosts=["www.silverstone.co.uk"]),
            schedule_state=SourceScheduleStateModel(
                checkpoint={
                    "target_url": "https://www.silverstone.co.uk/events",
                    "etag": '"etag-v1"',
                }
            ),
            http_client=client,
        )
    assert outcome.status == "not_modified"
    assert outcome.http_status == 304
    assert outcome.error_code is None
    assert outcome.etag == '"etag-v2"'


# ---------------------------------------------------------------------------
# 10. Muse Direct HTTPS v1.2 Translator, Durable Outbox & Dead-Lettering
# ---------------------------------------------------------------------------


class _ScriptedTransport:
    def __init__(self, responses: list[HttpResponseData | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "payload": json.loads(body_bytes.decode("utf-8")),
            }
        )
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


@pytest.mark.parametrize(
    ("platform", "source_url", "expected_source_id"),
    [
        ("official", "https://f1exhibition.com/munich/", "muse-official-cloud"),
        ("instagram", "https://instagram.com/p/C_MuseTest1/", "muse-instagram-cloud"),
        (
            "xiaohongshu",
            "https://xiaohongshu.com/discovery/item/6758a1b2c3d4e5f601234567",
            "muse-xiaohongshu-cloud",
        ),
        ("douyin", "https://douyin.com/video/7445123456789012345", "muse-douyin-cloud"),
        ("threads", "https://threads.net/@F1/post/C_MuseTh1", "muse-threads-cloud"),
    ],
)
def test_translate_paddock_event_v1_all_five_platforms(
    platform: str, source_url: str, expected_source_id: str
) -> None:
    packet = {
        "schema_version": "paddock-event/1",
        "producer": "muse-paddock-collector",
        "revision": "fresh",
        "confidence": "medium",
        "event_id": f"evt-{platform}-2026-001",
        "observed_at": "2026-12-15T10:00:00Z",
        "event": {
            "event_name": f"F1 {platform.title()} Pop-Up",
            "event_type": "pop-up exhibition",
            "platform": platform,
            "source_url": source_url,
            "organizer": "The Formula 1 Exhibition",
            "city": "Munich",
            "country": "Germany",
            "venue": "Pineapple Park",
            "start_date": "2026-07-31",
            "end_date": "2027-04-04",
            "timezone": "Europe/Berlin",
            "booking_url": "https://feverup.com/m/595215/en",
            "booking_status": "open",
            "official_announcement_url": "https://f1exhibition.com/munich/",
            "official_url_verified": True,
            "event_status": "active",
            "drivers": ["Max Verstappen"],
        },
    }
    obs_dict = translate_paddock_event_v1(packet)
    validated = ObservationIn.model_validate(obs_dict)
    assert validated.source_id == expected_source_id
    assert validated.external_key == f"evt-{platform}-2026-001"
    assert float(validated.quality_score or 0) == pytest.approx(0.65)
    assert validated.facts.title == f"F1 {platform.title()} Pop-Up"
    assert validated.facts.lifecycle is EventLifecycle.SCHEDULED
    assert validated.facts.booking_status is BookingStatus.OPEN
    assert validated.facts.official_url_verified is True

    # Date-unknown preservation
    packet_tbd = dict(packet)
    packet_tbd["event"] = dict(packet["event"], date_unknown=True)
    tbd_obs = ObservationIn.model_validate(translate_paddock_event_v1(packet_tbd))
    assert tbd_obs.facts.start_date is None
    assert tbd_obs.facts.starts_at is None


def test_translate_paddock_event_v1_rejects_shortlinks_and_invalid_social_urls() -> None:
    bad_packet = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "event": {
            "event_name": "Bad Shortlink",
            "platform": "xiaohongshu",
            "source_url": "https://xhslink.com/a/short123",
        },
    }
    with pytest.raises(MuseCloudClientError):
        translate_paddock_event_v1(bad_packet)


def test_muse_durable_outbox_backoff_dead_letter_after_5_4xx_and_zero_event_heartbeat(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "muse_v2.db"
    cfg = MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="test-token-v2",
        source_id="muse-xiaohongshu-cloud",
        state_db_path=db_path,
        max_retries=1,
        base_backoff_seconds=1.0,
    )
    packet = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "confidence": "high",
        "event_id": "evt-xhs-dlq-001",
        "event": {
            "event_name": "Shanghai F1 Pop-Up",
            "platform": "xiaohongshu",
            "source_url": "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
            "city": "上海",
        },
    }

    # 5 permanent 422 responses -> dead-lettered on the 5th permanent 4xx; then 6th drain sends 0-event heartbeat
    responses: list[HttpResponseData | Exception] = []
    for i in range(5):
        responses.append(
            HttpResponseData(422, json.dumps({"code": "validation_error", "message": f"bad #{i}"}))
        )
        responses.append(
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": str(uuid.uuid4()),
                        "source_id": "muse-xiaohongshu-cloud",
                        "status": "failed",
                    }
                ),
            )
        )
    # 6th drain: outbox has 0 due items (item is dead_letter) -> emits zero-event not_modified heartbeat
    responses.append(
        HttpResponseData(
            202,
            json.dumps(
                {
                    "run_id": str(uuid.uuid4()),
                    "source_id": "muse-xiaohongshu-cloud",
                    "status": "not_modified",
                }
            ),
        )
    )

    transport = _ScriptedTransport(responses)
    client = MuseCloudClient(cfg, transport=transport, sleep_fn=lambda _: None)
    outbox_id = client.enqueue_paddock_event_v1(packet)

    for attempt in range(1, 6):
        res = client.drain_outbox(now_epoch=1_000_000.0 + attempt, run_id=f"drain-{attempt}")
        if attempt < 5:
            assert res["retried"] == 1
            assert res["dead_lettered"] == 0
        else:
            assert res["dead_lettered"] == 1

    dlq = client.state_store.list_dead_letters()
    assert len(dlq) == 1
    assert dlq[0]["outbox_id"] == outbox_id
    assert dlq[0]["permanent_failures"] == 5
    assert dlq[0]["status"] == "dead_letter"

    # 6th drain skips dead-lettered item and still emits zero-event heartbeat
    res6 = client.drain_outbox(now_epoch=1_000_100.0, run_id="drain-6")
    assert res6["processed"] == 0
    assert res6["heartbeat_receipt"]["status"] == "not_modified"


# ---------------------------------------------------------------------------
# 11. Phase 4 P0/P1 Remediation Regression Tests
# ---------------------------------------------------------------------------


def test_p0_discovery_gated_news_rss_and_wildcard_host_guards() -> None:
    from paddock_service.intelligence import validate_https_url

    # Single uncorroborated news.google.com hit MUST NOT auto-publish
    d_news = evaluate_automated_trust_gate(
        source_id="paddock-news-rss-radar",
        source_url="https://news.google.com/rss/articles/CBMiTest",
        official_announcement_url=None,
        official_url_verified=False,
        editorial_approval=False,
        corroborating_source_count=0,
        corroborated_by_official=False,
    )
    assert d_news.trusted is False
    assert d_news.reason == "unverified_discovery_source"

    # Auto-promotes on >=2 independent sources or official corroboration or existing event match
    assert (
        evaluate_automated_trust_gate(
            source_id="paddock-news-rss-radar",
            source_url="https://news.google.com/rss/articles/CBMiTest",
            corroborating_source_count=1,
        ).trusted
        is True
    )
    assert (
        evaluate_automated_trust_gate(
            source_id="paddock-news-rss-radar",
            source_url="https://news.google.com/rss/articles/CBMiTest",
            corroborated_by_existing=True,
        ).trusted
        is True
    )

    # Wildcard allowed_hosts=("*",) allows open HTTPS news hosts while blocking unsafe/social/WeChat hosts
    by_id = {s.source_id: s for s in DEFAULT_BOOTSTRAP_SOURCES}
    rss_hosts = by_id["paddock-news-rss-radar"].allowed_hosts
    assert rss_hosts == ("*",)
    for ok_url in (
        "https://news.google.com/rss/articles/CBMiTest",
        "https://www.forbes.com/sites/f1-arcade-las-vegas/",
        "https://wwd.com/fashion-news/f1-capsule/",
    ):
        validate_https_url(ok_url, allowed_hosts=rss_hosts, field_name="source_url")

    for blocked_url in (
        "http://news.google.com/rss/articles/CBMiTest",
        "https://127.0.0.1/internal",
        "https://localhost/admin",
        "https://mp.weixin.qq.com/s/blocked",
        "https://xhslink.com/a/short",
        "https://v.douyin.com/short",
        "https://www.instagram.com/p/C_Test12345/",
        "https://www.xiaohongshu.com/explore/6758a1b2c3d4e5f601234567",
    ):
        with pytest.raises(PaddockDomainError):
            validate_https_url(blocked_url, allowed_hosts=rss_hosts, field_name="source_url")


def test_p0_official_url_verified_cannot_be_spoofed_by_untrusted_producer() -> None:
    import inspect

    from paddock_service.service import PaddockService

    src_code = inspect.getsource(PaddockService.submit_observation)
    assert "official_url_verified=obs_in.facts.official_url_verified" not in src_code
    assert "effective_official_url_verified" in src_code

    src = SourceModel(id="muse-instagram-cloud", enabled=True)
    regular = AuthenticatedProducer(
        token_sha256="a" * 64,
        sources_by_id={src.id: src},
        scopes_by_source={src.id: DEFAULT_PRODUCER_SCOPES},
    )
    assert regular.has_admin_write_scope() is False

    admin = AuthenticatedProducer(
        token_sha256="b" * 64,
        sources_by_id={},
        scopes_by_source={"__admin__": ADMIN_REVIEW_WRITE_SCOPES},
    )
    assert admin.has_admin_write_scope() is True


def test_p1_event_changes_head_seq_bootstrap_enabled_and_corroboration_ext_merge() -> None:
    from paddock_service.schemas import EventChangesFeedWire
    from paddock_service.service import merge_corroborated_extended_fields

    # 1. head_seq field present on EventChangesFeedWire
    feed = EventChangesFeedWire(items=[], next_seq=10, head_seq=0, has_more=False)
    assert feed.head_seq == 0
    assert feed.next_seq == 10

    # 2. Active vs passive bootstrap sources prevent permanent-stale health trap
    enabled_ids = {s.source_id for s in DEFAULT_BOOTSTRAP_SOURCES if s.enabled}
    assert enabled_ids == {
        "muse-official-cloud",
        "muse-instagram-cloud",
        "muse-xiaohongshu-cloud",
        "muse-douyin-cloud",
        "muse-threads-cloud",
        "paddock-official-web-radar",
        "paddock-news-rss-radar",
    }
    disabled_ids = {s.source_id for s in DEFAULT_BOOTSTRAP_SOURCES if not s.enabled}
    assert "fia-official" in disabled_ids
    assert "silverstone-official" in disabled_ids

    # 3. Corroboration extended fields merge (newer non-null wins, preserving prior non-null)
    older_ext = ExtendedRevisionFields(
        booking_status=BookingStatus.OPEN,
        drivers=("Lewis Hamilton",),
        official_announcement_url="https://www.ferrari.com/en-EN/formula1/popup",
        region="Shanghai, China",
        venue="Xintiandi",
    )
    newer_ext = ExtendedRevisionFields(
        booking_status=BookingStatus.UNKNOWN,
        drivers=("Charles Leclerc",),
        official_announcement_url=None,
        region=None,
        venue="Xintiandi Plaza",
    )
    merged_ext = merge_corroborated_extended_fields(existing=older_ext, incoming=newer_ext)
    assert merged_ext.booking_status is BookingStatus.OPEN
    assert merged_ext.official_announcement_url == "https://www.ferrari.com/en-EN/formula1/popup"
    assert merged_ext.region == "Shanghai, China"
    assert merged_ext.venue == "Xintiandi Plaza"
    assert merged_ext.drivers == ("Lewis Hamilton", "Charles Leclerc")


# ---------------------------------------------------------------------------
# 11. Strict PADDOCK_ADMIN_TOKEN Bootstrap & Token Mint/Revoke Endpoints
# ---------------------------------------------------------------------------


class _FakeScalarResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)

    def scalar_one_or_none(self) -> Any:
        return self._rows[0] if self._rows else None


class _FakeExecuteResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self) -> Any:
        return self._rows[0] if self._rows else None

    def scalars(self) -> _FakeScalarResult:
        return _FakeScalarResult(self._rows)


class _InMemoryAdminSession:
    """Minimal async session double supporting SourceModel & ProducerTokenModel queries."""

    def __init__(self) -> None:
        self.sources: dict[str, SourceModel] = {}
        self.tokens: dict[uuid.UUID, Any] = {}
        self.commits: int = 0

    def add(self, obj: Any) -> None:
        from paddock_service.models import ProducerTokenModel

        if isinstance(obj, SourceModel):
            self.sources[obj.id] = obj
        elif isinstance(obj, ProducerTokenModel):
            if obj.id is None:
                obj.id = uuid.uuid4()
            self.tokens[obj.id] = obj
        else:
            raise AssertionError(f"Unexpected model added: {type(obj)!r}")

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        return None

    async def execute(self, stmt: Any) -> _FakeExecuteResult:
        compiled = stmt.compile()
        sql = str(compiled)
        params = dict(compiled.params)

        if "JOIN paddock.source" in sql and "producer_token.token_sha256" in sql:
            digest = next(iter(params.values()))
            for tok in self.tokens.values():
                if tok.token_sha256 == digest and tok.source_id in self.sources:
                    return _FakeExecuteResult([(tok, self.sources[tok.source_id])])
            return _FakeExecuteResult([])

        if "FROM paddock.producer_token" in sql and "producer_token.id =" in sql:
            tid = next(iter(params.values()))
            tok = self.tokens.get(tid)
            return _FakeExecuteResult([tok] if tok is not None else [])

        if "FROM paddock.source" in sql and "source.token_sha256 =" in sql:
            digest = next(iter(params.values()))
            matched = [s for s in self.sources.values() if s.token_sha256 == digest]
            return _FakeExecuteResult(matched)

        if "FROM paddock.source" in sql and "source.id IN" in sql:
            ids: set[str] = set()
            for v in params.values():
                if isinstance(v, (list, tuple, set)):
                    ids.update(str(x) for x in v)
                else:
                    ids.add(str(v))
            if "paddock.source.publisher" not in sql:
                return _FakeExecuteResult([sid for sid in ids if sid in self.sources])
            return _FakeExecuteResult([self.sources[sid] for sid in ids if sid in self.sources])

        if "FROM paddock.source" in sql and "source.id =" in sql:
            sid = next(iter(params.values()))
            src = self.sources.get(str(sid))
            return _FakeExecuteResult([src] if src is not None else [])

        raise AssertionError(f"Unhandled SQL in fake session: {sql} params={params}")


def _build_admin_test_app(
    session: _InMemoryAdminSession,
    *,
    admin_token: str | None,
) -> Any:
    from pydantic import SecretStr

    from paddock_service.api import get_db_session
    from paddock_service.config import Settings
    from paddock_service.main import create_app

    settings = Settings(
        database_url="postgresql+asyncpg://test:test@localhost:5432/test",
        admin_token=SecretStr(admin_token) if admin_token is not None else None,
    )
    app = create_app(settings=settings)

    async def _override_session() -> Any:
        yield session

    app.dependency_overrides[get_db_session] = _override_session
    return app


@pytest.mark.asyncio
async def test_admin_bootstrap_and_token_fail_closed_security() -> None:
    import httpx

    from paddock_service.intelligence import hash_producer_token
    from paddock_service.models import ProducerTokenModel

    session = _InMemoryAdminSession()
    existing_src = SourceModel(
        id="custom-existing-source",
        publisher="Custom",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=["example.com"],
        enabled=True,
    )
    session.add(existing_src)

    regular_raw = "regular-producer-secret-token-value-1234567890"
    session.add(
        ProducerTokenModel(
            id=uuid.uuid4(),
            source_id="custom-existing-source",
            token_sha256=hash_producer_token(regular_raw),
            label="regular-producer",
            scopes=["observations:write", "runs:write"],
        )
    )
    review_admin_producer_raw = "review-scoped-producer-token-value-1234567890"
    session.add(
        ProducerTokenModel(
            id=uuid.uuid4(),
            source_id="custom-existing-source",
            token_sha256=hash_producer_token(review_admin_producer_raw),
            label="review-scoped-producer",
            scopes=["reviews:admin"],
        )
    )

    dummy_id = uuid.uuid4()
    valid_admin = "A" * 40

    # 1. Unset PADDOCK_ADMIN_TOKEN -> 503 fail-closed on all 3 endpoints
    app_unset = _build_admin_test_app(session, admin_token=None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_unset), base_url="http://test"
    ) as client:
        for method_path, payload in (
            ("/v1/admin/sources/bootstrap", None),
            (
                "/v1/admin/tokens",
                {"label": "x", "allowed_source_ids": ["custom-existing-source"]},
            ),
            (f"/v1/admin/tokens/{dummy_id}/revoke", None),
        ):
            resp = await client.post(
                method_path,
                json=payload,
                headers={"Authorization": f"Bearer {valid_admin}"},
            )
            assert resp.status_code == 503
            assert resp.json()["code"] == "admin_token_not_configured"

    # 2. Short PADDOCK_ADMIN_TOKEN (< 32 chars) -> 503 fail-closed
    short_admin = "S" * 31
    app_short = _build_admin_test_app(session, admin_token=short_admin)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_short), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/v1/admin/sources/bootstrap",
            headers={"Authorization": f"Bearer {short_admin}"},
        )
        assert resp.status_code == 503
        assert resp.json()["code"] == "admin_token_not_configured"

    # 3. Configured >=32 char PADDOCK_ADMIN_TOKEN: 401 on missing/bad, 403 on producer tokens
    app_ok = _build_admin_test_app(session, admin_token=valid_admin)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_ok), base_url="http://test"
    ) as client:
        assert (await client.post("/v1/admin/sources/bootstrap")).status_code == 401
        assert (
            await client.post(
                "/v1/admin/sources/bootstrap",
                headers={"Authorization": "Bearer wrong-token-value"},
            )
        ).status_code == 401

        for producer_tok in (regular_raw, review_admin_producer_raw):
            r_boot = await client.post(
                "/v1/admin/sources/bootstrap",
                headers={"Authorization": f"Bearer {producer_tok}"},
            )
            assert r_boot.status_code == 403
            assert r_boot.json()["code"] == "forbidden_admin_only"

            r_mint = await client.post(
                "/v1/admin/tokens",
                json={"label": "try-escalate", "allowed_source_ids": ["custom-existing-source"]},
                headers={"Authorization": f"Bearer {producer_tok}"},
            )
            assert r_mint.status_code == 403
            assert r_mint.json()["code"] == "forbidden_admin_only"

            r_rev = await client.post(
                f"/v1/admin/tokens/{dummy_id}/revoke",
                headers={"Authorization": f"Bearer {producer_tok}"},
            )
            assert r_rev.status_code == 403
            assert r_rev.json()["code"] == "forbidden_admin_only"

        # 4. Privilege escalation scopes -> 422
        for bad_scope in (
            "reviews:admin",
            "reviews:read",
            "reviews:resolve",
            "admin:tokens",
            "admin",
            "*",
            "source:muse-official-cloud",
        ):
            r_esc = await client.post(
                "/v1/admin/tokens",
                json={
                    "label": "bad-scope-token",
                    "allowed_source_ids": ["custom-existing-source"],
                    "scopes": [bad_scope],
                },
                headers={"Authorization": f"Bearer {valid_admin}"},
            )
            assert r_esc.status_code == 422, f"Expected 422 for scope {bad_scope}"
            assert r_esc.json()["code"] == "privilege_escalation_forbidden"

        # 5. Unknown source_id -> 404
        r_missing_src = await client.post(
            "/v1/admin/tokens",
            json={
                "label": "missing-src",
                "allowed_source_ids": ["does-not-exist-source"],
            },
            headers={"Authorization": f"Bearer {valid_admin}"},
        )
        assert r_missing_src.status_code == 404
        assert r_missing_src.json()["code"] == "source_not_found"

        # 6. Unknown token_id on revoke -> 404
        r_missing_tok = await client.post(
            f"/v1/admin/tokens/{dummy_id}/revoke",
            headers={"Authorization": f"Bearer {valid_admin}"},
        )
        assert r_missing_tok.status_code == 404
        assert r_missing_tok.json()["code"] == "token_not_found"


@pytest.mark.asyncio
async def test_admin_bootstrap_mint_authenticate_and_revoke_happy_path() -> None:
    import httpx

    from paddock_service.auth import AuthError, authenticate_producer
    from paddock_service.intelligence import hash_producer_token

    session = _InMemoryAdminSession()
    preexisting = SourceModel(
        id="preexisting-preserved",
        publisher="Preserved Publisher",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=["preserved.example"],
        enabled=True,
    )
    session.add(preexisting)

    valid_admin = "B" * 48
    app = _build_admin_test_app(session, admin_token=valid_admin)
    headers = {"Authorization": f"Bearer {valid_admin}"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. First idempotent bootstrap creates all DEFAULT_BOOTSTRAP_SOURCES
        r1 = await client.post("/v1/admin/sources/bootstrap", headers=headers)
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["total_defined"] == len(DEFAULT_BOOTSTRAP_SOURCES)
        assert len(body1["created"]) == len(DEFAULT_BOOTSTRAP_SOURCES)
        assert body1["updated"] == []
        assert body1["unchanged"] == []
        assert "muse-official-cloud" in body1["enabled_sources"]
        assert "muse-instagram-cloud" in body1["enabled_sources"]
        assert "preexisting-preserved" in session.sources  # existing source preserved

        # 2. Second bootstrap is strictly idempotent
        r2 = await client.post("/v1/admin/sources/bootstrap", headers=headers)
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["created"] == []
        assert body2["updated"] == []
        assert len(body2["unchanged"]) == len(DEFAULT_BOOTSTRAP_SOURCES)

        # 3. Mint multi-source producer token with default scopes
        r_mint = await client.post(
            "/v1/admin/tokens",
            json={
                "label": "muse-cloud-prod",
                "allowed_source_ids": ["muse-official-cloud", "muse-instagram-cloud"],
                "expires_in_days": 30,
            },
            headers=headers,
        )
        assert r_mint.status_code == 201
        minted = r_mint.json()
        raw_token = minted["token"]
        token_id = uuid.UUID(minted["token_id"])
        assert len(raw_token) >= 32
        assert minted["label"] == "muse-cloud-prod"
        assert minted["allowed_source_ids"] == ["muse-official-cloud", "muse-instagram-cloud"]
        assert minted["scopes"] == ["observations:write", "producer_runs:write"]
        assert minted["expires_at"] is not None

        # Verify DB stores ONLY SHA-256 hash, never raw token
        stored = session.tokens[token_id]
        assert stored.token_sha256 == hash_producer_token(raw_token)
        assert raw_token not in stored.token_sha256
        assert stored.revoked_at is None

        # 4. Minted token authenticates for BOTH allowed sources and BOTH obs + runs scopes
        principal = await authenticate_producer(session, raw_token)
        assert principal.token_id == token_id
        principal.authorize_write("muse-official-cloud", required_scope="observations:write")
        principal.authorize_write("muse-official-cloud", required_scope="runs:write")
        principal.authorize_write("muse-instagram-cloud", required_scope="observations:write")
        principal.authorize_write("muse-instagram-cloud", required_scope="runs:write")
        assert principal.has_admin_write_scope() is False
        with pytest.raises(AuthError) as exc_unauth_src:
            principal.authorize_write("muse-douyin-cloud", required_scope="observations:write")
        assert exc_unauth_src.value.status_code == 403

        # Minted token is forbidden from calling admin endpoints
        r_self_boot = await client.post(
            "/v1/admin/sources/bootstrap",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert r_self_boot.status_code == 403

        # 5. Revoke token -> immediate revocation (and idempotent second call)
        r_rev1 = await client.post(f"/v1/admin/tokens/{token_id}/revoke", headers=headers)
        assert r_rev1.status_code == 200
        rev1 = r_rev1.json()
        assert rev1["token_id"] == str(token_id)
        assert rev1["revoked_at"] is not None
        assert stored.revoked_at is not None

        r_rev2 = await client.post(f"/v1/admin/tokens/{token_id}/revoke", headers=headers)
        assert r_rev2.status_code == 200
        assert r_rev2.json()["revoked_at"] == rev1["revoked_at"]

        # 6. Revoked token is immediately rejected by authenticate_producer
        with pytest.raises(AuthError) as exc_rev:
            await authenticate_producer(session, raw_token)
        assert exc_rev.value.status_code == 401
        assert exc_rev.value.code == "token_revoked"


# ---------------------------------------------------------------------------
# 12. P0 Trust-Gate Passport-Bypass Guard (corroborated_by_official !-> create_event)
# ---------------------------------------------------------------------------


def test_p0_passport_bypass_guard_blocks_standalone_create_from_loose_corroboration() -> None:
    """Reproduces live prod audit (#88): loose corroboration match against an existing
    F1 Arcade official event MUST NOT act as a passport for a discovery/social feed to
    `create_event` a brand-new standalone public event.
    """
    from paddock_service.intelligence import (
        CandidateEventRecord,
        check_corroboration_match,
    )
    from paddock_service.service import enforce_gated_create_guard

    official_arcade = CandidateEventRecord(
        event_id=uuid.uuid4(),
        revision=1,
        primary_source_id="paddock-official-web-radar",
        primary_tier=AuthorityTier(2),
        primary_observed_at=datetime(2026, 12, 16, 7, 30, tzinfo=UTC),
        aliases=(("paddock-official-web-radar", "f1arcade-us-watch-parties"),),
        facts=EventFacts(
            title="Official F1 Watch Parties | Watch F1 Live",
            kind=EventKind.WATCH_PARTY,
            organizer="F1 Arcade",
            location="Las Vegas, USA",
            start_date=None,
            end_date=None,
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )

    news_article = EventFacts(
        title="Barilla Partners With F1 Arcade For Formula 1 Las Vegas Grand Prix",
        kind=EventKind.WATCH_PARTY,
        organizer="Forbes",
        location="Las Vegas, USA",
        start_date=None,
        end_date=None,
        lifecycle=EventLifecycle.SCHEDULED,
    )

    # Confirm the loose corroboration match fires (exact live prod scenario!)
    assert check_corroboration_match(news_article, official_arcade.facts) is True

    # 1. Discovery-gated feed (`paddock-news-rss-radar`): trust gate passes via corroborated_by_official
    #    but resolve_observation chooses create_event -> MUST be forced back to NEEDS_REVIEW!
    trust_disc = evaluate_automated_trust_gate(
        source_id="paddock-news-rss-radar",
        source_url="https://www.forbes.com/sites/test/2026/11/21/barilla-f1-arcade/",
        corroborated_by_official=True,
    )
    assert trust_disc.trusted is True
    assert trust_disc.reason == "discovery_corroborated_by_official"

    raw_decision = resolve_observation(
        source_id="paddock-news-rss-radar",
        source_tier=AuthorityTier(3),
        external_key="radar-undated-barilla-partners-f1-arcade",
        observed_at=datetime(2026, 12, 16, 7, 45, tzinfo=UTC),
        facts=news_article,
        existing_events=[official_arcade],
        authoritative_first_party=trust_disc.trusted,
    )
    assert raw_decision.action == "create_event"

    guarded_disc = enforce_gated_create_guard(
        source_id="paddock-news-rss-radar",
        decision=raw_decision,
        editorial_approval=False,
        effective_official_url_verified=False,
        has_corroborating_quarantined=False,
        trust_reason=trust_disc.reason,
    )
    assert guarded_disc.state is ResolutionState.NEEDS_REVIEW
    assert guarded_disc.action == "review"
    assert guarded_disc.conflict_code == "unverified_discovery_source"

    # 2. Social feed (`muse-instagram-cloud`): same loose match -> forced back to NEEDS_REVIEW!
    guarded_social = enforce_gated_create_guard(
        source_id="muse-instagram-cloud",
        decision=raw_decision,
        editorial_approval=False,
        effective_official_url_verified=False,
        has_corroborating_quarantined=False,
        trust_reason="social_corroborated_by_official",
    )
    assert guarded_social.state is ResolutionState.NEEDS_REVIEW
    assert guarded_social.conflict_code == "unverified_secondary_source"

    # 3. Genuine standalone authorizations STILL allow create_event:
    #    (a) multi-source quarantined corroboration
    allowed_corrob = enforce_gated_create_guard(
        source_id="muse-instagram-cloud",
        decision=raw_decision,
        editorial_approval=False,
        effective_official_url_verified=False,
        has_corroborating_quarantined=True,
        trust_reason="social_multi_source_corroborated",
    )
    assert allowed_corrob.state is ResolutionState.APPLIED
    assert allowed_corrob.action == "create_event"

    #    (b) server-verified allowlisted official URL
    allowed_url = enforce_gated_create_guard(
        source_id="muse-instagram-cloud",
        decision=raw_decision,
        editorial_approval=False,
        effective_official_url_verified=True,
        has_corroborating_quarantined=False,
        trust_reason="social_verified_official_url",
    )
    assert allowed_url.state is ResolutionState.APPLIED
    assert allowed_url.action == "create_event"

    #    (c) editorial HMAC approval
    allowed_hmac = enforce_gated_create_guard(
        source_id="paddock-news-rss-radar",
        decision=raw_decision,
        editorial_approval=True,
        effective_official_url_verified=False,
        has_corroborating_quarantined=False,
        trust_reason="editorial_hmac_approved",
    )
    assert allowed_hmac.state is ResolutionState.APPLIED
    assert allowed_hmac.action == "create_event"

    # 4. Official first-party feed (`paddock-official-web-radar`) is NEVER blocked
    allowed_official = enforce_gated_create_guard(
        source_id="paddock-official-web-radar",
        decision=raw_decision,
        editorial_approval=False,
        effective_official_url_verified=False,
        has_corroborating_quarantined=False,
        trust_reason="official_first_party_feed",
    )
    assert allowed_official.state is ResolutionState.APPLIED
    assert allowed_official.action == "create_event"


# ---------------------------------------------------------------------------
# 13. Acquisition-Failure Honesty, Admin Event Withdrawal & Revision-Sync Proof
# ---------------------------------------------------------------------------


def test_scheduler_health_distinguishes_zero_result_from_acquisition_failure() -> None:
    """Zero-result (`not_modified` / `success` with 0 items) is healthy; `status='failed'`
    or any `error_code` (`platform_blocked`, `rate_limited_429`, `auth_required`) MUST mark
    the source `degraded` (`degraded_sources >= 1`, overall `'degraded'`) and expose per-source
    `last_status`, `last_error_code`, and `runs_24h`.
    """
    from paddock_service.models import SchedulerRunLogModel, SourceScheduleStateModel
    from paddock_service.service import compute_scheduler_health_summary

    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    src_ok = SourceModel(
        id="paddock-official-web-radar",
        publisher="Official Web",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=["formula1.com"],
        poll_interval_minutes=30,
        enabled=True,
    )
    st_ok = SourceScheduleStateModel(
        source_id=src_ok.id,
        next_run_at=now + timedelta(minutes=25),
        poll_interval_seconds=1800,
        priority=85,
        health_status="healthy",
        last_run_at=now - timedelta(minutes=5),
        last_success_at=now - timedelta(minutes=5),
        last_error_code=None,
        consecutive_failures=0,
        consecutive_unchanged=3,
        requests_used_today=4,
        daily_budget_requests=500,
        items_discovered_total=0,
        checkpoint={"last_status": "not_modified"},
    )
    run_ok = SchedulerRunLogModel(
        id=uuid.uuid4(),
        source_id=src_ok.id,
        idempotency_key="ok-zero-1",
        status="not_modified",
        http_304_hits=1,
        fetched_count=10,
        new_events_count=0,
        updated_events_count=0,
        unchanged_count=10,
        duration_ms=1200,
        error_code=None,
        started_at=now - timedelta(minutes=5),
        finished_at=now - timedelta(minutes=5),
    )

    # 1. Healthy zero-result source -> healthy_sources=1, degraded_sources=0, overall="healthy"
    summary_ok = compute_scheduler_health_summary(
        src_rows=[(src_ok, st_ok)],
        runs_24h=[run_ok],
        now_utc=now,
    )
    assert summary_ok.status == "healthy"
    assert summary_ok.healthy_sources == 1
    assert summary_ok.degraded_sources == 0
    assert summary_ok.sources[0].health_status == "healthy"
    assert summary_ok.sources[0].last_status == "not_modified"
    assert summary_ok.sources[0].last_error_code is None
    assert summary_ok.sources[0].runs_24h == 1

    # 2. Failed acquisition (`platform_blocked`) -> NEVER healthy, MUST be degraded
    src_fail = SourceModel(
        id="muse-instagram-cloud",
        publisher="Muse IG",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=["www.instagram.com"],
        poll_interval_minutes=30,
        enabled=True,
    )
    st_fail = SourceScheduleStateModel(
        source_id=src_fail.id,
        next_run_at=now + timedelta(minutes=30),
        poll_interval_seconds=1800,
        priority=40,
        health_status="degraded",
        last_run_at=now - timedelta(minutes=2),
        last_success_at=now - timedelta(minutes=35),
        last_error_code="platform_blocked",
        consecutive_failures=1,
        consecutive_unchanged=0,
        requests_used_today=2,
        daily_budget_requests=500,
        items_discovered_total=0,
        checkpoint={"last_status": "failed"},
    )
    run_fail = SchedulerRunLogModel(
        id=uuid.uuid4(),
        source_id=src_fail.id,
        idempotency_key="fail-ig-1",
        status="failed",
        http_304_hits=0,
        fetched_count=0,
        new_events_count=0,
        updated_events_count=0,
        unchanged_count=0,
        duration_ms=450,
        error_code="platform_blocked",
        started_at=now - timedelta(minutes=2),
        finished_at=now - timedelta(minutes=2),
    )

    # Even if schedule_state still says 'healthy', a latest run with error_code/failed forces degraded!
    src_sneaky = SourceModel(
        id="muse-xhs-cloud",
        publisher="Muse XHS",
        tier=5,
        source_type="api",
        recommended_mode="official_json_api",
        allowed_hosts=["www.xiaohongshu.com"],
        poll_interval_minutes=30,
        enabled=True,
    )
    st_sneaky = SourceScheduleStateModel(
        source_id=src_sneaky.id,
        next_run_at=now + timedelta(minutes=30),
        poll_interval_seconds=1800,
        priority=40,
        health_status="healthy",
        last_run_at=now - timedelta(minutes=1),
        last_success_at=now - timedelta(minutes=1),
        last_error_code=None,
        consecutive_failures=0,
        consecutive_unchanged=0,
        requests_used_today=1,
        daily_budget_requests=500,
        items_discovered_total=0,
        checkpoint={},
    )
    run_sneaky = SchedulerRunLogModel(
        id=uuid.uuid4(),
        source_id=src_sneaky.id,
        idempotency_key="fail-xhs-1",
        status="success",
        http_304_hits=0,
        fetched_count=0,
        new_events_count=0,
        updated_events_count=0,
        unchanged_count=0,
        duration_ms=300,
        error_code="auth_required",
        started_at=now - timedelta(minutes=1),
        finished_at=now - timedelta(minutes=1),
    )

    summary_deg = compute_scheduler_health_summary(
        src_rows=[(src_ok, st_ok), (src_fail, st_fail), (src_sneaky, st_sneaky)],
        runs_24h=[run_ok, run_fail, run_sneaky],
        now_utc=now,
    )
    assert summary_deg.status == "degraded"
    assert summary_deg.healthy_sources == 1
    assert summary_deg.degraded_sources == 2
    by_id = {s.source_id: s for s in summary_deg.sources}
    assert by_id["paddock-official-web-radar"].health_status == "healthy"
    assert by_id["paddock-official-web-radar"].last_status == "not_modified"
    assert by_id["paddock-official-web-radar"].runs_24h == 1
    assert by_id["muse-instagram-cloud"].health_status == "degraded"
    assert by_id["muse-instagram-cloud"].last_status == "failed"
    assert by_id["muse-instagram-cloud"].last_error_code == "platform_blocked"
    assert by_id["muse-instagram-cloud"].runs_24h == 1
    assert by_id["muse-xhs-cloud"].health_status == "degraded"
    assert by_id["muse-xhs-cloud"].last_error_code == "auth_required"
    assert by_id["muse-xhs-cloud"].runs_24h == 1


class _InMemoryWithdrawSession(_InMemoryAdminSession):
    """Extends fake admin session to exercise full withdraw_event & get_event flow."""

    def __init__(self) -> None:
        super().__init__()
        self.events: dict[uuid.UUID, Any] = {}
        self.revisions: dict[tuple[uuid.UUID, int], Any] = {}
        self.supporting: list[Any] = []
        self.notifications: list[Any] = []

    def add(self, obj: Any) -> None:
        from paddock_service.models import (
            EventModel,
            EventNotificationModel,
            EventRevisionModel,
            SupportingObservationModel,
        )

        if isinstance(obj, EventModel):
            self.events[obj.id] = obj
        elif isinstance(obj, EventRevisionModel):
            self.revisions[(obj.event_id, obj.revision)] = obj
        elif isinstance(obj, SupportingObservationModel):
            self.supporting.append(obj)
        elif isinstance(obj, EventNotificationModel):
            obj.seq = len(self.notifications) + 1
            self.notifications.append(obj)
        else:
            super().add(obj)

    async def execute(self, stmt: Any) -> _FakeExecuteResult:
        compiled = stmt.compile()
        sql = str(compiled)
        params = dict(compiled.params)

        if "JOIN paddock.event" in sql and "FROM paddock.event_revision" in sql and "event.id =" in sql:
            eid = next(iter(params.values()))
            ev = self.events.get(eid)
            if ev is None:
                return _FakeExecuteResult([])
            rev = self.revisions.get((ev.id, ev.current_revision))
            return _FakeExecuteResult([rev] if rev is not None else [])

        if "FROM paddock.event" in sql and "JOIN" not in sql and "event.id =" in sql:
            eid = next(iter(params.values()))
            ev = self.events.get(eid)
            return _FakeExecuteResult([ev] if ev is not None else [])

        if "FROM paddock.event_revision" in sql and "event_revision.revision =" in sql:
            vals = list(params.values())
            eid, rev_num = vals[0], vals[1]
            rev = self.revisions.get((eid, rev_num))
            return _FakeExecuteResult([rev] if rev is not None else [])

        if "FROM paddock.supporting_observation" in sql:
            vals = list(params.values())
            eid, rev_num = vals[0], vals[1]
            ids = [
                s.observation_id
                for s in self.supporting
                if s.event_id == eid and s.revision == rev_num
            ]
            return _FakeExecuteResult(ids)

        return await super().execute(stmt)


@pytest.mark.asyncio
async def test_admin_withdraw_event_auth_and_non_destructive_lifecycle() -> None:
    import httpx

    from paddock_service.intelligence import hash_producer_token
    from paddock_service.models import (
        EventModel,
        EventRevisionModel,
        ProducerTokenModel,
        SupportingObservationModel,
    )
    from paddock_service.service import ADMIN_CANCEL_DECIDED_BY, ADMIN_WITHDRAW_DECIDED_BY

    session = _InMemoryWithdrawSession()
    src = SourceModel(
        id="paddock-official-web-radar",
        publisher="Official Web",
        tier=2,
        source_type="url",
        recommended_mode="native_static",
        allowed_hosts=["f1arcade.com"],
        enabled=True,
    )
    session.add(src)
    prod_raw = "regular-producer-token-cannot-withdraw-1234567890"
    session.add(
        ProducerTokenModel(
            id=uuid.uuid4(),
            source_id=src.id,
            token_sha256=hash_producer_token(prod_raw),
            label="prod",
            scopes=["observations:write", "runs:write"],
        )
    )

    def _seed_event(title: str) -> uuid.UUID:
        eid = uuid.uuid4()
        obs_id = uuid.uuid4()
        now = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
        session.add(EventModel(id=eid, current_revision=1, created_at=now))
        session.add(
            EventRevisionModel(
                event_id=eid,
                revision=1,
                kind="watch_party",
                activity_category="f1_arcade_event",
                lifecycle="scheduled",
                booking_status="open",
                title=title,
                organizer="F1 Arcade",
                location="Las Vegas, USA",
                booking_url="https://f1arcade.com/us/booking/venue/las-vegas",
                booking_channel="F1 Arcade",
                drivers=[],
                conflict_evidence=[],
                primary_observation_id=obs_id,
                published_at=now,
                decided_by="resolver-v2",
                reason="initial publish",
            )
        )
        session.add(SupportingObservationModel(event_id=eid, revision=1, observation_id=obs_id))
        return eid

    unpub_id = _seed_event("Barilla Partners With F1 Arcade For Formula 1 Las Vegas Grand Prix")
    cancel_id = _seed_event("Official F1 Watch Party London")
    valid_admin = "C" * 44

    # 1. Fail-closed 503 when PADDOCK_ADMIN_TOKEN unset
    app_unset = _build_admin_test_app(session, admin_token=None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_unset), base_url="http://test"
    ) as client:
        r503 = await client.post(
            f"/v1/admin/events/{unpub_id}/withdraw",
            headers={"Authorization": f"Bearer {valid_admin}"},
        )
        assert r503.status_code == 503

    # 2. Strict auth: 401 missing/bad, 403 producer token, 404 unknown event
    app_ok = _build_admin_test_app(session, admin_token=valid_admin)
    admin_hdr = {"Authorization": f"Bearer {valid_admin}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_ok), base_url="http://test"
    ) as client:
        assert (await client.post(f"/v1/admin/events/{unpub_id}/withdraw")).status_code == 401
        r403 = await client.post(
            f"/v1/admin/events/{unpub_id}/withdraw",
            headers={"Authorization": f"Bearer {prod_raw}"},
        )
        assert r403.status_code == 403
        assert r403.json()["code"] == "forbidden_admin_only"

        r404 = await client.post(
            f"/v1/admin/events/{uuid.uuid4()}/withdraw",
            json={"mode": "unpublish", "reason": "test"},
            headers=admin_hdr,
        )
        assert r404.status_code == 404

        # 3. Non-destructive mode="unpublish"
        r_unpub = await client.post(
            f"/v1/admin/events/{unpub_id}/withdraw",
            json={"mode": "unpublish", "reason": "pre-fix leaked past-GP B2B article"},
            headers=admin_hdr,
        )
        assert r_unpub.status_code == 200
        body = r_unpub.json()
        assert body["event_id"] == str(unpub_id)
        assert body["mode"] == "unpublish"
        assert body["previous_revision"] == 1
        assert body["revision"] == 2
        assert body["lifecycle"] == "cancelled"
        assert body["booking_status"] == "closed"
        assert body["booking_url"] is None
        assert body["withdrawn"] is True
        assert body["notification_type"] == "event_cancelled"

        # Audit trail intact: rev 1 preserved, rev 2 added, notification emitted
        assert (unpub_id, 1) in session.revisions
        assert (unpub_id, 2) in session.revisions
        assert session.revisions[(unpub_id, 2)].decided_by == ADMIN_WITHDRAW_DECIDED_BY
        assert session.revisions[(unpub_id, 2)].booking_url is None
        assert session.events[unpub_id].current_revision == 2
        assert len(session.notifications) == 1
        assert session.notifications[0].notification_type == "event_cancelled"
        assert session.notifications[0].payload["withdrawn"] is True

        # Idempotent replay does not bump revision or emit duplicate notification
        r_unpub2 = await client.post(
            f"/v1/admin/events/{unpub_id}/withdraw",
            json={"mode": "unpublish", "reason": "duplicate call"},
            headers=admin_hdr,
        )
        assert r_unpub2.status_code == 200
        assert r_unpub2.json()["revision"] == 2
        assert len(session.notifications) == 1

        # GET /v1/events/{unpub_id} returns 404 event_withdrawn
        r_get = await client.get(f"/v1/events/{unpub_id}")
        assert r_get.status_code == 404
        assert r_get.json()["code"] == "event_withdrawn"

        # 4. Non-destructive mode="cancel" strips booking_url & bumps revision
        r_cancel = await client.post(
            f"/v1/admin/events/{cancel_id}/withdraw",
            json={"mode": "cancel", "reason": "organizer cancelled event"},
            headers=admin_hdr,
        )
        assert r_cancel.status_code == 200
        c_body = r_cancel.json()
        assert c_body["mode"] == "cancel"
        assert c_body["revision"] == 2
        assert c_body["lifecycle"] == "cancelled"
        assert c_body["booking_status"] == "closed"
        assert c_body["booking_url"] is None
        assert c_body["withdrawn"] is False
        assert session.revisions[(cancel_id, 2)].decided_by == ADMIN_CANCEL_DECIDED_BY
        assert len(session.notifications) == 2
        assert session.notifications[1].payload["withdrawn"] is False


def test_full_revision_sync_chain_booking_schedule_venue_driver_and_cancel() -> None:
    """Proves meaningful changes advance revision 1 -> 2 -> 3 on ONE stable event_id
    (zero duplicates) and emit `/v1/events/changes` notification deltas cleanly.
    """
    from paddock_service.intelligence import CandidateEventRecord
    from paddock_service.models import EventRevisionModel
    from paddock_service.notifications import build_notifications_for_revision

    event_id = uuid.uuid4()
    obs_id = uuid.uuid4()
    t1 = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    t3 = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)

    # Revision 1: initial open event
    facts_r1 = EventFacts(
        title="Williams 2027 Season Launch Fan Zone",
        kind=EventKind.POPUP,
        organizer="Williams Racing",
        location="London, UK",
        start_date=date(2027, 2, 8),
        end_date=date(2027, 2, 8),
        booking_url="https://www.williamsf1.com/events/2027-launch",
        lifecycle=EventLifecycle.SCHEDULED,
    )
    dec1 = resolve_observation(
        source_id="paddock-official-web-radar",
        source_tier=AuthorityTier(2),
        external_key="williams-2027-launch",
        observed_at=t1,
        facts=facts_r1,
        existing_events=[],
        authoritative_first_party=True,
    )
    assert dec1.action == "create_event"
    assert dec1.next_revision == 1
    rev1_model = EventRevisionModel(
        event_id=event_id,
        revision=1,
        kind="popup",
        activity_category="team_fan_event",
        lifecycle="scheduled",
        booking_status="open",
        title=facts_r1.title,
        organizer=facts_r1.organizer,
        location=facts_r1.location,
        venue="Battersea Power Station",
        start_date=facts_r1.start_date,
        end_date=facts_r1.end_date,
        booking_url=facts_r1.booking_url,
        drivers=["Alex Albon"],
        conflict_evidence=[],
        primary_observation_id=obs_id,
        published_at=t1,
        decided_by="resolver-v2",
        reason="rev1",
    )
    notifs_r1 = build_notifications_for_revision(
        event_id=event_id,
        revision=1,
        new_rev=rev1_model,
        prev_rev=None,
        created_at=t1,
        source_id="paddock-official-web-radar",
    )
    assert [n.notification_type for n in notifs_r1] == ["event_created"]

    # Revision 2: booking open -> sold_out + date change + venue change + new driver
    cand_r1 = CandidateEventRecord(
        event_id=event_id,
        revision=1,
        facts=facts_r1,
        primary_source_id="paddock-official-web-radar",
        primary_tier=AuthorityTier(2),
        primary_observed_at=t1,
        aliases=(("paddock-official-web-radar", "williams-2027-launch"),),
    )
    facts_r2 = EventFacts(
        title="Williams 2027 Season Launch Fan Zone",
        kind=EventKind.POPUP,
        organizer="Williams Racing",
        location="London, UK",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 10),
        booking_url="https://www.williamsf1.com/events/2027-launch",
        lifecycle=EventLifecycle.SCHEDULED,
    )
    dec2 = resolve_observation(
        source_id="paddock-official-web-radar",
        source_tier=AuthorityTier(2),
        external_key="williams-2027-launch",
        observed_at=t2,
        facts=facts_r2,
        existing_events=[cand_r1],
        authoritative_first_party=True,
    )
    assert dec2.action == "publish_revision"
    assert dec2.matched_event_id == event_id  # zero duplicate events!
    assert dec2.next_revision == 2
    assert dec2.merged_facts is not None
    assert dec2.merged_facts.start_date == date(2027, 2, 10)

    rev2_model = EventRevisionModel(
        event_id=event_id,
        revision=2,
        kind="popup",
        activity_category="team_fan_event",
        lifecycle="scheduled",
        booking_status="sold_out",
        title=facts_r2.title,
        organizer=facts_r2.organizer,
        location=facts_r2.location,
        venue="ExCeL London",
        start_date=facts_r2.start_date,
        end_date=facts_r2.end_date,
        booking_url=facts_r2.booking_url,
        drivers=["Alex Albon", "Carlos Sainz"],
        conflict_evidence=[],
        primary_observation_id=obs_id,
        published_at=t2,
        decided_by="resolver-v2",
        reason="rev2",
    )
    notifs_r2 = build_notifications_for_revision(
        event_id=event_id,
        revision=2,
        new_rev=rev2_model,
        prev_rev=rev1_model,
        created_at=t2,
        source_id="paddock-official-web-radar",
    )
    types_r2 = {n.notification_type for n in notifs_r2}
    assert "booking_sold_out" in types_r2
    assert "schedule_revised" in types_r2

    # Revision 3: cancellation
    cand_r2 = CandidateEventRecord(
        event_id=event_id,
        revision=2,
        facts=facts_r2,
        primary_source_id="paddock-official-web-radar",
        primary_tier=AuthorityTier(2),
        primary_observed_at=t2,
        aliases=(("paddock-official-web-radar", "williams-2027-launch"),),
    )
    facts_r3 = EventFacts(
        title="Williams 2027 Season Launch Fan Zone",
        kind=EventKind.POPUP,
        organizer="Williams Racing",
        location="London, UK",
        start_date=date(2027, 2, 10),
        end_date=date(2027, 2, 10),
        booking_url=None,
        lifecycle=EventLifecycle.CANCELLED,
    )
    dec3 = resolve_observation(
        source_id="paddock-official-web-radar",
        source_tier=AuthorityTier(2),
        external_key="williams-2027-launch",
        observed_at=t3,
        facts=facts_r3,
        existing_events=[cand_r2],
        authoritative_first_party=True,
    )
    assert dec3.action == "publish_revision"
    assert dec3.matched_event_id == event_id
    assert dec3.next_revision == 3

    rev3_model = EventRevisionModel(
        event_id=event_id,
        revision=3,
        kind="popup",
        activity_category="team_fan_event",
        lifecycle="cancelled",
        booking_status="closed",
        title=facts_r3.title,
        organizer=facts_r3.organizer,
        location=facts_r3.location,
        venue="ExCeL London",
        start_date=facts_r3.start_date,
        end_date=facts_r3.end_date,
        booking_url=None,
        drivers=["Alex Albon", "Carlos Sainz"],
        conflict_evidence=[],
        primary_observation_id=obs_id,
        published_at=t3,
        decided_by="resolver-v2",
        reason="rev3",
    )
    notifs_r3 = build_notifications_for_revision(
        event_id=event_id,
        revision=3,
        new_rev=rev3_model,
        prev_rev=rev2_model,
        created_at=t3,
        source_id="paddock-official-web-radar",
    )
    assert any(n.notification_type == "event_cancelled" for n in notifs_r3)




