"""Standalone authorized webhook / partner feed connector adapter for Instagram."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from acquirers.instagram.account_registry import InstagramAccountRegistry
from acquirers.instagram.base import (
    AdapterConfigError,
    AdapterFetchResult,
    AdapterHealthCheck,
    AdapterKind,
    InstagramAdapterError,
    InstagramCheckpoint,
    InstagramPost,
    PermissionBoundaryError,
    assert_allowed_platform_url,
    compute_raw_sha256,
    filter_incremental_posts,
    normalize_handle,
    normalize_media_type,
    parse_utc_datetime,
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _validate_connector_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        raise AdapterConfigError(f"Invalid IG_CONNECTOR_FEED_URL: {url!r}")
    if scheme == "https":
        return cleaned
    if scheme == "http" and host in LOOPBACK_HOSTS:
        return cleaned
    raise AdapterConfigError(
        "IG_CONNECTOR_FEED_URL must use https:// (or http:// on loopback only)"
    )


@dataclass(frozen=True, slots=True)
class ConnectorAdapterConfig:
    """Configuration for InstagramConnectorAdapter (completely isolated from Muse/Graph)."""

    feed_url: str | None = None
    feed_dir: Path | None = None
    bearer_token: str | None = None
    webhook_secret: str | None = None
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls) -> ConnectorAdapterConfig:
        raw_url = os.environ.get("IG_CONNECTOR_FEED_URL", "").strip() or None
        raw_dir = os.environ.get("IG_CONNECTOR_FEED_DIR", "").strip() or None
        raw_token = os.environ.get("IG_CONNECTOR_BEARER_TOKEN", "").strip() or None
        raw_secret = os.environ.get("IG_CONNECTOR_WEBHOOK_SECRET", "").strip() or None
        return cls(
            feed_url=_validate_connector_url(raw_url) if raw_url else None,
            feed_dir=Path(raw_dir) if raw_dir else None,
            bearer_token=raw_token,
            webhook_secret=raw_secret,
        )


class InstagramConnectorAdapter:
    """Standalone partner/collector webhook & JSON feed connector (`adapter_kind='connector'`)."""

    adapter_kind = AdapterKind.CONNECTOR

    def __init__(
        self,
        config: ConnectorAdapterConfig | None = None,
        *,
        registry: InstagramAccountRegistry | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config if config is not None else ConnectorAdapterConfig.from_env()
        self._registry = registry if registry is not None else InstagramAccountRegistry()
        self._http_client = http_client

    def startup_check(self) -> AdapterHealthCheck:
        has_url = self._config.feed_url is not None
        has_dir = self._config.feed_dir is not None and self._config.feed_dir.is_dir()
        has_webhook = self._config.webhook_secret is not None
        configured = has_url or self._config.feed_dir is not None or has_webhook

        if has_url:
            assert self._config.feed_url is not None
            _validate_connector_url(self._config.feed_url)

        if not configured:
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=False,
                ready=False,
                reason=(
                    "Connector unconfigured: set IG_CONNECTOR_FEED_URL, IG_CONNECTOR_FEED_DIR, "
                    "or IG_CONNECTOR_WEBHOOK_SECRET."
                ),
                details={},
            )

        ready = has_url or has_dir or has_webhook
        return AdapterHealthCheck(
            adapter_kind=self.adapter_kind,
            configured=True,
            ready=ready,
            reason="Instagram connector adapter ready.",
            details={
                "has_feed_url": has_url,
                "has_feed_dir": has_dir,
                "has_webhook_secret": has_webhook,
            },
        )

    def _normalize_item(self, fallback_handle: str, item: Mapping[str, Any]) -> InstagramPost:
        handle = normalize_handle(
            str(item.get("account_handle") or item.get("handle") or fallback_handle)
        )
        post_id = str(
            item.get("post_id") or item.get("external_id") or item.get("id") or ""
        ).strip()
        if not post_id:
            raise InstagramAdapterError(
                "Connector item missing post_id/id", code="bad_connector_item"
            )

        permalink = str(
            item.get("permalink")
            or item.get("url")
            or f"https://www.instagram.com/p/{post_id}/"
        )
        assert_allowed_platform_url(permalink)

        raw_media = item.get("media_urls") or ()
        media_urls = tuple(
            assert_allowed_platform_url(str(u)) for u in raw_media if str(u).strip()
        )
        ts_raw = item.get("published_at") or item.get("timestamp")
        if not ts_raw:
            raise InstagramAdapterError(
                f"Connector item {post_id} missing published_at", code="bad_connector_item"
            )
        published_at = parse_utc_datetime(str(ts_raw))

        raw_sha = str(item.get("raw_sha256") or "")
        if len(raw_sha) != 64:
            raw_sha = compute_raw_sha256(dict(item))

        tier_raw = item.get("account_tier")
        tier = int(tier_raw) if tier_raw is not None else self._registry.tier_for(handle)
        location_raw = item.get("location_name")
        location_name = (
            str(location_raw).strip()
            if isinstance(location_raw, str) and location_raw.strip()
            else None
        )

        return InstagramPost(
            post_id=post_id,
            account_handle=handle,
            account_tier=tier,
            caption=str(item.get("caption") or ""),
            media_type=normalize_media_type(str(item.get("media_type") or "")),
            media_urls=media_urls,
            permalink=permalink,
            published_at=published_at,
            location_name=location_name,
            raw_sha256=raw_sha,
            adapter_kind=self.adapter_kind,
            checkpoint_cursor=f"{published_at.isoformat()}|{post_id}",
        )

    def ingest_webhook_payload(
        self,
        raw_body: bytes,
        *,
        signature_header: str | None = None,
        handle: str | None = None,
        checkpoint: InstagramCheckpoint | None = None,
    ) -> AdapterFetchResult:
        """Verify HMAC-SHA256 webhook signature (when configured) and emit incremental posts."""
        if self._config.webhook_secret:
            if not signature_header or not signature_header.startswith("sha256="):
                raise PermissionBoundaryError(
                    "Missing or malformed X-Hub-Signature-256 header",
                    code="invalid_webhook_signature",
                )
            expected = (
                "sha256="
                + hmac.new(
                    self._config.webhook_secret.encode("utf-8"),
                    raw_body,
                    hashlib.sha256,
                ).hexdigest()
            )
            if not hmac.compare_digest(expected, signature_header.strip()):
                raise PermissionBoundaryError(
                    "Connector webhook HMAC-SHA256 verification failed",
                    code="invalid_webhook_signature",
                )

        payload = json.loads(raw_body.decode("utf-8"))
        items = (
            payload
            if isinstance(payload, list)
            else payload.get("items") or payload.get("posts") or []
        )
        inferred_handle = handle or (
            str(payload.get("handle") or "") if isinstance(payload, Mapping) else ""
        )
        if not inferred_handle and items and isinstance(items[0], Mapping):
            inferred_handle = str(items[0].get("account_handle") or items[0].get("handle") or "")
        norm_handle = normalize_handle(inferred_handle)

        posts = [
            self._normalize_item(norm_handle, row)
            for row in items
            if isinstance(row, Mapping)
        ]
        filtered, next_cp = filter_incremental_posts(norm_handle, posts, checkpoint)
        return AdapterFetchResult(
            handle=norm_handle,
            adapter_kind=self.adapter_kind,
            posts=tuple(filtered),
            next_checkpoint=next_cp,
        )

    async def fetch_since(
        self,
        handle: str,
        checkpoint: InstagramCheckpoint | None = None,
        *,
        limit: int = 50,
    ) -> AdapterFetchResult:
        """Pull incremental posts from an authorized connector JSON/NDJSON feed or HTTP endpoint."""
        norm_handle = normalize_handle(handle)
        health = self.startup_check()
        if not health.ready:
            raise AdapterConfigError(health.reason)

        posts: list[InstagramPost] = []
        cursor_override: str | None = None

        if self._config.feed_dir is not None and self._config.feed_dir.is_dir():
            for path in sorted(self._config.feed_dir.glob(f"{norm_handle}*.json")):
                parsed = json.loads(path.read_text(encoding="utf-8"))
                rows = (
                    parsed
                    if isinstance(parsed, list)
                    else parsed.get("items") or parsed.get("posts") or []
                )
                for row in rows:
                    if isinstance(row, Mapping):
                        posts.append(self._normalize_item(norm_handle, row))

        if self._config.feed_url is not None:
            url = _validate_connector_url(self._config.feed_url)
            params: dict[str, str | int] = {"handle": norm_handle, "limit": limit}
            if checkpoint is not None and checkpoint.cursor:
                params["cursor"] = checkpoint.cursor
            headers: dict[str, str] = {"Accept": "application/json"}
            if self._config.bearer_token:
                headers["Authorization"] = f"Bearer {self._config.bearer_token}"

            owns_client = self._http_client is None
            client = (
                self._http_client
                if self._http_client is not None
                else httpx.AsyncClient(timeout=self._config.timeout_seconds)
            )
            try:
                resp = await client.get(url, params=params, headers=headers)
            finally:
                if owns_client:
                    await client.aclose()

            if resp.status_code >= 400:
                raise InstagramAdapterError(
                    f"Connector feed HTTP {resp.status_code}",
                    code=f"connector_http_{resp.status_code}",
                )
            data = resp.json()
            rows = data if isinstance(data, list) else data.get("items") or data.get("posts") or []
            if isinstance(data, Mapping) and data.get("next_cursor"):
                cursor_override = str(data["next_cursor"])
            for row in rows:
                if isinstance(row, Mapping):
                    posts.append(self._normalize_item(norm_handle, row))

        filtered, next_cp = filter_incremental_posts(
            norm_handle,
            posts,
            checkpoint,
            cursor_override=cursor_override,
        )
        return AdapterFetchResult(
            handle=norm_handle,
            adapter_kind=self.adapter_kind,
            posts=tuple(filtered[:limit]),
            next_checkpoint=next_cp,
        )
