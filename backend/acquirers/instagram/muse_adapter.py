"""Muse Instagram adapter supporting scheduled export & bridge ingestion."""

from __future__ import annotations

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
    assert_allowed_platform_url,
    compute_raw_sha256,
    filter_incremental_posts,
    normalize_handle,
    normalize_media_type,
    parse_utc_datetime,
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _validate_muse_api_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        raise AdapterConfigError(f"Invalid MUSE_API_URL: {url!r}")
    if scheme == "https":
        return cleaned
    if scheme == "http" and host in LOOPBACK_HOSTS:
        return cleaned
    raise AdapterConfigError(
        "MUSE_API_URL must use https:// (or http:// on loopback 127.0.0.1/localhost only)"
    )


@dataclass(frozen=True, slots=True)
class MuseAdapterConfig:
    """Configuration for MuseInstagramAdapter (zero hardcoded secrets)."""

    api_url: str | None = None
    export_dir: Path | None = None
    api_token: str | None = None
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls) -> MuseAdapterConfig:
        raw_url = os.environ.get("MUSE_API_URL", "").strip() or None
        raw_dir = os.environ.get("MUSE_EXPORT_DIR", "").strip() or None
        raw_token = os.environ.get("MUSE_API_TOKEN", "").strip() or None
        return cls(
            api_url=_validate_muse_api_url(raw_url) if raw_url else None,
            export_dir=Path(raw_dir) if raw_dir else None,
            api_token=raw_token,
        )


class MuseInstagramAdapter:
    """Adapter ingesting normalized Instagram posts from Muse exports or Muse HTTP API.

    Note: On hosts without an interactive Muse session or bridge service, both
    ``MUSE_EXPORT_DIR`` and ``MUSE_API_URL`` are unset and ``startup_check()``
    fails closed cleanly with ``ready=False``.
    """

    adapter_kind = AdapterKind.MUSE

    def __init__(
        self,
        config: MuseAdapterConfig | None = None,
        *,
        registry: InstagramAccountRegistry | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config if config is not None else MuseAdapterConfig.from_env()
        self._registry = registry if registry is not None else InstagramAccountRegistry()
        self._http_client = http_client

    def startup_check(self) -> AdapterHealthCheck:
        has_api = self._config.api_url is not None
        has_dir = self._config.export_dir is not None and self._config.export_dir.is_dir()
        configured = self._config.api_url is not None or self._config.export_dir is not None

        if has_api:
            assert self._config.api_url is not None
            _validate_muse_api_url(self._config.api_url)

        if not configured:
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=False,
                ready=False,
                reason=(
                    "MUSE_API_URL and MUSE_EXPORT_DIR are both unset; "
                    "interactive/bridge export required."
                ),
                details={"mode": "unconfigured"},
            )
        if self._config.export_dir is not None and not has_dir and not has_api:
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=True,
                ready=False,
                reason=f"MUSE_EXPORT_DIR does not exist: {self._config.export_dir}",
                details={"export_dir": str(self._config.export_dir)},
            )
        return AdapterHealthCheck(
            adapter_kind=self.adapter_kind,
            configured=True,
            ready=True,
            reason="Muse adapter ready.",
            details={
                "has_api_url": has_api,
                "has_export_dir": has_dir,
            },
        )

    def _normalize_raw_item(self, handle: str, item: Mapping[str, Any]) -> InstagramPost:
        raw_handle = str(
            item.get("account_handle")
            or item.get("username")
            or item.get("owner_username")
            or handle
        )
        norm_handle = normalize_handle(raw_handle)
        post_id = str(
            item.get("post_id") or item.get("id") or item.get("shortcode") or ""
        ).strip()
        if not post_id:
            raise InstagramAdapterError(
                "Muse post missing post_id/id/shortcode", code="bad_muse_item"
            )

        permalink = str(
            item.get("permalink")
            or item.get("url")
            or f"https://www.instagram.com/p/{post_id}/"
        )
        assert_allowed_platform_url(permalink)

        raw_media = item.get("media_urls") or item.get("images") or ()
        media_urls: tuple[str, ...]
        if isinstance(raw_media, str):
            media_urls = (assert_allowed_platform_url(raw_media),)
        else:
            media_urls = tuple(
                assert_allowed_platform_url(str(u))
                for u in raw_media
                if str(u).strip()
            )
        if not media_urls and item.get("media_url"):
            media_urls = (assert_allowed_platform_url(str(item["media_url"])),)

        raw_pub = item.get("published_at") or item.get("timestamp") or item.get("taken_at")
        if raw_pub is None:
            raise InstagramAdapterError(
                f"Muse post {post_id} missing published_at/timestamp",
                code="bad_muse_item",
            )
        published_at = parse_utc_datetime(raw_pub)

        raw_tier = item.get("account_tier")
        tier = int(raw_tier) if raw_tier is not None else self._registry.tier_for(norm_handle)

        raw_sha = str(item.get("raw_sha256") or "")
        if len(raw_sha) != 64:
            raw_sha = compute_raw_sha256(dict(item))

        cursor_val = (
            str(item["checkpoint_cursor"])
            if item.get("checkpoint_cursor")
            else f"{published_at.isoformat()}|{post_id}"
        )
        loc = item.get("location_name") or item.get("location")
        location_name = str(loc).strip() if isinstance(loc, str) and loc.strip() else None

        return InstagramPost(
            post_id=post_id,
            account_handle=norm_handle,
            account_tier=tier,
            caption=str(item.get("caption") or item.get("text") or ""),
            media_type=normalize_media_type(str(item.get("media_type") or "")),
            media_urls=media_urls,
            permalink=permalink,
            published_at=published_at,
            location_name=location_name,
            raw_sha256=raw_sha,
            adapter_kind=self.adapter_kind,
            checkpoint_cursor=cursor_val,
        )

    def _load_from_export_dir(self, handle: str) -> list[InstagramPost]:
        export_dir = self._config.export_dir
        if export_dir is None or not export_dir.is_dir():
            return []

        candidates: list[Path] = []
        for pattern in (
            f"{handle}.json",
            f"{handle}.ndjson",
            f"{handle}.jsonl",
            f"{handle}_*.json",
            f"{handle}_*.ndjson",
        ):
            candidates.extend(sorted(export_dir.glob(pattern)))
        handle_subdir = export_dir / handle
        if handle_subdir.is_dir():
            candidates.extend(sorted(handle_subdir.glob("*.json")))
            candidates.extend(sorted(handle_subdir.glob("*.ndjson")))
            candidates.extend(sorted(handle_subdir.glob("*.jsonl")))

        seen_paths: set[Path] = set()
        posts: list[InstagramPost] = []
        for file_path in candidates:
            resolved = file_path.resolve()
            if resolved in seen_paths or not file_path.is_file():
                continue
            seen_paths.add(resolved)
            text = file_path.read_text(encoding="utf-8")
            if file_path.suffix.lower() in {".ndjson", ".jsonl"}:
                for line in text.splitlines():
                    stripped = line.strip()
                    if not stripped:
                        continue
                    row = json.loads(stripped)
                    if isinstance(row, Mapping):
                        posts.append(self._normalize_raw_item(handle, row))
            else:
                parsed = json.loads(text)
                items = (
                    parsed
                    if isinstance(parsed, list)
                    else parsed.get("posts") or parsed.get("items") or []
                )
                for row in items:
                    if isinstance(row, Mapping):
                        posts.append(self._normalize_raw_item(handle, row))
        return posts

    async def _fetch_from_api(
        self,
        handle: str,
        checkpoint: InstagramCheckpoint | None,
        *,
        limit: int,
    ) -> tuple[list[InstagramPost], str | None]:
        if not self._config.api_url:
            return [], None

        url = _validate_muse_api_url(self._config.api_url)
        params: dict[str, str | int] = {"handle": handle, "limit": limit}
        if checkpoint is not None:
            if checkpoint.cursor:
                params["cursor"] = checkpoint.cursor
            if checkpoint.last_published_at is not None:
                params["since"] = checkpoint.last_published_at.isoformat()

        headers: dict[str, str] = {"Accept": "application/json"}
        if self._config.api_token:
            headers["Authorization"] = f"Bearer {self._config.api_token}"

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
                f"Muse API HTTP {resp.status_code}",
                code=f"muse_http_{resp.status_code}",
            )

        data = resp.json()
        raw_items = data if isinstance(data, list) else data.get("posts") or data.get("items") or []
        next_cursor = data.get("next_cursor") if isinstance(data, Mapping) else None
        posts = [
            self._normalize_raw_item(handle, row)
            for row in raw_items
            if isinstance(row, Mapping)
        ]
        return posts, (str(next_cursor) if next_cursor else None)

    async def fetch_since(
        self,
        handle: str,
        checkpoint: InstagramCheckpoint | None = None,
        *,
        limit: int = 50,
    ) -> AdapterFetchResult:
        """Fetch incremental posts for handle via Muse export directory and/or API endpoint."""
        norm_handle = normalize_handle(handle)
        health = self.startup_check()
        if not health.ready:
            raise AdapterConfigError(health.reason)

        collected: list[InstagramPost] = []
        cursor_override: str | None = None
        if self._config.export_dir is not None and self._config.export_dir.is_dir():
            collected.extend(self._load_from_export_dir(norm_handle))
        if self._config.api_url is not None:
            api_posts, cursor_override = await self._fetch_from_api(
                norm_handle, checkpoint, limit=limit
            )
            collected.extend(api_posts)

        filtered, next_cp = filter_incremental_posts(
            norm_handle,
            collected,
            checkpoint,
            cursor_override=cursor_override,
        )
        if len(filtered) > limit:
            filtered = filtered[:limit]
            last = filtered[-1]
            next_cp = InstagramCheckpoint(
                handle=norm_handle,
                last_post_id=last.post_id,
                last_published_at=last.published_at,
                cursor=last.checkpoint_cursor,
                seen_post_ids=(last.post_id,),
                updated_at=next_cp.updated_at,
            )

        return AdapterFetchResult(
            handle=norm_handle,
            adapter_kind=self.adapter_kind,
            posts=tuple(filtered),
            next_checkpoint=next_cp,
        )
