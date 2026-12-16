"""Self-contained Python 3.12 stdlib-only Muse v3 Autonomous Multi-Platform Runtime Kit.

Drop this single file into Muse Cloud (`/workspace/paddock/muse_cloud_direct_bundle.py`).
Requires ZERO third-party packages and ZERO imports from `paddock_service` or `acquirers`.

Capabilities (v3):
- 5 Muse channels: `official`, `instagram`, `xiaohongshu`, `douyin`, `threads`
- Strict fail-closed social URL validation & canonicalization (blocks WeChat, shortlinks,
  query/tracking params, fragments, redirects, and platform mismatches)
- `translate_paddock_event_v1()` mapping Muse `paddock-event/1` directly to Paddock v1.2
  `POST /v1/observations` (preserving `date_unknown` / unknown fields as `None`)
- Persistent SQLite Adaptive Account/Source Scheduler (`source_schedule`: FAST 5-15m for
  high-yield / race-weekend / imminent-booking, NORMAL 30-60m, SLOW 6-24h for quiet
  accounts, immediate HTTP 429 stop + exponential backoff)
- Persistent SQLite Continuous Change-Tracking Engine (`known_events`: diffs dates, venue,
  city, booking_status, booking_url, drivers, lifecycle; emits revisions preserving
  `external_key` and skips unchanged no-ops)
- Explicit Acquisition Status Telemetry (`emit_acquisition_result`: cleanly separates
  healthy zero-result `not_modified` from `failed` with `platform_blocked`,
  `auth_required`, `rate_limited_429`, `browser_timeout`)
- Durable SQLite outbox (`outbox_queue`), exponential backoff on `429`/`5xx`, dead-lettering
  after 5 permanent `4xx` errors, and `POST /v1/producer-runs` heartbeats.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

DEFAULT_API_BASE_URL = "https://paddock-api.vercel.app"
DEFAULT_SOURCE_ID = "muse-instagram-cloud"
DEFAULT_EXTRACTOR_VERSION = "muse-cloud-v3-bundle"
MAX_URL_LENGTH = 2048
MAX_PERMANENT_4XX_FAILURES = 5

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DISALLOWED_DOMAINS = frozenset(
    {
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "www.wechat.com",
        "wx.qq.com",
        "weixin.sogou.com",
        "xhslink.com",
        "v.douyin.com",
        "iesdouyin.com",
        "instagr.am",
        "l.instagram.com",
        "l.threads.net",
        "bit.ly",
        "t.co",
        "tinyurl.com",
    }
)
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
NON_RETRYABLE_STATUS_CODES = frozenset({400, 401, 403, 409, 422})

PLATFORM_TO_SOURCE_ID: dict[str, str] = {
    "official": "muse-official-cloud",
    "instagram": "muse-instagram-cloud",
    "xiaohongshu": "muse-xiaohongshu-cloud",
    "douyin": "muse-douyin-cloud",
    "threads": "muse-threads-cloud",
}
ACQUISITION_ERROR_CODES = frozenset(
    {
        "platform_blocked",
        "auth_required",
        "rate_limited_429",
        "browser_timeout",
        "network_error",
        "outbox_delivery_errors",
        "extractor_error",
    }
)
_CONFIDENCE_TO_SCORE: dict[str, float] = {
    "low": 0.35,
    "medium": 0.65,
    "high": 0.90,
}
_SHA256_HEX_RE = re.compile(r"\A[a-f0-9]{64}\Z")

# Adaptive polling bounds (seconds)
FAST_IMMINENT_INTERVAL = 300      # 5 min
FAST_RACE_WEEKEND_INTERVAL = 600  # 10 min
FAST_HIGH_YIELD_INTERVAL = 900    # 15 min
NORMAL_OFFICIAL_INTERVAL = 1800   # 30 min
NORMAL_SOCIAL_INTERVAL = 3600     # 60 min
SLOW_MIN_INTERVAL = 21600         # 6 h
SLOW_MAX_INTERVAL = 86400         # 24 h

TRACKED_REVISION_FIELDS: tuple[str, ...] = (
    "title",
    "organizer",
    "location",
    "region",
    "venue",
    "start_date",
    "end_date",
    "starts_at",
    "ends_at",
    "time_zone",
    "booking_status",
    "booking_url",
    "drivers",
    "lifecycle",
    "official_announcement_url",
)


# ---------------------------------------------------------------------------
# Strict Fail-Closed 4-Platform Social URL Validator (Stdlib Port)
# ---------------------------------------------------------------------------


class SocialPlatform(StrEnum):
    INSTAGRAM = "instagram"
    XIAOHONGSHU = "xiaohongshu"
    DOUYIN = "douyin"
    THREADS = "threads"


SUPPORTED_PLATFORMS: frozenset[str] = frozenset(p.value for p in SocialPlatform)

_MAX_PLATFORM_LENGTH = 32
_SHORTCODE_RE = re.compile(r"\A[A-Za-z0-9_-]{5,64}\Z")
_XHS_NOTE_ID_RE = re.compile(r"\A[0-9a-f]{24}\Z")
_DOUYIN_ITEM_ID_RE = re.compile(r"\A[1-9][0-9]{15,19}\Z")
_THREADS_HANDLE_RE = re.compile(r"\A[A-Za-z0-9_](?:[A-Za-z0-9._]{0,28}[A-Za-z0-9_])?\Z")

_INSTAGRAM_POST_TYPES = frozenset({"p", "reel", "reels", "tv"})
_DOUYIN_POST_TYPES = frozenset({"video", "note"})
_PLATFORM_HOSTS: dict[SocialPlatform, frozenset[str]] = {
    SocialPlatform.INSTAGRAM: frozenset({"www.instagram.com", "instagram.com"}),
    SocialPlatform.XIAOHONGSHU: frozenset({"www.xiaohongshu.com", "xiaohongshu.com"}),
    SocialPlatform.DOUYIN: frozenset({"www.douyin.com", "douyin.com"}),
    SocialPlatform.THREADS: frozenset(
        {"www.threads.com", "threads.com", "www.threads.net", "threads.net"}
    ),
}
_HOST_TO_PLATFORM: dict[str, SocialPlatform] = {
    host: platform for platform, hosts in _PLATFORM_HOSTS.items() for host in hosts
}


class SocialSourceValidationError(ValueError):
    def __init__(self, message: str, *, code: str = "invalid_social_source") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _normalize_platform(platform: str) -> SocialPlatform:
    if (
        not isinstance(platform, str)
        or not platform
        or len(platform) > _MAX_PLATFORM_LENGTH
        or not platform.isascii()
        or any(ord(ch) <= 32 or ord(ch) == 127 for ch in platform)
    ):
        raise SocialSourceValidationError(
            f"invalid platform identifier: {platform!r}", code="invalid_platform"
        )
    lowered = platform.lower()
    if lowered not in SUPPORTED_PLATFORMS:
        raise SocialSourceValidationError(
            f"unsupported platform: {platform!r}", code="unsupported_platform"
        )
    return SocialPlatform(lowered)


def _is_valid_shortcode(token: str) -> bool:
    return bool(_SHORTCODE_RE.fullmatch(token)) and any(ch.isalnum() for ch in token)


def _extract_path_segments(path: str) -> list[str]:
    if not path or not path.startswith("/"):
        raise SocialSourceValidationError("URL must include a direct post path", code="invalid_path")
    if "//" in path:
        raise SocialSourceValidationError("URL path must not contain //", code="double_slash")
    trimmed = path[:-1] if path.endswith("/") else path
    if not trimmed:
        raise SocialSourceValidationError("URL path must point to a direct post", code="invalid_path")
    segments = trimmed[1:].split("/")
    if any(seg in {"", ".", ".."} for seg in segments):
        raise SocialSourceValidationError("URL path traversal disallowed", code="path_traversal")
    return segments


def validate_source(platform: str, url: str) -> str:
    """Validate and canonicalize a direct social post URL (4 supported platforms)."""
    norm_platform = _normalize_platform(platform)
    if not isinstance(url, str) or not url or len(url) > MAX_URL_LENGTH:
        raise SocialSourceValidationError("invalid URL length", code="invalid_url_length")
    if any(not (0x21 <= ord(ch) <= 0x7E) for ch in url):
        raise SocialSourceValidationError(
            "url must contain printable ASCII without whitespace", code="invalid_url_characters"
        )
    for bad, code in (
        ("\\", "backslash_disallowed"),
        ("%", "percent_encoding_disallowed"),
        ("?", "query_disallowed"),
        ("#", "fragment_disallowed"),
    ):
        if bad in url:
            raise SocialSourceValidationError(f"{code}: {url!r}", code=code)
    if url[:8].lower() != "https://" or len(url) <= 8 or url[8] == "/":
        raise SocialSourceValidationError("https://<host>/... required", code="https_required")

    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise SocialSourceValidationError("https:// required", code="https_required")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SocialSourceValidationError("userinfo disallowed", code="userinfo_disallowed")
    if ":" in parsed.netloc or "[" in parsed.netloc or "]" in parsed.netloc:
        raise SocialSourceValidationError("ports/IPs disallowed", code="port_or_ip_disallowed")

    host = parsed.netloc.lower()
    if parsed.hostname != host:
        raise SocialSourceValidationError("ambiguous URL host", code="ambiguous_host")
    if host not in _PLATFORM_HOSTS[norm_platform]:
        actual = _HOST_TO_PLATFORM.get(host)
        if actual is not None:
            raise SocialSourceValidationError(
                f"platform mismatch: declared {norm_platform.value!r}, got {actual.value!r}",
                code="platform_mismatch",
            )
        raise SocialSourceValidationError(
            f"host {host!r} disallowed for {norm_platform.value!r}", code="disallowed_host"
        )

    segments = _extract_path_segments(parsed.path)
    if norm_platform is SocialPlatform.INSTAGRAM:
        if len(segments) != 2 or segments[0] not in _INSTAGRAM_POST_TYPES:
            raise SocialSourceValidationError("invalid Instagram path", code="invalid_instagram_path")
        if not _is_valid_shortcode(segments[1]):
            raise SocialSourceValidationError(
                "invalid Instagram shortcode", code="invalid_instagram_shortcode"
            )
        kind = "reel" if segments[0] == "reels" else segments[0]
        return f"https://www.instagram.com/{kind}/{segments[1]}/"

    if norm_platform is SocialPlatform.XIAOHONGSHU:
        if len(segments) == 2 and segments[0] == "explore":
            note_id = segments[1]
        elif len(segments) == 3 and segments[0] == "discovery" and segments[1] == "item":
            note_id = segments[2]
        else:
            raise SocialSourceValidationError(
                "invalid Xiaohongshu path", code="invalid_xiaohongshu_path"
            )
        if not _XHS_NOTE_ID_RE.fullmatch(note_id):
            raise SocialSourceValidationError(
                "Xiaohongshu note ID must be 24 lowercase hex chars",
                code="invalid_xiaohongshu_note_id",
            )
        return f"https://www.xiaohongshu.com/explore/{note_id}"

    if norm_platform is SocialPlatform.DOUYIN:
        if len(segments) != 2 or segments[0] not in _DOUYIN_POST_TYPES:
            raise SocialSourceValidationError("invalid Douyin path", code="invalid_douyin_path")
        if not _DOUYIN_ITEM_ID_RE.fullmatch(segments[1]):
            raise SocialSourceValidationError(
                "invalid Douyin item ID", code="invalid_douyin_item_id"
            )
        return f"https://www.douyin.com/{segments[0]}/{segments[1]}"

    if len(segments) != 3 or not segments[0].startswith("@") or segments[1] != "post":
        raise SocialSourceValidationError("invalid Threads path", code="invalid_threads_path")
    handle = segments[0][1:]
    if (
        ".." in handle
        or not _THREADS_HANDLE_RE.fullmatch(handle)
        or not any(ch.isalnum() for ch in handle)
    ):
        raise SocialSourceValidationError("invalid Threads handle", code="invalid_threads_handle")
    if not _is_valid_shortcode(segments[2]):
        raise SocialSourceValidationError(
            "invalid Threads shortcode", code="invalid_threads_shortcode"
        )
    return f"https://www.threads.com/@{handle.lower()}/post/{segments[2]}"


# ---------------------------------------------------------------------------
# Client Errors & HTTP Transport
# ---------------------------------------------------------------------------


class MuseCloudClientError(RuntimeError):
    def __init__(self, message: str, *, code: str = "muse_cloud_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class NonRetryableDeliveryError(MuseCloudClientError):
    def __init__(
        self, status_code: int, code: str, message: str, *, response_body: str = ""
    ) -> None:
        super().__init__(f"HTTP {status_code} ({code}): {message}", code=code)
        self.status_code = status_code
        self.response_body = response_body


class RetryExhaustedError(MuseCloudClientError):
    def __init__(self, message: str, *, last_status_code: int | None = None) -> None:
        super().__init__(message, code="retry_exhausted")
        self.last_status_code = last_status_code


@dataclass(frozen=True, slots=True)
class HttpResponseData:
    status_code: int
    body: str
    headers: Mapping[str, str] = field(default_factory=dict)


class HttpTransport(Protocol):
    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class UrllibHttpTransport:
    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData:
        req = urllib.request.Request(
            url=url, data=body_bytes, headers=dict(headers), method="POST"
        )
        try:
            opener = urllib.request.build_opener(_NoRedirect())
            with opener.open(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                resp_hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return HttpResponseData(
                    status_code=int(resp.status), body=raw, headers=resp_hdrs
                )
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            resp_hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            return HttpResponseData(status_code=int(exc.code), body=raw, headers=resp_hdrs)
        except urllib.error.URLError as exc:
            raise TimeoutError(f"Network transport error: {exc.reason}") from exc


def validate_api_base_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if (
        not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or any(c.isspace() for c in cleaned)
    ):
        raise MuseCloudClientError("Invalid Paddock API base URL", code="bad_api_url")
    if scheme == "https" or (scheme == "http" and host in LOOPBACK_HOSTS):
        return cleaned
    raise MuseCloudClientError(
        "PADDOCK_API_BASE_URL must use https://", code="insecure_api_url"
    )


def assert_allowed_url(
    url: str, *, require_https: bool = True, platform: str | None = None
) -> str:
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host or (require_https and scheme != "https"):
        raise MuseCloudClientError(f"Invalid URL: {url!r}", code="invalid_url")
    for blocked in DISALLOWED_DOMAINS:
        if host == blocked or host.endswith(f".{blocked}"):
            raise MuseCloudClientError(
                f"Disallowed platform domain: {host}", code="disallowed_platform"
            )
    if platform is not None and platform != "official":
        try:
            return validate_source(platform, cleaned)
        except SocialSourceValidationError as exc:
            raise MuseCloudClientError(exc.message, code=exc.code) from exc
    social_platform = _HOST_TO_PLATFORM.get(host)
    if social_platform is not None and platform != "official":
        try:
            return validate_source(social_platform.value, cleaned)
        except SocialSourceValidationError as exc:
            raise MuseCloudClientError(exc.message, code=exc.code) from exc
    return cleaned


def canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def compute_sha256_hex(data: bytes | Mapping[str, Any]) -> str:
    raw = canonical_json_bytes(data) if isinstance(data, Mapping) else data
    return hashlib.sha256(raw).hexdigest()


def build_observation_idempotency_key(
    *, source_id: str, post_id: str, body_sha256: str
) -> str:
    clean_post = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in post_id.strip())
    key = f"muse-{source_id}-{clean_post}-{body_sha256[:16]}"
    if len(key) > 128 or not key.isascii():
        return "muse-" + compute_sha256_hex(key.encode("utf-8"))
    return key


def build_run_idempotency_key(*, run_id: str) -> str:
    clean_run = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in run_id.strip())
    if len(clean_run) > 119 or not clean_run.isascii() or clean_run != run_id:
        return "muse-run-" + compute_sha256_hex(run_id.encode("utf-8"))
    return f"muse-run-{clean_run}"


def default_state_db_path() -> Path:
    env_path = os.environ.get("PADDOCK_MUSE_STATE_DB", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".paddock-muse" / "state.db"


# ---------------------------------------------------------------------------
# Muse paddock-event/1 -> Paddock v1.2 Translator
# ---------------------------------------------------------------------------


def _infer_kind_and_category(event_type: str | None) -> tuple[str, str]:
    raw = (event_type or "").strip().lower()
    if "exhibition" in raw or "展" in raw:
        return "popup", "f1_exhibition"
    if "merch" in raw or "collab" in raw or "联名" in raw:
        return "merch_drop", "themed_exhibition_collab"
    if "watch" in raw or "arcade" in raw or "观赛" in raw:
        return "watch_party", "f1_arcade_event"
    if "driver" in raw or "appearance" in raw or "见面会" in raw:
        return "popup", "driver_appearance"
    if "fan" in raw or "showrun" in raw or "车迷" in raw:
        return "popup", "team_fan_event"
    if "sponsor" in raw or "activation" in raw:
        return "popup", "sponsor_activation"
    if "pop" in raw or "快闪" in raw:
        return "popup", "popup_store"
    return "popup", "other"


def _normalize_lifecycle(raw: str | None) -> str:
    val = (raw or "scheduled").strip().lower()
    if val in {"scheduled", "active", "confirmed", "upcoming"}:
        return "scheduled"
    if val in {"postponed", "delayed", "rescheduled"}:
        return "postponed"
    if val in {"cancelled", "canceled"}:
        return "cancelled"
    if val in {"completed", "ended", "finished"}:
        return "completed"
    raise MuseCloudClientError(f"Unsupported event lifecycle: {raw!r}", code="invalid_lifecycle")


def _normalize_booking_status(raw: str | None) -> str:
    val = (raw or "unknown").strip().lower()
    allowed = {"unknown", "announced", "open", "waitlist", "sold_out", "reopened", "closed"}
    if val in allowed:
        return val
    if val in {"sold-out", "full", "unavailable"}:
        return "sold_out"
    if val in {"available", "live", "on_sale"}:
        return "open"
    return "unknown"


def _parse_confidence_score(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        score = float(raw)
        if 0.0 <= score <= 1.0:
            return round(score, 4)
        raise MuseCloudClientError("confidence must be within [0, 1]", code="invalid_confidence")
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in _CONFIDENCE_TO_SCORE:
            return _CONFIDENCE_TO_SCORE[key]
        try:
            score = float(key)
            if 0.0 <= score <= 1.0:
                return round(score, 4)
        except ValueError:
            pass
    raise MuseCloudClientError(f"Unsupported confidence: {raw!r}", code="invalid_confidence")


def _parse_iso_datetime_str(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
    text = str(raw).strip()
    if not text:
        return None
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def translate_paddock_event_v1(
    packet: Mapping[str, Any],
    *,
    extractor_version: str = DEFAULT_EXTRACTOR_VERSION,
) -> dict[str, Any]:
    """Translate Muse `paddock-event/1` packet into Paddock v1.2 `POST /v1/observations` JSON."""
    if not isinstance(packet, Mapping):
        raise MuseCloudClientError("packet must be a mapping", code="invalid_packet")
    schema_ver = packet.get("schema_version")
    if schema_ver is not None and schema_ver != "paddock-event/1":
        raise MuseCloudClientError(
            f"Unsupported schema_version: {schema_ver!r}", code="unsupported_schema"
        )
    raw_rev = packet.get("revision")
    if raw_rev is not None and raw_rev not in ("fresh", "revision") and not isinstance(raw_rev, int):
        raise MuseCloudClientError(f"Unsupported revision: {raw_rev!r}", code="invalid_revision")

    event_obj = packet.get("event")
    item: dict[str, Any] = dict(event_obj) if isinstance(event_obj, Mapping) else dict(packet)
    for env_key in (
        "event_id",
        "content_hash",
        "idempotency_key",
        "confidence",
        "observed_at",
        "published_at",
        "post_published_at",
        "last_verified_at",
        "platform",
        "source_platform",
        "source_url",
        "official_announcement_url",
    ):
        if env_key in packet and env_key not in item and packet[env_key] is not None:
            item[env_key] = packet[env_key]

    platform_raw = str(
        item.get("platform") or item.get("source_platform") or "instagram"
    ).strip().lower()
    if platform_raw not in PLATFORM_TO_SOURCE_ID:
        raise MuseCloudClientError(
            f"Unsupported Muse platform: {platform_raw!r}", code="unsupported_platform"
        )
    source_id = PLATFORM_TO_SOURCE_ID[platform_raw]

    raw_source_url = str(
        item.get("source_url")
        or item.get("post_url")
        or item.get("permalink")
        or (item.get("official_announcement_url") if platform_raw == "official" else "")
        or (item.get("announcement") if platform_raw == "official" else "")
        or ""
    ).strip()
    if not raw_source_url:
        raise MuseCloudClientError("source_url is required", code="missing_source_url")
    canonical_source_url = assert_allowed_url(
        raw_source_url, require_https=True, platform=platform_raw
    )

    title = str(item.get("event_name") or item.get("title") or "").strip()
    if not title:
        raise MuseCloudClientError("event_name or title is required", code="missing_title")

    external_key = str(
        item.get("event_id") or item.get("external_key") or item.get("post_id") or ""
    ).strip()
    if not external_key:
        digest = compute_sha256_hex({"url": canonical_source_url, "title": title})[:24]
        external_key = f"muse-{platform_raw}-{digest}"
    external_key = external_key[:256]

    observed_at = (
        _parse_iso_datetime_str(item.get("last_verified_at") or item.get("observed_at"))
        or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    )
    announced_at = _parse_iso_datetime_str(
        item.get("announced_at") or item.get("post_published_at") or item.get("published_at")
    )
    raw_cat_hint = item.get("category") or item.get("event_type")
    inferred_kind, inferred_cat = _infer_kind_and_category(
        str(raw_cat_hint) if raw_cat_hint else None
    )
    kind = str(item["kind"]).strip().lower() if item.get("kind") else inferred_kind
    activity_category = (
        str(item["activity_category"]).strip().lower()
        if item.get("activity_category")
        else inferred_cat
    )
    lifecycle = _normalize_lifecycle(
        str(item.get("event_status") or item.get("lifecycle") or "scheduled")
    )
    booking_status = _normalize_booking_status(
        str(item.get("booking_status")) if item.get("booking_status") is not None else None
    )

    date_unknown = bool(item.get("date_unknown", False))
    starts_at = None if date_unknown else _parse_iso_datetime_str(
        item.get("start_datetime") or item.get("starts_at") or item.get("start")
    )
    ends_at = None if date_unknown else _parse_iso_datetime_str(
        item.get("end_datetime") or item.get("ends_at") or item.get("end")
    )
    raw_start_date = None if date_unknown else (item.get("start_date") or item.get("first_day"))
    raw_end_date = None if date_unknown else (item.get("end_date") or item.get("last_day"))
    start_date = str(raw_start_date).strip()[:10] if raw_start_date else None
    end_date = str(raw_end_date).strip()[:10] if raw_end_date else None

    city = str(item.get("city")).strip() if item.get("city") else None
    country = str(item.get("country")).strip() if item.get("country") else None
    venue = str(item.get("venue")).strip() if item.get("venue") else None
    region = str(item.get("region")).strip() if item.get("region") else None
    if not region and (city or country):
        region = ", ".join(p for p in (city, country) if p)
    location = str(item.get("location")).strip() if item.get("location") else None
    if not location:
        location = ", ".join(p for p in (venue, city, country) if p) or region

    raw_ann = (
        item.get("official_announcement_url")
        or item.get("announcement_url")
        or item.get("announcement")
    )
    official_announcement_url = (
        assert_allowed_url(str(raw_ann), require_https=True, platform="official")
        if raw_ann and str(raw_ann).strip()
        else (canonical_source_url if platform_raw == "official" else None)
    )
    raw_booking_url = item.get("booking_url")
    booking_url = (
        assert_allowed_url(str(raw_booking_url), require_https=True, platform="official")
        if raw_booking_url and str(raw_booking_url).strip()
        else None
    )
    raw_poster_url = item.get("poster_url")
    poster_url = (
        assert_allowed_url(str(raw_poster_url), require_https=True, platform="official")
        if raw_poster_url and str(raw_poster_url).strip()
        else None
    )
    raw_drivers = item.get("drivers") or []
    drivers = (
        [str(d).strip() for d in raw_drivers if str(d).strip()]
        if isinstance(raw_drivers, Sequence) and not isinstance(raw_drivers, str)
        else []
    )

    facts: dict[str, Any] = {
        "kind": kind,
        "activity_category": activity_category,
        "title": title,
        "organizer": str(item["organizer"]).strip() if item.get("organizer") else None,
        "team": str(item["team"]).strip().lower() if item.get("team") else None,
        "location": location,
        "region": region,
        "venue": venue,
        "start_date": start_date,
        "end_date": end_date,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "time_zone": str(item.get("timezone") or item.get("time_zone") or "").strip() or None,
        "booking_at": _parse_iso_datetime_str(item.get("booking_at")),
        "booking_channel": (
            str(item["booking_channel"]).strip() if item.get("booking_channel") else None
        ),
        "booking_url": booking_url,
        "booking_status": booking_status,
        "drivers": drivers,
        "official_announcement_url": official_announcement_url,
        "announced_at": announced_at,
        "summary": str(item["summary"]).strip() if item.get("summary") else None,
        "poster_url": poster_url,
        "lifecycle": lifecycle,
    }
    clean_facts = {k: v for k, v in facts.items() if v is not None}

    raw_hash = str(item.get("content_hash") or "").strip().lower()
    body_sha256 = (
        raw_hash
        if _SHA256_HEX_RE.fullmatch(raw_hash)
        else compute_sha256_hex(
            {
                "source_id": source_id,
                "external_key": external_key,
                "source_url": canonical_source_url,
                "facts": clean_facts,
            }
        )
    )
    payload: dict[str, Any] = {
        "source_id": source_id,
        "external_key": external_key,
        "source_url": canonical_source_url,
        "observed_at": observed_at,
        "body_sha256": body_sha256,
        "extractor_version": extractor_version,
        "facts": clean_facts,
    }
    quality_score = _parse_confidence_score(item.get("confidence", item.get("quality_score")))
    if quality_score is not None:
        payload["quality_score"] = quality_score
    return payload


def extract_semantic_snapshot(obs_payload: Mapping[str, Any]) -> dict[str, Any]:
    """Extract canonical revision-tracked snapshot from a translated observation payload."""
    facts = obs_payload.get("facts") or {}
    snap: dict[str, Any] = {}
    for field_name in TRACKED_REVISION_FIELDS:
        val = facts.get(field_name)
        if field_name == "drivers":
            snap[field_name] = sorted(str(x).strip() for x in (val or []) if str(x).strip())
        else:
            snap[field_name] = val
    return snap


# ---------------------------------------------------------------------------
# Durable SQLite Outbox + Adaptive Scheduler + Change-Tracking Store
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MuseCloudConfig:
    api_base_url: str
    bearer_token: str
    source_id: str = DEFAULT_SOURCE_ID
    state_db_path: Path = field(default_factory=default_state_db_path)
    extractor_version: str = DEFAULT_EXTRACTOR_VERSION
    timeout_seconds: float = 20.0
    max_retries: int = 4
    base_backoff_seconds: float = 1.0
    max_backoff_seconds: float = 30.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "api_base_url", validate_api_base_url(self.api_base_url))
        if not self.bearer_token or not self.bearer_token.strip():
            raise MuseCloudClientError("PADDOCK_MUSE_TOKEN is required", code="missing_token")

    @classmethod
    def from_env(cls) -> MuseCloudConfig:
        base_url = os.environ.get("PADDOCK_API_BASE_URL", DEFAULT_API_BASE_URL).strip()
        token = os.environ.get("PADDOCK_MUSE_TOKEN", "").strip()
        source_id = (
            os.environ.get("PADDOCK_MUSE_SOURCE_ID", DEFAULT_SOURCE_ID).strip()
            or DEFAULT_SOURCE_ID
        )
        return cls(api_base_url=base_url, bearer_token=token, source_id=source_id)


def compute_adaptive_interval_seconds(
    *,
    platform: str,
    current_interval: int,
    new_events_count: int,
    consecutive_empty: int,
    high_yield: bool = False,
    race_weekend_boost: bool = False,
    imminent_booking: bool = False,
) -> int:
    """Compute next polling cadence: FAST 5-15m, NORMAL 30-60m, SLOW 6-24h."""
    base = NORMAL_OFFICIAL_INTERVAL if platform == "official" else NORMAL_SOCIAL_INTERVAL
    if imminent_booking:
        return FAST_IMMINENT_INTERVAL
    if race_weekend_boost:
        return FAST_RACE_WEEKEND_INTERVAL
    if high_yield or new_events_count > 0:
        return FAST_HIGH_YIELD_INTERVAL
    if consecutive_empty >= 3:
        grown = max(SLOW_MIN_INTERVAL, current_interval * 2)
        return min(SLOW_MAX_INTERVAL, grown)
    return max(FAST_HIGH_YIELD_INTERVAL, min(SLOW_MAX_INTERVAL, base))


class MuseStateStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS outbox_queue (
                    outbox_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    external_key TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    permanent_failures INTEGER NOT NULL DEFAULT 0,
                    next_attempt_epoch REAL NOT NULL DEFAULT 0,
                    last_error_code TEXT,
                    last_error_message TEXT,
                    receipt_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_outbox_due
                    ON outbox_queue(status, next_attempt_epoch);

                CREATE TABLE IF NOT EXISTS source_schedule (
                    account_key TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    handle TEXT NOT NULL,
                    tier TEXT NOT NULL DEFAULT 'normal',
                    interval_seconds INTEGER NOT NULL DEFAULT 3600,
                    next_due_epoch REAL NOT NULL DEFAULT 0,
                    backoff_until_epoch REAL NOT NULL DEFAULT 0,
                    consecutive_empty INTEGER NOT NULL DEFAULT 0,
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    events_found_total INTEGER NOT NULL DEFAULT 0,
                    high_yield INTEGER NOT NULL DEFAULT 0,
                    race_weekend_boost INTEGER NOT NULL DEFAULT 0,
                    imminent_booking INTEGER NOT NULL DEFAULT 0,
                    last_run_epoch REAL,
                    last_status TEXT,
                    last_error_code TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_schedule_due
                    ON source_schedule(next_due_epoch, backoff_until_epoch);

                CREATE TABLE IF NOT EXISTS known_events (
                    external_key TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    snapshot_hash TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    revision_count INTEGER NOT NULL DEFAULT 1,
                    first_seen_at TEXT NOT NULL,
                    last_verified_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    # -- Outbox Queue --------------------------------------------------------

    def enqueue_outbox(self, *, payload: Mapping[str, Any], idempotency_key: str) -> str:
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        outbox_id = str(uuid.uuid4())
        encoded = canonical_json_bytes(payload).decode("utf-8")
        with closing(self._connect()) as conn:
            existing = conn.execute(
                "SELECT outbox_id FROM outbox_queue WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                return str(existing["outbox_id"])
            conn.execute(
                """
                INSERT INTO outbox_queue (
                    outbox_id, source_id, external_key, idempotency_key, payload_json,
                    status, attempts, permanent_failures, next_attempt_epoch,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', 0, 0, 0, ?, ?)
                """,
                (
                    outbox_id,
                    str(payload["source_id"]),
                    str(payload["external_key"]),
                    idempotency_key,
                    encoded,
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
        return outbox_id

    def list_due_outbox(
        self, *, now_epoch: float | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        now = time.time() if now_epoch is None else float(now_epoch)
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT * FROM outbox_queue
                WHERE status = 'pending' AND next_attempt_epoch <= ?
                ORDER BY created_at ASC LIMIT ?
                """,
                (now, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_outbox_delivered(self, outbox_id: str, *, receipt: Mapping[str, Any]) -> None:
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        with closing(self._connect()) as conn:
            conn.execute(
                """
                UPDATE outbox_queue
                SET status = 'sent', attempts = attempts + 1, receipt_json = ?,
                    last_error_code = NULL, last_error_message = NULL, updated_at = ?
                WHERE outbox_id = ?
                """,
                (json.dumps(dict(receipt), sort_keys=True), now_iso, outbox_id),
            )
            conn.commit()

    def record_outbox_transient_failure(
        self,
        outbox_id: str,
        *,
        error_code: str,
        error_message: str,
        backoff_seconds: float,
        now_epoch: float | None = None,
    ) -> None:
        now = time.time() if now_epoch is None else float(now_epoch)
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        with closing(self._connect()) as conn:
            conn.execute(
                """
                UPDATE outbox_queue
                SET attempts = attempts + 1, next_attempt_epoch = ?,
                    last_error_code = ?, last_error_message = ?, updated_at = ?
                WHERE outbox_id = ?
                """,
                (now + max(0.0, backoff_seconds), error_code, error_message[:500], now_iso, outbox_id),
            )
            conn.commit()

    def record_outbox_permanent_failure(
        self,
        outbox_id: str,
        *,
        error_code: str,
        error_message: str,
        max_permanent_failures: int = MAX_PERMANENT_4XX_FAILURES,
    ) -> str:
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT permanent_failures FROM outbox_queue WHERE outbox_id = ?", (outbox_id,)
            ).fetchone()
            next_perm = (int(row["permanent_failures"]) if row is not None else 0) + 1
            next_status = "dead_letter" if next_perm >= max_permanent_failures else "pending"
            conn.execute(
                """
                UPDATE outbox_queue
                SET attempts = attempts + 1, permanent_failures = ?, status = ?,
                    last_error_code = ?, last_error_message = ?, updated_at = ?
                WHERE outbox_id = ?
                """,
                (next_perm, next_status, error_code, error_message[:500], now_iso, outbox_id),
            )
            conn.commit()
            return next_status

    def status_counts(self) -> dict[str, int]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM outbox_queue GROUP BY status"
            ).fetchall()
            return {str(r["status"]): int(r["cnt"]) for r in rows}

    def list_dead_letters(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM outbox_queue WHERE status = 'dead_letter' ORDER BY updated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    # -- Adaptive Account / Source Scheduler ---------------------------------

    def register_account(
        self,
        *,
        platform: str,
        handle: str,
        high_yield: bool = False,
        race_weekend_boost: bool = False,
        imminent_booking: bool = False,
        now_epoch: float | None = None,
    ) -> str:
        norm_platform = platform.strip().lower()
        if norm_platform not in PLATFORM_TO_SOURCE_ID:
            raise MuseCloudClientError(f"Unsupported platform: {platform!r}", code="unsupported_platform")
        clean_handle = handle.strip()
        if not clean_handle:
            raise MuseCloudClientError("handle is required", code="invalid_handle")
        account_key = f"{norm_platform}:{clean_handle.lower()}"
        now = time.time() if now_epoch is None else float(now_epoch)
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        interval = compute_adaptive_interval_seconds(
            platform=norm_platform,
            current_interval=NORMAL_SOCIAL_INTERVAL,
            new_events_count=0,
            consecutive_empty=0,
            high_yield=high_yield,
            race_weekend_boost=race_weekend_boost,
            imminent_booking=imminent_booking,
        )
        tier = "fast" if interval <= FAST_HIGH_YIELD_INTERVAL else "normal"
        with closing(self._connect()) as conn:
            existing = conn.execute(
                "SELECT account_key FROM source_schedule WHERE account_key = ?", (account_key,)
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO source_schedule (
                        account_key, platform, handle, tier, interval_seconds,
                        next_due_epoch, backoff_until_epoch, high_yield,
                        race_weekend_boost, imminent_booking, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                    """,
                    (
                        account_key,
                        norm_platform,
                        clean_handle,
                        tier,
                        interval,
                        now,
                        int(high_yield),
                        int(race_weekend_boost),
                        int(imminent_booking),
                        now_iso,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE source_schedule
                    SET high_yield = ?, race_weekend_boost = ?, imminent_booking = ?,
                        interval_seconds = ?, tier = ?, updated_at = ?
                    WHERE account_key = ?
                    """,
                    (
                        int(high_yield),
                        int(race_weekend_boost),
                        int(imminent_booking),
                        interval,
                        tier,
                        now_iso,
                        account_key,
                    ),
                )
            conn.commit()
        return account_key

    def list_due_accounts(
        self, *, now_epoch: float | None = None, platform: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        now = time.time() if now_epoch is None else float(now_epoch)
        with closing(self._connect()) as conn:
            if platform:
                rows = conn.execute(
                    """
                    SELECT * FROM source_schedule
                    WHERE platform = ? AND next_due_epoch <= ? AND backoff_until_epoch <= ?
                    ORDER BY interval_seconds ASC, next_due_epoch ASC LIMIT ?
                    """,
                    (platform.strip().lower(), now, now, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM source_schedule
                    WHERE next_due_epoch <= ? AND backoff_until_epoch <= ?
                    ORDER BY interval_seconds ASC, next_due_epoch ASC LIMIT ?
                    """,
                    (now, now, limit),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_account_schedule(self, account_key: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM source_schedule WHERE account_key = ?", (account_key,)
            ).fetchone()
            return dict(row) if row is not None else None

    def record_account_outcome(
        self,
        account_key: str,
        *,
        status: str,
        new_events_count: int = 0,
        error_code: str | None = None,
        retry_after_seconds: float | None = None,
        race_weekend_boost: bool | None = None,
        imminent_booking: bool | None = None,
        now_epoch: float | None = None,
    ) -> dict[str, Any]:
        now = time.time() if now_epoch is None else float(now_epoch)
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM source_schedule WHERE account_key = ?", (account_key,)
            ).fetchone()
            if row is None:
                raise MuseCloudClientError(f"Unknown account_key: {account_key!r}", code="unknown_account")

            platform = str(row["platform"])
            cur_interval = int(row["interval_seconds"])
            rw_boost = bool(row["race_weekend_boost"]) if race_weekend_boost is None else race_weekend_boost
            imm_book = bool(row["imminent_booking"]) if imminent_booking is None else imminent_booking
            high_yield = bool(row["high_yield"]) or new_events_count > 0

            if status == "failed":
                failures = int(row["consecutive_failures"]) + 1
                base_wait = 1800 if error_code == "rate_limited_429" else 300
                exp_wait = min(SLOW_MAX_INTERVAL, base_wait * (2 ** (failures - 1)))
                wait = max(float(retry_after_seconds or 0.0), float(exp_wait))
                backoff_until = now + wait
                next_due = backoff_until
                consec_empty = int(row["consecutive_empty"])
                next_interval = cur_interval
                tier = "backoff"
                total_found = int(row["events_found_total"])
            else:
                failures = 0
                backoff_until = 0.0
                consec_empty = 0 if new_events_count > 0 else int(row["consecutive_empty"]) + 1
                total_found = int(row["events_found_total"]) + max(0, new_events_count)
                next_interval = compute_adaptive_interval_seconds(
                    platform=platform,
                    current_interval=cur_interval,
                    new_events_count=new_events_count,
                    consecutive_empty=consec_empty,
                    high_yield=high_yield,
                    race_weekend_boost=rw_boost,
                    imminent_booking=imm_book,
                )
                next_due = now + next_interval
                if next_interval <= FAST_HIGH_YIELD_INTERVAL:
                    tier = "fast"
                elif next_interval >= SLOW_MIN_INTERVAL:
                    tier = "slow"
                else:
                    tier = "normal"

            conn.execute(
                """
                UPDATE source_schedule
                SET tier = ?, interval_seconds = ?, next_due_epoch = ?, backoff_until_epoch = ?,
                    consecutive_empty = ?, consecutive_failures = ?, events_found_total = ?,
                    high_yield = ?, race_weekend_boost = ?, imminent_booking = ?,
                    last_run_epoch = ?, last_status = ?, last_error_code = ?, updated_at = ?
                WHERE account_key = ?
                """,
                (
                    tier,
                    next_interval,
                    next_due,
                    backoff_until,
                    consec_empty,
                    failures,
                    total_found,
                    int(high_yield),
                    int(rw_boost),
                    int(imm_book),
                    now,
                    status,
                    error_code,
                    now_iso,
                    account_key,
                ),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM source_schedule WHERE account_key = ?", (account_key,)
            ).fetchone()
            assert updated is not None
            return dict(updated)

    # -- Continuous Change-Tracking Engine -----------------------------------

    def diff_and_record_event(
        self,
        *,
        external_key: str,
        source_id: str,
        snapshot: Mapping[str, Any],
        observed_at: str,
    ) -> tuple[str, list[str]]:
        """Compare `snapshot` against stored `known_events`. Returns `(action, changed_fields)`."""
        now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        snap_hash = compute_sha256_hex(snapshot)
        snap_json = canonical_json_bytes(snapshot).decode("utf-8")
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM known_events WHERE external_key = ?", (external_key,)
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO known_events (
                        external_key, source_id, snapshot_hash, snapshot_json,
                        revision_count, first_seen_at, last_verified_at, updated_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (external_key, source_id, snap_hash, snap_json, observed_at, observed_at, now_iso),
                )
                conn.commit()
                return "created", sorted(k for k, v in snapshot.items() if v is not None)

            if str(row["snapshot_hash"]) == snap_hash:
                conn.execute(
                    "UPDATE known_events SET last_verified_at = ?, updated_at = ? WHERE external_key = ?",
                    (observed_at, now_iso, external_key),
                )
                conn.commit()
                return "unchanged", []

            old_snap = json.loads(str(row["snapshot_json"]))
            changed = sorted(
                k for k in TRACKED_REVISION_FIELDS if old_snap.get(k) != snapshot.get(k)
            )
            next_rev = int(row["revision_count"]) + 1
            conn.execute(
                """
                UPDATE known_events
                SET snapshot_hash = ?, snapshot_json = ?, revision_count = ?,
                    last_verified_at = ?, updated_at = ?
                WHERE external_key = ?
                """,
                (snap_hash, snap_json, next_rev, observed_at, now_iso, external_key),
            )
            conn.commit()
            return "revised", changed

    def get_known_event(self, external_key: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM known_events WHERE external_key = ?", (external_key,)
            ).fetchone()
            return dict(row) if row is not None else None


class MuseCloudClient:
    def __init__(
        self,
        config: MuseCloudConfig,
        *,
        transport: HttpTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._config = config
        self._transport = transport or UrllibHttpTransport()
        self._sleep = sleep_fn
        self._rng = rng or random.Random()
        self._store = MuseStateStore(config.state_db_path)

    @property
    def state_store(self) -> MuseStateStore:
        return self._store

    def _compute_retry_delay(self, attempt: int, retry_after_raw: str | None) -> float:
        if retry_after_raw:
            try:
                parsed = float(retry_after_raw.strip())
                if parsed >= 0.0:
                    return min(self._config.max_backoff_seconds, parsed)
            except ValueError:
                pass
        raw = min(self._config.max_backoff_seconds, self._config.base_backoff_seconds * (2**attempt))
        return max(0.05, raw + self._rng.uniform(0.0, raw * 0.2))

    def _post_with_retry(
        self, path: str, *, payload: Mapping[str, Any], idempotency_key: str
    ) -> dict[str, Any]:
        url = f"{self._config.api_base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._config.bearer_token}",
            "Idempotency-Key": idempotency_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body_bytes = canonical_json_bytes(payload)
        last_status: int | None = None
        for attempt in range(self._config.max_retries + 1):
            try:
                resp = self._transport.post_json(
                    url,
                    headers=headers,
                    body_bytes=body_bytes,
                    timeout_seconds=self._config.timeout_seconds,
                )
            except (TimeoutError, OSError) as exc:
                if attempt >= self._config.max_retries:
                    raise RetryExhaustedError(f"Transport failed: {exc}") from exc
                self._sleep(self._compute_retry_delay(attempt, None))
                continue

            last_status = resp.status_code
            if resp.status_code in (200, 202):
                parsed = json.loads(resp.body)
                if not isinstance(parsed, dict):
                    raise MuseCloudClientError("Expected JSON object", code="bad_response")
                return parsed
            if resp.status_code in NON_RETRYABLE_STATUS_CODES:
                err_code = f"http_{resp.status_code}"
                err_msg = resp.body[:400]
                try:
                    err_obj = json.loads(resp.body)
                    if isinstance(err_obj, dict):
                        err_code = str(err_obj.get("code") or err_code)
                        err_msg = str(err_obj.get("message") or err_msg)
                except ValueError:
                    pass
                raise NonRetryableDeliveryError(
                    resp.status_code, err_code, err_msg, response_body=resp.body
                )
            if resp.status_code in RETRYABLE_STATUS_CODES:
                if attempt >= self._config.max_retries:
                    raise RetryExhaustedError(
                        f"Retryable HTTP {resp.status_code} exhausted",
                        last_status_code=resp.status_code,
                    )
                self._sleep(self._compute_retry_delay(attempt, resp.headers.get("retry-after")))
                continue
            raise MuseCloudClientError(
                f"Unexpected HTTP {resp.status_code}: {resp.body[:300]}", code="unexpected_http"
            )
        raise RetryExhaustedError("Retries exhausted", last_status_code=last_status)

    def enqueue_paddock_event_v1(self, packet: Mapping[str, Any]) -> str:
        obs = translate_paddock_event_v1(packet, extractor_version=self._config.extractor_version)
        idem = build_observation_idempotency_key(
            source_id=str(obs["source_id"]),
            post_id=str(obs["external_key"]),
            body_sha256=str(obs["body_sha256"]),
        )
        return self._store.enqueue_outbox(payload=obs, idempotency_key=idem)

    def track_and_enqueue(self, packet: Mapping[str, Any]) -> dict[str, Any]:
        """Diff against `known_events` and enqueue ONLY if newly discovered or meaningfully revised."""
        obs = translate_paddock_event_v1(packet, extractor_version=self._config.extractor_version)
        snapshot = extract_semantic_snapshot(obs)
        action, changed_fields = self._store.diff_and_record_event(
            external_key=str(obs["external_key"]),
            source_id=str(obs["source_id"]),
            snapshot=snapshot,
            observed_at=str(obs["observed_at"]),
        )
        if action == "unchanged":
            return {
                "action": "unchanged",
                "external_key": obs["external_key"],
                "changed_fields": [],
                "outbox_id": None,
            }
        idem = build_observation_idempotency_key(
            source_id=str(obs["source_id"]),
            post_id=str(obs["external_key"]),
            body_sha256=str(obs["body_sha256"]),
        )
        outbox_id = self._store.enqueue_outbox(payload=obs, idempotency_key=idem)
        return {
            "action": action,
            "external_key": obs["external_key"],
            "changed_fields": changed_fields,
            "outbox_id": outbox_id,
        }

    def emit_acquisition_result(
        self,
        *,
        platform: str | None = None,
        source_id: str | None = None,
        status: str,
        posts_scanned: int = 0,
        new_events_count: int = 0,
        updated_events_count: int = 0,
        duration_ms: int = 0,
        error_code: str | None = None,
        error_detail: str | None = None,
        run_id: str | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Explicitly report healthy zero-result (`not_modified`) vs real acquisition failure (`failed`)."""
        if status not in {"success", "not_modified", "failed"}:
            raise MuseCloudClientError(f"Invalid acquisition status: {status!r}", code="invalid_status")
        if status == "failed" and not (error_code and error_code.strip()):
            raise MuseCloudClientError(
                "error_code is required when reporting acquisition failure",
                code="missing_error_code",
            )
        resolved_source = source_id or (
            PLATFORM_TO_SOURCE_ID[platform.strip().lower()]
            if platform and platform.strip().lower() in PLATFORM_TO_SOURCE_ID
            else self._config.source_id
        )
        now = datetime.now(UTC)
        eff_run = run_id or f"muse-acq-{uuid.uuid4().hex[:12]}"
        payload: dict[str, Any] = {
            "source_id": resolved_source,
            "status": status,
            "started_at": (started_at or now).astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "finished_at": (finished_at or now).astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "fetched_count": max(0, posts_scanned),
            "new_events_count": max(0, new_events_count),
            "updated_events_count": max(0, updated_events_count),
            "unchanged_count": max(0, posts_scanned - new_events_count - updated_events_count),
            "duration_ms": max(0, duration_ms),
        }
        if error_code:
            payload["error_code"] = error_code.strip()[:64]
        if error_detail:
            payload["checkpoint"] = {"error_detail": error_detail[:400]}
        return self._post_with_retry(
            "/v1/producer-runs",
            payload=payload,
            idempotency_key=build_run_idempotency_key(run_id=eff_run),
        )

    def submit_heartbeat(
        self,
        *,
        run_id: str,
        status: str = "not_modified",
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
        posts_scanned: int = 0,
        delivered: int = 0,
        duration_ms: int = 0,
        error_code: str | None = None,
        source_id: str | None = None,
    ) -> dict[str, Any]:
        return self.emit_acquisition_result(
            source_id=source_id,
            status=status,
            posts_scanned=posts_scanned,
            new_events_count=delivered,
            duration_ms=duration_ms,
            error_code=error_code,
            run_id=run_id,
            started_at=started_at,
            finished_at=finished_at,
        )

    def drain_outbox(
        self,
        *,
        now_epoch: float | None = None,
        max_items: int = 50,
        emit_heartbeat: bool = True,
        run_id: str | None = None,
        max_permanent_failures: int = MAX_PERMANENT_4XX_FAILURES,
    ) -> dict[str, Any]:
        started_at = datetime.now(UTC)
        t0 = time.monotonic()
        eff_run = run_id or str(uuid.uuid4())
        due = self._store.list_due_outbox(now_epoch=now_epoch, limit=max_items)
        delivered = 0
        retried = 0
        dead_lettered = 0
        receipts: list[dict[str, Any]] = []

        for row in due:
            oid = str(row["outbox_id"])
            payload = json.loads(str(row["payload_json"]))
            idem = str(row["idempotency_key"])
            try:
                receipt = self._post_with_retry(
                    "/v1/observations", payload=payload, idempotency_key=idem
                )
                if receipt.get("state") not in ("applied", "needs_review"):
                    raise MuseCloudClientError("Invalid receipt state", code="bad_receipt")
                self._store.mark_outbox_delivered(oid, receipt=receipt)
                delivered += 1
                receipts.append(receipt)
            except NonRetryableDeliveryError as exc:
                next_state = self._store.record_outbox_permanent_failure(
                    oid,
                    error_code=exc.code,
                    error_message=exc.message,
                    max_permanent_failures=max_permanent_failures,
                )
                if next_state == "dead_letter":
                    dead_lettered += 1
                else:
                    retried += 1
            except RetryExhaustedError as exc:
                delay = self._compute_retry_delay(int(row["attempts"]), None)
                self._store.record_outbox_transient_failure(
                    oid,
                    error_code=exc.code,
                    error_message=exc.message,
                    backoff_seconds=delay,
                    now_epoch=now_epoch,
                )
                retried += 1

        finished_at = datetime.now(UTC)
        duration_ms = int(round((time.monotonic() - t0) * 1000))
        hb: dict[str, Any] | None = None
        if emit_heartbeat:
            run_status = (
                "not_modified"
                if delivered == 0 and retried == 0 and dead_lettered == 0
                else (
                    "success"
                    if delivered > 0 or (dead_lettered == 0 and retried == 0)
                    else "failed"
                )
            )
            hb = self.submit_heartbeat(
                run_id=eff_run,
                status=run_status,
                started_at=started_at,
                finished_at=finished_at,
                posts_scanned=len(due),
                delivered=delivered,
                duration_ms=duration_ms,
                error_code="outbox_delivery_errors" if run_status == "failed" else None,
            )
        return {
            "run_id": eff_run,
            "processed": len(due),
            "delivered": delivered,
            "retried": retried,
            "dead_lettered": dead_lettered,
            "receipts": receipts,
            "heartbeat_receipt": hb,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Muse v3 Autonomous Multi-Platform Push CLI")
    parser.add_argument("--enqueue-file", type=Path, default=None, help="JSON packet or list file.")
    parser.add_argument("--track", action="store_true", help="Diff against known_events before enqueue.")
    parser.add_argument("--drain", action="store_true", help="Drain due SQLite outbox + heartbeat.")
    parser.add_argument("--heartbeat-only", action="store_true", help="Emit 0-event heartbeat.")
    parser.add_argument("--platform", default=None, help="Optional platform for heartbeat/error report.")
    parser.add_argument("--report-error", default=None, help="Emit explicit failed acquisition code.")
    parser.add_argument("--status", action="store_true", help="Print local outbox status counts.")
    args = parser.parse_args(argv)

    client = MuseCloudClient(MuseCloudConfig.from_env())
    if args.enqueue_file is not None:
        raw = json.loads(args.enqueue_file.read_text(encoding="utf-8"))
        packets = raw if isinstance(raw, list) else [raw]
        if args.track:
            results = [client.track_and_enqueue(p) for p in packets]
            print(json.dumps({"tracked": results}))
        else:
            ids = [client.enqueue_paddock_event_v1(p) for p in packets]
            print(json.dumps({"enqueued": len(ids), "outbox_ids": ids}))
    if args.report_error:
        print(
            json.dumps(
                client.emit_acquisition_result(
                    platform=args.platform,
                    status="failed",
                    error_code=args.report_error,
                )
            )
        )
    elif args.drain:
        print(json.dumps(client.drain_outbox()))
    elif args.heartbeat_only:
        print(
            json.dumps(
                client.emit_acquisition_result(
                    platform=args.platform,
                    status="not_modified",
                    posts_scanned=0,
                    new_events_count=0,
                )
            )
        )
    elif args.status:
        print(json.dumps({"counts": client.state_store.status_counts()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
