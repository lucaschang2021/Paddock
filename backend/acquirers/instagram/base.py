"""Base protocol, normalized models, checkpointing, and compliance guards for Instagram adapters."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

from paddock_service.social_sources import (
    SocialPlatform,
    SocialSourceValidationError,
    validate_source,
)

HANDLE_RE = re.compile(r"^[a-z0-9._]{1,30}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")

# Hard compliance denylist: WeChat Official Accounts and untrusted short-link redirects are excluded.
# Direct post URLs on instagram/xiaohongshu/douyin/threads are validated fail-closed via social_sources.
DISALLOWED_PLATFORM_DOMAINS: frozenset[str] = frozenset(
    {
        "xhslink.com",
        "v.douyin.com",
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "www.wechat.com",
    }
)

DISALLOWED_HANDLE_MARKERS: tuple[str, ...] = (
    "xhslink",
    "weixin",
    "wechat",
)

_SOCIAL_HOST_TO_PLATFORM: dict[str, SocialPlatform] = {
    "instagram.com": SocialPlatform.INSTAGRAM,
    "www.instagram.com": SocialPlatform.INSTAGRAM,
    "xiaohongshu.com": SocialPlatform.XIAOHONGSHU,
    "www.xiaohongshu.com": SocialPlatform.XIAOHONGSHU,
    "douyin.com": SocialPlatform.DOUYIN,
    "www.douyin.com": SocialPlatform.DOUYIN,
    "threads.com": SocialPlatform.THREADS,
    "www.threads.com": SocialPlatform.THREADS,
    "threads.net": SocialPlatform.THREADS,
    "www.threads.net": SocialPlatform.THREADS,
}


class AdapterKind(StrEnum):
    MUSE = "muse"
    BUSINESS_DISCOVERY = "business_discovery"
    CONNECTOR = "connector"


class AccountCategory(StrEnum):
    SPONSOR = "sponsor"
    REGIONAL_BRAND = "regional_brand"
    VENUE_CIRCUIT = "venue_circuit"
    INDEPENDENT_ORGANIZER = "independent_organizer"
    OFFICIAL_TEAM = "official_team"


class MediaType(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    CAROUSEL = "carousel"
    REEL = "reel"
    UNKNOWN = "unknown"


class InstagramAdapterError(RuntimeError):
    """Base error raised by Instagram source adapters."""

    def __init__(self, message: str, *, code: str = "instagram_adapter_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AdapterConfigError(InstagramAdapterError):
    """Raised when required adapter configuration is missing or invalid (fail-closed)."""

    def __init__(self, message: str, *, code: str = "adapter_not_configured") -> None:
        super().__init__(message, code=code)


class PermissionBoundaryError(InstagramAdapterError):
    """Raised when an account/API permission boundary (e.g. personal IG token) is violated."""

    def __init__(self, message: str, *, code: str = "permission_boundary_violation") -> None:
        super().__init__(message, code=code)


class RateLimitBackoffError(InstagramAdapterError):
    """Raised when an upstream rate limit or usage budget threshold is reached."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: float,
        usage_pct: float | None = None,
        code: str = "rate_limit_backoff",
    ) -> None:
        super().__init__(message, code=code)
        self.retry_after_seconds = retry_after_seconds
        self.usage_pct = usage_pct


def normalize_handle(handle: str) -> str:
    """Normalize an Instagram handle and enforce format + disallowed-platform checks."""
    cleaned = handle.strip().lstrip("@").lower()
    if not cleaned or not HANDLE_RE.fullmatch(cleaned):
        raise InstagramAdapterError(
            f"Invalid Instagram handle: {handle!r}", code="invalid_handle"
        )
    for marker in DISALLOWED_HANDLE_MARKERS:
        if marker in cleaned:
            raise PermissionBoundaryError(
                f"Disallowed platform marker {marker!r} in handle {handle!r}",
                code="disallowed_platform",
            )
    return cleaned


def assert_allowed_platform_url(url: str) -> str:
    """Validate URL, block WeChat/shortlinks, and fail-closed validate social direct post URLs."""
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise InstagramAdapterError(f"Invalid URL: {url!r}", code="invalid_url")
    host = (parsed.hostname or "").lower()
    for blocked in DISALLOWED_PLATFORM_DOMAINS:
        if host == blocked or host.endswith(f".{blocked}"):
            raise PermissionBoundaryError(
                f"Disallowed platform domain: {host}",
                code="disallowed_platform",
            )
    social_platform = _SOCIAL_HOST_TO_PLATFORM.get(host)
    if social_platform is not None:
        try:
            return validate_source(social_platform.value, cleaned)
        except SocialSourceValidationError as exc:
            raise PermissionBoundaryError(
                f"Invalid {social_platform.value} post URL: {exc.message}",
                code=exc.code,
            ) from exc
    return cleaned


def parse_utc_datetime(value: str | datetime) -> datetime:
    """Parse an ISO-8601 string or datetime into timezone-aware UTC."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_raw_sha256(payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest of a raw adapter payload."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def normalize_media_type(raw: str | None) -> MediaType:
    """Normalize platform media type strings into MediaType enum."""
    if not raw:
        return MediaType.UNKNOWN
    lowered = raw.strip().lower()
    if lowered in {"image", "photo", "graphimage"}:
        return MediaType.IMAGE
    if lowered in {"video", "graphvideo"}:
        return MediaType.VIDEO
    if lowered in {"carousel", "carousel_album", "graphsidecar", "sidecar"}:
        return MediaType.CAROUSEL
    if lowered in {"reel", "reels", "clips"}:
        return MediaType.REEL
    return MediaType.UNKNOWN


@dataclass(frozen=True, slots=True)
class InstagramCheckpoint:
    """Incremental cursor state persisted per (adapter, handle)."""

    handle: str
    last_post_id: str | None = None
    last_published_at: datetime | None = None
    cursor: str | None = None
    seen_post_ids: tuple[str, ...] = ()
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "handle": self.handle,
            "last_post_id": self.last_post_id,
            "last_published_at": (
                self.last_published_at.astimezone(UTC).isoformat()
                if self.last_published_at is not None
                else None
            ),
            "cursor": self.cursor,
            "seen_post_ids": list(self.seen_post_ids),
            "updated_at": (
                self.updated_at.astimezone(UTC).isoformat()
                if self.updated_at is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> InstagramCheckpoint:
        last_pub = data.get("last_published_at")
        upd = data.get("updated_at")
        raw_seen = data.get("seen_post_ids") or ()
        return cls(
            handle=normalize_handle(str(data["handle"])),
            last_post_id=str(data["last_post_id"]) if data.get("last_post_id") else None,
            last_published_at=parse_utc_datetime(last_pub) if last_pub else None,
            cursor=str(data["cursor"]) if data.get("cursor") else None,
            seen_post_ids=tuple(str(item) for item in raw_seen),
            updated_at=parse_utc_datetime(upd) if upd else None,
        )


@dataclass(frozen=True, slots=True)
class InstagramPost:
    """Normalized Instagram post record emitted by all WP-2 adapters."""

    post_id: str
    account_handle: str
    account_tier: int
    caption: str
    media_type: MediaType
    media_urls: tuple[str, ...]
    permalink: str
    published_at: datetime
    location_name: str | None
    raw_sha256: str
    adapter_kind: AdapterKind
    checkpoint_cursor: str | None = None

    def __post_init__(self) -> None:
        if not self.post_id.strip():
            raise InstagramAdapterError("post_id cannot be blank", code="invalid_post")
        object.__setattr__(self, "account_handle", normalize_handle(self.account_handle))
        if not 1 <= self.account_tier <= 5:
            raise InstagramAdapterError(
                f"account_tier must be 1..5, got {self.account_tier}",
                code="invalid_post",
            )
        assert_allowed_platform_url(self.permalink)
        for media_url in self.media_urls:
            assert_allowed_platform_url(media_url)
        if not SHA256_RE.fullmatch(self.raw_sha256):
            raise InstagramAdapterError(
                f"raw_sha256 must be 64 lowercase hex chars, got {self.raw_sha256!r}",
                code="invalid_post",
            )
        object.__setattr__(self, "published_at", parse_utc_datetime(self.published_at))


@dataclass(frozen=True, slots=True)
class AdapterFetchResult:
    """Result returned by InstagramSourceAdapter.fetch_since()."""

    handle: str
    adapter_kind: AdapterKind
    posts: tuple[InstagramPost, ...]
    next_checkpoint: InstagramCheckpoint
    rate_limit_remaining: int | None = None
    retry_after_seconds: float | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AdapterHealthCheck:
    """Startup/readiness report for an Instagram source adapter."""

    adapter_kind: AdapterKind
    configured: bool
    ready: bool
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class InstagramSourceAdapter(Protocol):
    """Protocol implemented independently by Muse, Business Discovery, and Connector adapters."""

    adapter_kind: AdapterKind

    def startup_check(self) -> AdapterHealthCheck: ...

    async def fetch_since(
        self,
        handle: str,
        checkpoint: InstagramCheckpoint | None = None,
        *,
        limit: int = 50,
    ) -> AdapterFetchResult: ...


def filter_incremental_posts(
    handle: str,
    posts: Sequence[InstagramPost],
    checkpoint: InstagramCheckpoint | None,
    *,
    cursor_override: str | None = None,
) -> tuple[list[InstagramPost], InstagramCheckpoint]:
    """Deduplicate and filter posts strictly newer than checkpoint, returning updated cursor."""
    norm_handle = normalize_handle(handle)
    seen_before = set(checkpoint.seen_post_ids) if checkpoint is not None else set()
    if checkpoint is not None and checkpoint.last_post_id:
        seen_before.add(checkpoint.last_post_id)

    last_pub = checkpoint.last_published_at if checkpoint is not None else None
    last_id = checkpoint.last_post_id if checkpoint is not None else None

    deduped_by_id: dict[str, InstagramPost] = {}
    for post in posts:
        if post.account_handle != norm_handle:
            continue
        if post.post_id in seen_before:
            continue
        if last_pub is not None:
            if post.published_at < last_pub:
                continue
            if post.published_at == last_pub and last_id is not None and post.post_id <= last_id:
                continue
        existing = deduped_by_id.get(post.post_id)
        if existing is None or post.published_at > existing.published_at:
            deduped_by_id[post.post_id] = post

    ordered = sorted(deduped_by_id.values(), key=lambda p: (p.published_at, p.post_id))
    if not ordered:
        next_cp = (
            checkpoint
            if checkpoint is not None
            else InstagramCheckpoint(handle=norm_handle, cursor=cursor_override)
        )
        if cursor_override is not None and next_cp.cursor != cursor_override:
            next_cp = InstagramCheckpoint(
                handle=next_cp.handle,
                last_post_id=next_cp.last_post_id,
                last_published_at=next_cp.last_published_at,
                cursor=cursor_override,
                seen_post_ids=next_cp.seen_post_ids,
                updated_at=datetime.now(UTC),
            )
        return [], next_cp

    newest = ordered[-1]
    boundary_ids = {
        p.post_id for p in ordered if p.published_at == newest.published_at
    }
    if last_pub is not None and newest.published_at == last_pub:
        boundary_ids.update(seen_before)
    merged_seen = tuple(sorted(boundary_ids))[-64:]
    next_cursor = cursor_override or newest.checkpoint_cursor or (
        f"{newest.published_at.astimezone(UTC).isoformat()}|{newest.post_id}"
    )
    next_cp = InstagramCheckpoint(
        handle=norm_handle,
        last_post_id=newest.post_id,
        last_published_at=newest.published_at,
        cursor=next_cursor,
        seen_post_ids=merged_seen,
        updated_at=datetime.now(UTC),
    )
    return ordered, next_cp
