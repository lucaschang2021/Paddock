"""Standalone Python 3.12.3 Muse Cloud client for Paddock Event Radar v1.2+.

Designed for direct execution inside Muse Cloud (Python 3.12.3 stdlib-only:
``urllib.request``, ``sqlite3``, ``hashlib``, ``json``) with zero external package
dependencies and zero hardcoded secrets.

Flows supported:
1. New non-race activity -> ``POST /v1/observations``
2. Status / booking / date update -> ``POST /v1/observations`` (same ``external_key``,
   new ``body_sha256`` and ``Idempotency-Key`` -> triggers ``revision + 1``)
3. Run report / 0-new-event heartbeat -> ``POST /v1/producer-runs`` (records run
   stats & per-handle cursors without creating fake Observations or Revisions)
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any, Protocol
from urllib.parse import urlsplit

from paddock_service.social_sources import (
    SocialPlatform,
    SocialSourceValidationError,
    validate_source,
)

DEFAULT_SOURCE_ID = "muse-instagram-cloud"
DEFAULT_EXTRACTOR_VERSION = "muse-cloud-v2"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# Block WeChat Official Accounts and untrusted short-link redirects; social direct posts
# on instagram/xiaohongshu/douyin/threads are validated fail-closed via social_sources.
DISALLOWED_DOMAINS = frozenset(
    {
        "xhslink.com",
        "v.douyin.com",
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "www.wechat.com",
    }
)
PLATFORM_TO_SOURCE_ID: dict[str, str] = {
    "official": "muse-official-cloud",
    "instagram": "muse-instagram-cloud",
    "xiaohongshu": "muse-xiaohongshu-cloud",
    "douyin": "muse-douyin-cloud",
    "threads": "muse-threads-cloud",
}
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
_CONFIDENCE_TO_SCORE: dict[str, float] = {
    "low": 0.35,
    "medium": 0.65,
    "high": 0.90,
}
_SHA256_HEX_RE = re.compile(r"^[a-f0-9]{64}$")
MAX_PERMANENT_4XX_FAILURES = 5
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
NON_RETRYABLE_STATUS_CODES = frozenset({400, 401, 403, 409, 422})


class MuseCloudClientError(RuntimeError):
    """Base error raised by MuseCloudClient."""

    def __init__(self, message: str, *, code: str = "muse_cloud_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class NonRetryableDeliveryError(MuseCloudClientError):
    """Raised on 400/401/403/409/422 or invalid policy/schema without retrying."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        response_body: str = "",
    ) -> None:
        super().__init__(f"HTTP {status_code} ({code}): {message}", code=code)
        self.status_code = status_code
        self.response_body = response_body


class RetryExhaustedError(MuseCloudClientError):
    """Raised when transient 429/5xx/network errors exhaust all retry attempts."""

    def __init__(self, message: str, *, last_status_code: int | None = None) -> None:
        super().__init__(message, code="retry_exhausted")
        self.last_status_code = last_status_code


@dataclass(frozen=True, slots=True)
class HttpResponseData:
    """Minimal transport-agnostic HTTP response representation."""

    status_code: int
    body: str
    headers: Mapping[str, str] = field(default_factory=dict)


class HttpTransport(Protocol):
    """Protocol for HTTP POST transport (stdlib urllib by default; injectable for tests)."""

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
    """Zero-dependency Python 3.12 stdlib HTTPS transport."""

    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData:
        req = urllib.request.Request(
            url=url,
            data=body_bytes,
            headers=dict(headers),
            method="POST",
        )
        try:
            opener = urllib.request.build_opener(_NoRedirect())
            with opener.open(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return HttpResponseData(
                    status_code=int(resp.status),
                    body=raw,
                    headers=resp_headers,
                )
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            return HttpResponseData(
                status_code=int(exc.code),
                body=raw,
                headers=resp_headers,
            )
        except urllib.error.URLError as exc:
            raise TimeoutError(f"Network transport error: {exc.reason}") from exc


def validate_api_base_url(url: str) -> str:
    """Require https:// for remote Paddock API URLs (http:// allowed only on loopback)."""
    cleaned = url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if (not host or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or any(c.isspace() for c in cleaned)):
        raise MuseCloudClientError("Invalid Paddock API base URL", code="bad_api_url")
    if scheme == "https":
        return cleaned
    if scheme == "http" and host in LOOPBACK_HOSTS:
        return cleaned
    raise MuseCloudClientError(
        "PADDOCK_API_BASE_URL must use https:// (http:// is allowed on loopback only)",
        code="insecure_api_url",
    )


def assert_allowed_url(
    url: str,
    *,
    require_https: bool = True,
    platform: str | None = None,
) -> str:
    """Validate URL scheme, block WeChat/shortlinks, and fail-closed validate social post URLs."""
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host or (require_https and scheme != "https") or (
        not require_https and scheme not in {"http", "https"}
    ):
        raise MuseCloudClientError(f"Invalid URL: {url!r}", code="invalid_url")
    for blocked in DISALLOWED_DOMAINS:
        if host == blocked or host.endswith(f".{blocked}"):
            raise MuseCloudClientError(
                f"Disallowed platform domain: {host}",
                code="disallowed_platform",
            )
    if platform is not None and platform != "official":
        try:
            return validate_source(platform, cleaned)
        except SocialSourceValidationError as exc:
            raise MuseCloudClientError(exc.message, code=exc.code) from exc
    social_platform = _SOCIAL_HOST_TO_PLATFORM.get(host)
    if social_platform is not None and platform != "official":
        try:
            return validate_source(social_platform.value, cleaned)
        except SocialSourceValidationError as exc:
            raise MuseCloudClientError(exc.message, code=exc.code) from exc
    return cleaned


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
        raise MuseCloudClientError(
            f"Numeric confidence must be within [0, 1], got {raw!r}", code="invalid_confidence"
        )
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
    raise MuseCloudClientError(f"Unsupported confidence value: {raw!r}", code="invalid_confidence")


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
    """Translate Muse's real `paddock-event/1` outbox packet directly into Paddock v1.2 `POST /v1/observations`.

    Accepts both wrapped (`{"schema_version": "paddock-event/1", "event": {...}, ...}`)
    and flat dicts. Supports all 5 Muse channels (`official`, `instagram`, `xiaohongshu`,
    `douyin`, `threads`), maps string `revision` (`"fresh"|"revision"`) and `confidence`
    (`"low"|"medium"|"high"`), strictly validates social URLs via `social_sources`, and
    preserves `date_unknown` (`start_date=None`) without fabricating dates.
    """
    if not isinstance(packet, Mapping):
        raise MuseCloudClientError("packet must be a mapping", code="invalid_packet")

    schema_ver = packet.get("schema_version")
    if schema_ver is not None and schema_ver != "paddock-event/1":
        raise MuseCloudClientError(
            f"Unsupported schema_version: {schema_ver!r}", code="unsupported_schema"
        )

    raw_rev = packet.get("revision")
    if raw_rev is not None and raw_rev not in ("fresh", "revision") and not isinstance(raw_rev, int):
        raise MuseCloudClientError(
            f"Unsupported revision marker: {raw_rev!r}", code="invalid_revision"
        )

    event_obj = packet.get("event")
    item: dict[str, Any] = dict(event_obj) if isinstance(event_obj, Mapping) else dict(packet)
    # Propagate envelope-level metadata if missing inside nested event object
    for env_key in (
        "event_id",
        "content_hash",
        "idempotency_key",
        "confidence",
        "observed_at",
        "platform",
        "source_platform",
        "source_url",
        "official_announcement_url",
        "official_url_verified",
    ):
        if env_key in packet and env_key not in item and packet[env_key] is not None:
            item[env_key] = packet[env_key]

    platform_raw = str(item.get("platform") or item.get("source_platform") or "instagram").strip().lower()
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
        external_key = f"muse-{platform_raw}-{compute_sha256_hex({'url': canonical_source_url, 'title': title})[:24]}"
    external_key = external_key[:256]

    observed_at = (
        _parse_iso_datetime_str(item.get("observed_at"))
        or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    )

    raw_kind = item.get("kind")
    raw_cat = item.get("activity_category")
    inferred_kind, inferred_cat = _infer_kind_and_category(
        str(item.get("event_type")) if item.get("event_type") else None
    )
    kind = str(raw_kind).strip().lower() if raw_kind else inferred_kind
    activity_category = str(raw_cat).strip().lower() if raw_cat else inferred_cat

    lifecycle = _normalize_lifecycle(
        str(item.get("event_status") or item.get("lifecycle") or "scheduled")
    )
    booking_status = _normalize_booking_status(
        str(item.get("booking_status")) if item.get("booking_status") is not None else None
    )

    # Preserve date_unknown (None) without fabricating dates
    date_unknown = bool(item.get("date_unknown", False))
    starts_at = None if date_unknown else _parse_iso_datetime_str(
        item.get("start_datetime") or item.get("starts_at")
    )
    ends_at = None if date_unknown else _parse_iso_datetime_str(
        item.get("end_datetime") or item.get("ends_at")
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

    raw_ann = item.get("official_announcement_url") or item.get("announcement_url") or item.get("announcement")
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
        "booking_channel": str(item["booking_channel"]).strip() if item.get("booking_channel") else None,
        "booking_url": booking_url,
        "booking_status": booking_status,
        "drivers": drivers,
        "official_announcement_url": official_announcement_url,
        "official_url_verified": bool(item.get("official_url_verified", False)),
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


def canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    """Serialize payload deterministically as compact UTF-8 JSON."""
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def compute_sha256_hex(data: bytes | Mapping[str, Any]) -> str:
    """Compute lowercase 64-char SHA-256 hex digest."""
    raw = canonical_json_bytes(data) if isinstance(data, Mapping) else data
    return hashlib.sha256(raw).hexdigest()


def build_observation_idempotency_key(
    *,
    source_id: str,
    post_id: str,
    body_sha256: str,
) -> str:
    """Deterministic <=128-char Idempotency-Key changing whenever post/facts body changes."""
    clean_post = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in post_id.strip())
    key = f"muse-{source_id}-{clean_post}-{body_sha256[:16]}"
    if len(key) > 128 or not key.isascii():
        return "muse-" + compute_sha256_hex(key.encode("utf-8"))
    return key


def build_run_idempotency_key(*, run_id: str) -> str:
    """Deterministic <=128-char Idempotency-Key for a Muse run heartbeat."""
    clean_run = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in run_id.strip())
    if len(clean_run) > 119 or not clean_run.isascii() or clean_run != run_id:
        return "muse-run-" + compute_sha256_hex(run_id.encode("utf-8"))
    return f"muse-run-{clean_run}"


def default_state_db_path() -> Path:
    """Return persistent Muse Cloud SQLite path under $HOME/.paddock-muse/state.db."""
    env_path = os.environ.get("PADDOCK_MUSE_STATE_DB", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".paddock-muse" / "state.db"


@dataclass(frozen=True, slots=True)
class MuseCloudConfig:
    """Runtime configuration for MuseCloudClient (zero hardcoded secrets)."""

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
            raise MuseCloudClientError(
                "PADDOCK_MUSE_TOKEN (bearer_token) is required",
                code="missing_token",
            )
        if not self.source_id or not self.source_id.strip():
            raise MuseCloudClientError("source_id cannot be blank", code="invalid_source_id")

    @classmethod
    def from_env(cls) -> MuseCloudConfig:
        base_url = os.environ.get("PADDOCK_API_BASE_URL", "").strip()
        token = os.environ.get("PADDOCK_MUSE_TOKEN", "").strip()
        source_id = os.environ.get("PADDOCK_MUSE_SOURCE_ID", DEFAULT_SOURCE_ID).strip()
        if not base_url:
            raise MuseCloudClientError(
                "PADDOCK_API_BASE_URL environment variable is required",
                code="missing_api_url",
            )
        return cls(
            api_base_url=base_url,
            bearer_token=token,
            source_id=source_id or DEFAULT_SOURCE_ID,
            state_db_path=default_state_db_path(),
        )


@dataclass(frozen=True, slots=True)
class MuseEventPayload:
    """Normalized Muse non-race F1 activity ready for POST /v1/observations."""

    post_id: str
    account_handle: str
    permalink: str
    observed_at: datetime
    title: str
    kind: str = "popup"
    activity_category: str = "sponsor_activation"
    organizer: str | None = None
    team: str | None = None
    location: str | None = None
    region: str | None = None
    venue: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    time_zone: str | None = None
    booking_at: str | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
    booking_status: str = "unknown"
    drivers: tuple[str, ...] = ()
    official_announcement_url: str | None = None
    poster_url: str | None = None
    summary: str | None = None
    lifecycle: str = "scheduled"
    quality_score: float | None = None
    raw_payload: Mapping[str, Any] = field(default_factory=dict)

    def external_key(self) -> str:
        clean_handle = self.account_handle.strip().lstrip("@").lower().replace(".", "-")
        return f"ig-{clean_handle}-{self.post_id}"[:256]

    def build_facts_dict(self) -> dict[str, Any]:
        facts: dict[str, Any] = {
            "kind": self.kind,
            "activity_category": self.activity_category,
            "title": self.title.strip(),
            "organizer": self.organizer,
            "team": self.team,
            "location": self.location,
            "region": self.region,
            "venue": self.venue,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "starts_at": self.starts_at,
            "ends_at": self.ends_at,
            "time_zone": self.time_zone,
            "booking_at": self.booking_at,
            "booking_channel": self.booking_channel,
            "booking_url": (
                assert_allowed_url(self.booking_url, require_https=True)
                if self.booking_url
                else None
            ),
            "booking_status": self.booking_status,
            "drivers": list(self.drivers),
            "official_announcement_url": assert_allowed_url(
                self.official_announcement_url or self.permalink, require_https=True
            ),
            "poster_url": (
                assert_allowed_url(self.poster_url, require_https=True)
                if self.poster_url
                else None
            ),
            "summary": self.summary,
            "lifecycle": self.lifecycle,
        }
        return {k: v for k, v in facts.items() if v is not None}

    def body_sha256(self) -> str:
        """Compute deterministic SHA-256 over raw_payload + canonical facts."""
        basis: dict[str, Any] = {
            "post_id": self.post_id,
            "account_handle": self.account_handle.strip().lstrip("@").lower(),
            "permalink": assert_allowed_url(self.permalink, require_https=True),
            "facts": self.build_facts_dict(),
        }
        if self.raw_payload:
            basis["raw_payload"] = dict(self.raw_payload)
        return compute_sha256_hex(basis)

    def to_observation_payload(
        self,
        *,
        source_id: str,
        extractor_version: str = DEFAULT_EXTRACTOR_VERSION,
    ) -> tuple[dict[str, Any], str]:
        """Build POST /v1/observations JSON dict and its deterministic Idempotency-Key."""
        sha = self.body_sha256()
        source_url = assert_allowed_url(self.permalink, require_https=True)
        obs_utc = (
            self.observed_at.replace(tzinfo=UTC)
            if self.observed_at.tzinfo is None
            else self.observed_at.astimezone(UTC)
        )
        payload: dict[str, Any] = {
            "source_id": source_id,
            "external_key": self.external_key(),
            "source_url": source_url,
            "observed_at": obs_utc.isoformat(),
            "body_sha256": sha,
            "extractor_version": extractor_version,
            "facts": self.build_facts_dict(),
        }
        if self.quality_score is not None:
            payload["quality_score"] = round(self.quality_score, 4)
        idem_key = build_observation_idempotency_key(
            source_id=source_id,
            post_id=self.post_id,
            body_sha256=sha,
        )
        return payload, idem_key


@dataclass(frozen=True, slots=True)
class MuseRunReport:
    """Muse Cloud scheduled cycle summary / 0-new-event heartbeat."""

    run_id: str
    status: str  # "success" | "not_modified" | "failed" | "skipped"
    started_at: datetime
    finished_at: datetime
    accounts_scanned: int
    posts_scanned: int
    new_events_count: int = 0
    updated_events_count: int = 0
    unchanged_count: int = 0
    duration_ms: int = 0
    error_code: str | None = None
    cursors: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def to_producer_run_payload(self, *, source_id: str) -> tuple[dict[str, Any], str]:
        started_utc = (
            self.started_at.replace(tzinfo=UTC)
            if self.started_at.tzinfo is None
            else self.started_at.astimezone(UTC)
        )
        finished_utc = (
            self.finished_at.replace(tzinfo=UTC)
            if self.finished_at.tzinfo is None
            else self.finished_at.astimezone(UTC)
        )
        payload: dict[str, Any] = {
            "source_id": source_id,
            "status": self.status,
            "started_at": started_utc.isoformat(),
            "finished_at": finished_utc.isoformat(),
            "fetched_count": self.posts_scanned,
            "new_events_count": self.new_events_count,
            "updated_events_count": self.updated_events_count,
            "unchanged_count": self.unchanged_count,
            "duration_ms": max(0, self.duration_ms),
            "checkpoint": {
                "run_id": self.run_id,
                "accounts_scanned": self.accounts_scanned,
                "posts_scanned": self.posts_scanned,
                "cursors": dict(self.cursors),
            },
        }
        if self.error_code:
            payload["error_code"] = self.error_code
        return payload, build_run_idempotency_key(run_id=self.run_id)


@dataclass(frozen=True, slots=True)
class SyncBatchSummary:
    """Outcome of running MuseCloudClient.sync_cycle()."""

    run_id: str
    run_status: str
    accounts_scanned: int
    posts_scanned: int
    new_events_count: int
    updated_events_count: int
    unchanged_count: int
    observation_receipts: tuple[dict[str, Any], ...]
    heartbeat_receipt: dict[str, Any]


class MuseCloudStateStore:
    """Persistent SQLite checkpoint & delivery ledger under $HOME/.paddock-muse/state.db."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS account_cursor (
                    account_handle TEXT PRIMARY KEY,
                    last_post_id TEXT,
                    last_published_at TEXT,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS submitted_posts (
                    post_id TEXT PRIMARY KEY,
                    account_handle TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL,
                    external_key TEXT NOT NULL,
                    observation_id TEXT,
                    event_id TEXT,
                    state TEXT,
                    idempotency_key TEXT NOT NULL,
                    submitted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS observation_attempts (
                    base_key TEXT PRIMARY KEY,
                    predecessor TEXT NOT NULL,
                    delivery_key TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    extractor_version TEXT NOT NULL,
                    quality_score REAL
                );
                CREATE TABLE IF NOT EXISTS run_history (
                    run_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    accounts_scanned INTEGER NOT NULL,
                    posts_scanned INTEGER NOT NULL,
                    new_events_count INTEGER NOT NULL,
                    updated_events_count INTEGER NOT NULL,
                    unchanged_count INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS outbox_queue (
                    outbox_id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    external_key TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    permanent_failures INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at REAL NOT NULL DEFAULT 0,
                    last_error_code TEXT,
                    last_error_message TEXT,
                    receipt_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def enqueue_outbox(
        self,
        *,
        payload: Mapping[str, Any],
        idempotency_key: str,
    ) -> str:
        """Persist a translated v1.2 observation payload in the durable SQLite outbox."""
        outbox_id = compute_sha256_hex(
            {"source_id": payload["source_id"], "idempotency_key": idempotency_key}
        )[:32]
        now_iso = datetime.now(UTC).isoformat()
        raw_json = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO outbox_queue (
                    outbox_id, source_id, external_key, idempotency_key,
                    payload_json, status, attempts, permanent_failures,
                    next_attempt_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', 0, 0, 0, ?, ?)
                """,
                (
                    outbox_id,
                    str(payload["source_id"]),
                    str(payload["external_key"]),
                    idempotency_key,
                    raw_json,
                    now_iso,
                    now_iso,
                ),
            )
        return outbox_id

    def get_outbox_item(self, outbox_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM outbox_queue WHERE outbox_id = ?", (outbox_id,)
            ).fetchone()
            return dict(row) if row is not None else None

    def list_due_outbox(
        self, *, now_epoch: float | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        now = time.time() if now_epoch is None else now_epoch
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                """
                SELECT * FROM outbox_queue
                WHERE status IN ('queued', 'retry') AND next_attempt_at <= ?
                ORDER BY next_attempt_at ASC, created_at ASC
                LIMIT ?
                """,
                (now, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_dead_letters(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                """
                SELECT * FROM outbox_queue
                WHERE status = 'dead_letter'
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_outbox_delivered(
        self, outbox_id: str, *, receipt: Mapping[str, Any]
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE outbox_queue
                SET status = 'delivered',
                    attempts = attempts + 1,
                    last_error_code = NULL,
                    last_error_message = NULL,
                    receipt_json = ?,
                    updated_at = ?
                WHERE outbox_id = ?
                """,
                (json.dumps(dict(receipt), ensure_ascii=False), now_iso, outbox_id),
            )

    def record_outbox_transient_failure(
        self,
        outbox_id: str,
        *,
        error_code: str,
        error_message: str,
        backoff_seconds: float,
        now_epoch: float | None = None,
    ) -> None:
        now = time.time() if now_epoch is None else now_epoch
        now_iso = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE outbox_queue
                SET status = 'retry',
                    attempts = attempts + 1,
                    next_attempt_at = ?,
                    last_error_code = ?,
                    last_error_message = ?,
                    updated_at = ?
                WHERE outbox_id = ?
                """,
                (now + max(0.0, backoff_seconds), error_code, error_message[:500], now_iso, outbox_id),
            )

    def record_outbox_permanent_failure(
        self,
        outbox_id: str,
        *,
        error_code: str,
        error_message: str,
        max_permanent_failures: int = MAX_PERMANENT_4XX_FAILURES,
    ) -> str:
        """Increment permanent 4xx counter and dead-letter once threshold (5) is reached."""
        now_iso = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT permanent_failures FROM outbox_queue WHERE outbox_id = ?",
                (outbox_id,),
            ).fetchone()
            if row is None:
                return "missing"
            next_perm = int(row["permanent_failures"]) + 1
            next_status = "dead_letter" if next_perm >= max_permanent_failures else "retry"
            conn.execute(
                """
                UPDATE outbox_queue
                SET status = ?,
                    attempts = attempts + 1,
                    permanent_failures = ?,
                    last_error_code = ?,
                    last_error_message = ?,
                    updated_at = ?
                WHERE outbox_id = ?
                """,
                (next_status, next_perm, error_code, error_message[:500], now_iso, outbox_id),
            )
            return next_status

    def prepare_observation(
        self, base_key: str, predecessor: str, payload: dict[str, Any]
    ) -> str:
        """Freeze volatile request fields across restart. Returning to the same
        facts after another observation (A -> B -> A) needs a fresh key.
        """
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM observation_attempts WHERE base_key = ?", (base_key,)
            ).fetchone()
            if row is not None and row["predecessor"] == predecessor:
                payload["observed_at"] = row["observed_at"]
                payload["extractor_version"] = row["extractor_version"]
                if row["quality_score"] is None:
                    payload.pop("quality_score", None)
                else:
                    payload["quality_score"] = row["quality_score"]
                return str(row["delivery_key"])
            key = base_key if row is None else "muse-" + compute_sha256_hex(
                {"base": base_key, "after": predecessor}
            )
            conn.execute(
                """INSERT OR REPLACE INTO observation_attempts
                   (base_key, predecessor, delivery_key, observed_at,
                    extractor_version, quality_score) VALUES (?, ?, ?, ?, ?, ?)""",
                (base_key, predecessor, key, payload["observed_at"],
                 payload["extractor_version"], payload.get("quality_score")),
            )
            return key

    def get_submitted_post(self, post_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM submitted_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def get_account_cursor(self, handle: str) -> dict[str, Any] | None:
        norm = handle.strip().lstrip("@").lower()
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM account_cursor WHERE account_handle = ?",
                (norm,),
            ).fetchone()
            return dict(row) if row is not None else None

    def list_all_cursors(self) -> dict[str, dict[str, Any]]:
        with closing(self._connect()) as conn, conn:
            rows = conn.execute("SELECT * FROM account_cursor ORDER BY account_handle").fetchall()
            return {
                str(r["account_handle"]): {
                    "last_post_id": r["last_post_id"],
                    "last_published_at": r["last_published_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            }

    def record_submitted_post(
        self,
        *,
        post: MuseEventPayload,
        body_sha256: str,
        idempotency_key: str,
        receipt: Mapping[str, Any],
    ) -> None:
        """Persist delivery receipt & advance account cursor ONLY after HTTP 200/202."""
        norm_handle = post.account_handle.strip().lstrip("@").lower()
        now_iso = datetime.now(UTC).isoformat()
        pub_iso = (
            post.observed_at.replace(tzinfo=UTC)
            if post.observed_at.tzinfo is None
            else post.observed_at.astimezone(UTC)
        ).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO submitted_posts (
                    post_id, account_handle, body_sha256, external_key,
                    observation_id, event_id, state, idempotency_key, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(post_id) DO UPDATE SET
                    body_sha256 = excluded.body_sha256,
                    observation_id = excluded.observation_id,
                    event_id = excluded.event_id,
                    state = excluded.state,
                    idempotency_key = excluded.idempotency_key,
                    submitted_at = excluded.submitted_at
                """,
                (
                    post.post_id,
                    norm_handle,
                    body_sha256,
                    post.external_key(),
                    str(receipt.get("observation_id") or ""),
                    str(receipt.get("event_id") or ""),
                    str(receipt.get("state") or ""),
                    idempotency_key,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO account_cursor (
                    account_handle, last_post_id, last_published_at, updated_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(account_handle) DO UPDATE SET
                    last_post_id = excluded.last_post_id,
                    last_published_at = excluded.last_published_at,
                    updated_at = excluded.updated_at
                WHERE account_cursor.last_published_at IS NULL
                   OR excluded.last_published_at >= account_cursor.last_published_at
                """,
                (norm_handle, post.post_id, pub_iso, now_iso),
            )

    def record_run(self, report: MuseRunReport, *, idempotency_key: str) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO run_history (
                    run_id, idempotency_key, status, accounts_scanned, posts_scanned,
                    new_events_count, updated_events_count, unchanged_count,
                    duration_ms, recorded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    recorded_at = excluded.recorded_at
                """,
                (
                    report.run_id,
                    idempotency_key,
                    report.status,
                    report.accounts_scanned,
                    report.posts_scanned,
                    report.new_events_count,
                    report.updated_events_count,
                    report.unchanged_count,
                    report.duration_ms,
                    now_iso,
                ),
            )


class MuseCloudClient:
    """Muse Cloud HTTPS producer pushing observations and 0-event heartbeats to Paddock."""

    def __init__(
        self,
        config: MuseCloudConfig,
        *,
        transport: HttpTransport | None = None,
        state_store: MuseCloudStateStore | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._config = config
        self._transport: HttpTransport = (
            transport if transport is not None else UrllibHttpTransport()
        )
        self._store = (
            state_store
            if state_store is not None
            else MuseCloudStateStore(config.state_db_path)
        )
        self._sleep = sleep_fn
        self._rng = rng if rng is not None else random.Random()

    @property
    def state_store(self) -> MuseCloudStateStore:
        return self._store

    def _compute_retry_delay(
        self, attempt: int, retry_after_header: str | None
    ) -> float:
        if retry_after_header:
            try:
                parsed = float(retry_after_header.strip())
                if parsed > 0:
                    return min(self._config.max_backoff_seconds, parsed)
            except ValueError:
                pass
        raw = min(
            self._config.max_backoff_seconds,
            self._config.base_backoff_seconds * float(1 << attempt),
        )
        jitter = self._rng.uniform(0.0, 0.25) * raw
        return round(float(raw + jitter), 3)

    def _post_with_retry(
        self,
        path: str,
        *,
        payload: Mapping[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        url = f"{self._config.api_base_url}{path}"
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._config.bearer_token}",
            "Idempotency-Key": idempotency_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        last_status: int | None = None
        last_exc: Exception | None = None
        total_attempts = self._config.max_retries + 1

        for attempt in range(total_attempts):
            try:
                resp = self._transport.post_json(
                    url,
                    headers=headers,
                    body_bytes=body_bytes,
                    timeout_seconds=self._config.timeout_seconds,
                )
            except (TimeoutError, OSError) as exc:
                last_exc = exc
                if attempt + 1 < total_attempts:
                    self._sleep(self._compute_retry_delay(attempt, None))
                    continue
                raise RetryExhaustedError(
                    f"Network failure posting to {path} after {total_attempts} attempts: {exc}"
                ) from exc

            last_status = resp.status_code
            if resp.status_code in {200, 201, 202}:
                decoded = json.loads(resp.body) if resp.body else {}
                return dict(decoded) if isinstance(decoded, Mapping) else {"raw": decoded}

            if resp.status_code in NON_RETRYABLE_STATUS_CODES or (
                400 <= resp.status_code < 500 and resp.status_code != 429
            ):
                err_code = f"http_{resp.status_code}"
                err_msg = resp.body
                try:
                    parsed_err = json.loads(resp.body)
                    if isinstance(parsed_err, Mapping):
                        err_code = str(parsed_err.get("code") or err_code)
                        err_msg = str(parsed_err.get("message") or resp.body)
                except ValueError:
                    pass
                raise NonRetryableDeliveryError(
                    resp.status_code,
                    err_code,
                    err_msg,
                    response_body=resp.body,
                )

            if resp.status_code in RETRYABLE_STATUS_CODES and attempt + 1 < total_attempts:
                retry_after = resp.headers.get("retry-after")
                self._sleep(self._compute_retry_delay(attempt, retry_after))
                continue

            raise RetryExhaustedError(
                f"Upstream HTTP {resp.status_code} on {path} after {total_attempts} attempts",
                last_status_code=last_status,
            )

        raise RetryExhaustedError(
            f"Delivery failed for {path}: {last_exc}",
            last_status_code=last_status,
        )

    def submit_observation(
        self, post: MuseEventPayload
    ) -> tuple[str, dict[str, Any] | None]:
        """Return a new, updated, unchanged or needs_review disposition and its receipt."""
        payload, idem_key = post.to_observation_payload(
            source_id=self._config.source_id,
            extractor_version=self._config.extractor_version,
        )
        body_sha = str(payload["body_sha256"])
        existing = self._store.get_submitted_post(post.post_id)

        if (existing is not None and existing["body_sha256"] == body_sha
                and ((existing["state"] == "applied" and existing["event_id"])
                     or (existing["state"] == "needs_review" and existing["observation_id"]))):
            return "unchanged", None

        disposition = "updated" if existing is not None else "new"
        idem_key = self._store.prepare_observation(
            idem_key, str(existing["observation_id"]) if existing else "", payload
        )
        receipt = self._post_with_retry(
            "/v1/observations",
            payload=payload,
            idempotency_key=idem_key,
        )
        state = receipt.get("state")
        if state not in ("applied", "needs_review"):
            raise MuseCloudClientError("Missing or invalid observation state", code="bad_receipt")
        required = "event_id" if state == "applied" else "review_task_id"
        try:
            uuid.UUID(str(receipt.get("observation_id")))
            uuid.UUID(str(receipt.get(required)))
        except ValueError as exc:
            raise MuseCloudClientError("Invalid observation receipt", code="bad_receipt") from exc
        self._store.record_submitted_post(
            post=replace(post, observed_at=datetime.fromisoformat(payload["observed_at"])),
            body_sha256=body_sha,
            idempotency_key=idem_key,
            receipt=receipt,
        )
        return ("needs_review" if state == "needs_review" else disposition), receipt

    def submit_run_report(self, report: MuseRunReport) -> dict[str, Any]:
        """Submit a Muse run report / 0-new-event heartbeat to POST /v1/producer-runs."""
        payload, idem_key = report.to_producer_run_payload(
            source_id=self._config.source_id
        )
        receipt = self._post_with_retry(
            "/v1/producer-runs",
            payload=payload,
            idempotency_key=idem_key,
        )
        if (receipt.get("source_id") != self._config.source_id
                or receipt.get("status") != report.status):
            raise MuseCloudClientError("Mismatched run receipt", code="bad_receipt")
        try:
            uuid.UUID(str(receipt.get("run_id")))
        except ValueError as exc:
            raise MuseCloudClientError("Invalid run receipt", code="bad_receipt") from exc
        self._store.record_run(report, idempotency_key=idem_key)
        return receipt

    def sync_cycle(
        self,
        *,
        accounts_scanned: int,
        posts_scanned: int,
        candidate_events: Sequence[MuseEventPayload] = (),
        run_id: str | None = None,
    ) -> SyncBatchSummary:
        """Execute one complete Muse Cloud scheduled cycle (events + run heartbeat)."""
        started_at = datetime.now(UTC)
        t0 = time.monotonic()
        effective_run_id = run_id or str(uuid.uuid4())

        new_count = 0
        updated_count = 0
        unchanged_count = max(0, posts_scanned - len(candidate_events))
        receipts: list[dict[str, Any]] = []

        for item in candidate_events:
            disposition, receipt = self.submit_observation(item)
            if receipt is not None:
                receipts.append(receipt)
            if disposition == "new":
                new_count += 1
            elif disposition == "updated":
                updated_count += 1
            elif disposition == "unchanged":
                unchanged_count += 1

        finished_at = datetime.now(UTC)
        duration_ms = int(round((time.monotonic() - t0) * 1000))
        run_status = (
            "not_modified"
            if not receipts
            else "success"
        )
        report = MuseRunReport(
            run_id=effective_run_id,
            status=run_status,
            started_at=started_at,
            finished_at=finished_at,
            accounts_scanned=accounts_scanned,
            posts_scanned=posts_scanned,
            new_events_count=new_count,
            updated_events_count=updated_count,
            unchanged_count=unchanged_count,
            duration_ms=duration_ms,
            cursors=self._store.list_all_cursors(),
        )
        hb_receipt = self.submit_run_report(report)
        return SyncBatchSummary(
            run_id=effective_run_id,
            run_status=run_status,
            accounts_scanned=accounts_scanned,
            posts_scanned=posts_scanned,
            new_events_count=new_count,
            updated_events_count=updated_count,
            unchanged_count=unchanged_count,
            observation_receipts=tuple(receipts),
            heartbeat_receipt=hb_receipt,
        )

    def enqueue_paddock_event_v1(self, packet: Mapping[str, Any]) -> str:
        """Translate a Muse `paddock-event/1` packet and enqueue it in the durable SQLite outbox."""
        obs_payload = translate_paddock_event_v1(
            packet, extractor_version=self._config.extractor_version
        )
        idem_key = build_observation_idempotency_key(
            source_id=str(obs_payload["source_id"]),
            post_id=str(obs_payload["external_key"]),
            body_sha256=str(obs_payload["body_sha256"]),
        )
        return self._store.enqueue_outbox(payload=obs_payload, idempotency_key=idem_key)

    def submit_paddock_event_v1(self, packet: Mapping[str, Any]) -> dict[str, Any]:
        """Translate and directly POST a Muse `paddock-event/1` packet to `/v1/observations`."""
        obs_payload = translate_paddock_event_v1(
            packet, extractor_version=self._config.extractor_version
        )
        idem_key = build_observation_idempotency_key(
            source_id=str(obs_payload["source_id"]),
            post_id=str(obs_payload["external_key"]),
            body_sha256=str(obs_payload["body_sha256"]),
        )
        receipt = self._post_with_retry(
            "/v1/observations",
            payload=obs_payload,
            idempotency_key=idem_key,
        )
        state = receipt.get("state")
        if state not in ("applied", "needs_review"):
            raise MuseCloudClientError("Missing or invalid observation state", code="bad_receipt")
        return receipt

    def drain_outbox(
        self,
        *,
        now_epoch: float | None = None,
        max_items: int = 50,
        emit_heartbeat: bool = True,
        run_id: str | None = None,
        max_permanent_failures: int = MAX_PERMANENT_4XX_FAILURES,
    ) -> dict[str, Any]:
        """Drain due outbox entries with exponential backoff on 429/5xx, dead-letter after 5x 4xx, and heartbeat."""
        started_at = datetime.now(UTC)
        t0 = time.monotonic()
        effective_run_id = run_id or str(uuid.uuid4())
        due = self._store.list_due_outbox(now_epoch=now_epoch, limit=max_items)

        delivered = 0
        retried = 0
        dead_lettered = 0
        receipts: list[dict[str, Any]] = []

        for row in due:
            outbox_id = str(row["outbox_id"])
            payload = json.loads(str(row["payload_json"]))
            idem_key = str(row["idempotency_key"])
            try:
                receipt = self._post_with_retry(
                    "/v1/observations",
                    payload=payload,
                    idempotency_key=idem_key,
                )
                state = receipt.get("state")
                if state not in ("applied", "needs_review"):
                    raise MuseCloudClientError("Missing or invalid observation state", code="bad_receipt")
                self._store.mark_outbox_delivered(outbox_id, receipt=receipt)
                delivered += 1
                receipts.append(receipt)
            except NonRetryableDeliveryError as exc:
                next_state = self._store.record_outbox_permanent_failure(
                    outbox_id,
                    error_code=exc.code,
                    error_message=exc.message,
                    max_permanent_failures=max_permanent_failures,
                )
                if next_state == "dead_letter":
                    dead_lettered += 1
                else:
                    retried += 1
            except RetryExhaustedError as exc:
                backoff = self._compute_retry_delay(int(row["attempts"]), None)
                self._store.record_outbox_transient_failure(
                    outbox_id,
                    error_code=exc.code,
                    error_message=exc.message,
                    backoff_seconds=backoff,
                    now_epoch=now_epoch,
                )
                retried += 1

        finished_at = datetime.now(UTC)
        duration_ms = int(round((time.monotonic() - t0) * 1000))
        hb_receipt: dict[str, Any] | None = None
        if emit_heartbeat:
            run_status = "not_modified" if delivered == 0 and retried == 0 and dead_lettered == 0 else (
                "success" if delivered > 0 or dead_lettered == 0 and retried == 0 else "failed"
            )
            report = MuseRunReport(
                run_id=effective_run_id,
                status=run_status,
                started_at=started_at,
                finished_at=finished_at,
                accounts_scanned=0,
                posts_scanned=len(due),
                new_events_count=delivered,
                updated_events_count=0,
                unchanged_count=0,
                duration_ms=duration_ms,
                error_code="outbox_delivery_errors" if run_status == "failed" else None,
                cursors=self._store.list_all_cursors(),
            )
            hb_receipt = self.submit_run_report(report)

        return {
            "run_id": effective_run_id,
            "processed": len(due),
            "delivered": delivered,
            "retried": retried,
            "dead_lettered": dead_lettered,
            "receipts": receipts,
            "heartbeat_receipt": hb_receipt,
        }
