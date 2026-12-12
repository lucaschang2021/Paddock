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
from typing import Any, Protocol
from urllib.parse import urlsplit

DEFAULT_SOURCE_ID = "muse-instagram-cloud"
DEFAULT_EXTRACTOR_VERSION = "muse-cloud-v1"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DISALLOWED_DOMAINS = frozenset(
    {
        "xiaohongshu.com",
        "www.xiaohongshu.com",
        "xhslink.com",
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "www.wechat.com",
    }
)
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


def assert_allowed_url(url: str, *, require_https: bool = True) -> str:
    """Validate URL scheme and strictly block Xiaohongshu / WeChat Official Accounts."""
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
    return cleaned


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
                """
            )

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
