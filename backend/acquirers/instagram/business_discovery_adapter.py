"""Official Meta Graph API Instagram Business Discovery adapter.

Important Permission Boundary:
    Personal Instagram accounts DO NOT grant ``business_discovery`` API access.
    Meta Graph API ``business_discovery`` requires:
      1. An Instagram Professional/Business account linked to a Facebook Page,
      2. A valid Graph API access token with ``instagram_basic`` and ``pages_show_list``
         (or equivalent Meta App Review scopes), and
      3. Target accounts that are themselves Instagram Business or Creator accounts
         (personal target accounts cannot be queried via ``business_discovery``).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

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
    RateLimitBackoffError,
    assert_allowed_platform_url,
    compute_raw_sha256,
    filter_incremental_posts,
    normalize_handle,
    normalize_media_type,
    parse_utc_datetime,
)

GRAPH_API_BASE_URL = "https://graph.facebook.com/v21.0"
GRAPH_HOURLY_USER_CAP = 200
NUMERIC_ID_RE = re.compile(r"^[0-9]{5,32}$")
DISALLOWED_PERSONAL_ACCOUNT_TYPES = frozenset({"personal", "consumer", "standard"})


@dataclass(frozen=True, slots=True)
class BusinessDiscoveryConfig:
    """Configuration for InstagramBusinessDiscoveryAdapter (zero hardcoded secrets)."""

    ig_business_user_id: str | None = None
    access_token: str | None = None
    account_type: str = "business"
    graph_base_url: str = GRAPH_API_BASE_URL
    hourly_request_cap: int = GRAPH_HOURLY_USER_CAP
    soft_usage_pct: float = 85.0
    hard_usage_pct: float = 98.0
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls) -> BusinessDiscoveryConfig:
        raw_id = os.environ.get("IG_BUSINESS_USER_ID", "").strip() or None
        raw_token = os.environ.get("IG_ACCESS_TOKEN", "").strip() or None
        raw_type = os.environ.get("IG_ACCOUNT_TYPE", "business").strip().lower() or "business"
        return cls(
            ig_business_user_id=raw_id,
            access_token=raw_token,
            account_type=raw_type,
        )


@dataclass(frozen=True, slots=True)
class GraphRateLimitSnapshot:
    """Parsed Meta Graph API X-App-Usage / X-Business-Use-Case-Usage header telemetry."""

    max_usage_pct: float
    estimated_regain_minutes: float | None = None
    raw_app_usage: dict[str, Any] | None = None
    raw_business_usage: dict[str, Any] | None = None


def parse_graph_rate_limit_headers(headers: Mapping[str, str]) -> GraphRateLimitSnapshot:
    """Inspect X-App-Usage and X-Business-Use-Case-Usage headers."""
    lowered = {k.lower(): v for k, v in headers.items()}
    max_pct = 0.0
    regain_minutes: float | None = None
    app_usage: dict[str, Any] | None = None
    biz_usage: dict[str, Any] | None = None

    raw_app = lowered.get("x-app-usage")
    if raw_app:
        try:
            parsed_app = json.loads(raw_app)
            if isinstance(parsed_app, dict):
                app_usage = parsed_app
                for key in ("call_count", "total_cputime", "total_time"):
                    val = parsed_app.get(key)
                    if isinstance(val, (int, float)):
                        max_pct = max(max_pct, float(val))
        except json.JSONDecodeError:
            pass

    raw_biz = lowered.get("x-business-use-case-usage")
    if raw_biz:
        try:
            parsed_biz = json.loads(raw_biz)
            if isinstance(parsed_biz, dict):
                biz_usage = parsed_biz
                for entries in parsed_biz.values():
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        for key in ("call_count", "total_cputime", "total_time"):
                            val = entry.get(key)
                            if isinstance(val, (int, float)):
                                max_pct = max(max_pct, float(val))
                        est = entry.get("estimated_time_to_regain_access")
                        if isinstance(est, (int, float)) and float(est) > 0:
                            regain_minutes = (
                                float(est)
                                if regain_minutes is None
                                else max(regain_minutes, float(est))
                            )
        except json.JSONDecodeError:
            pass

    return GraphRateLimitSnapshot(
        max_usage_pct=max_pct,
        estimated_regain_minutes=regain_minutes,
        raw_app_usage=app_usage,
        raw_business_usage=biz_usage,
    )


class InstagramBusinessDiscoveryAdapter:
    """Meta Graph API v21.0 business_discovery adapter with permission & rate-limit guards."""

    adapter_kind = AdapterKind.BUSINESS_DISCOVERY

    def __init__(
        self,
        config: BusinessDiscoveryConfig | None = None,
        *,
        registry: InstagramAccountRegistry | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config if config is not None else BusinessDiscoveryConfig.from_env()
        self._registry = registry if registry is not None else InstagramAccountRegistry()
        self._http_client = http_client

    def startup_check(self) -> AdapterHealthCheck:
        """Fail-closed startup check for Meta Business Discovery credentials & account type."""
        if self._config.account_type in DISALLOWED_PERSONAL_ACCOUNT_TYPES:
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=True,
                ready=False,
                reason=(
                    "Personal Instagram accounts DO NOT grant Meta Graph API business_discovery "
                    "permissions. An Instagram Professional/Business account linked to a Facebook "
                    "Page with instagram_basic + pages_show_list is required."
                ),
                details={"account_type": self._config.account_type},
            )

        if not self._config.ig_business_user_id or not self._config.access_token:
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=False,
                ready=False,
                reason=(
                    "Missing IG_BUSINESS_USER_ID or IG_ACCESS_TOKEN. Business Discovery requires "
                    "an Instagram Business account linked to a Facebook Page (instagram_basic + "
                    "pages_show_list)."
                ),
                details={
                    "has_ig_business_user_id": bool(self._config.ig_business_user_id),
                    "has_access_token": bool(self._config.access_token),
                },
            )

        if not NUMERIC_ID_RE.fullmatch(self._config.ig_business_user_id):
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=True,
                ready=False,
                reason="IG_BUSINESS_USER_ID must be a numeric Instagram Business Account ID.",
                details={"ig_business_user_id_valid": False},
            )

        if not self._config.graph_base_url.startswith("https://"):
            return AdapterHealthCheck(
                adapter_kind=self.adapter_kind,
                configured=True,
                ready=False,
                reason="graph_base_url must use https://",
                details={},
            )

        return AdapterHealthCheck(
            adapter_kind=self.adapter_kind,
            configured=True,
            ready=True,
            reason="Meta Graph API Business Discovery adapter ready.",
            details={
                "hourly_request_cap": self._config.hourly_request_cap,
                "account_type": self._config.account_type,
                "required_scopes": ["instagram_basic", "pages_show_list"],
            },
        )

    def _build_fields_param(
        self,
        target_handle: str,
        *,
        limit: int,
        after_cursor: str | None = None,
    ) -> str:
        after_clause = f".after({after_cursor})" if after_cursor else ""
        return (
            f"business_discovery.username({target_handle})"
            f"{{id,username,media.limit({limit}){after_clause}"
            f"{{id,caption,media_type,media_url,permalink,timestamp,"
            f"children{{media_type,media_url}}}}}}"
        )

    def _normalize_media_item(self, handle: str, item: Mapping[str, Any]) -> InstagramPost:
        post_id = str(item.get("id") or "").strip()
        if not post_id:
            raise InstagramAdapterError("Graph API media item missing id", code="bad_graph_item")

        permalink = str(item.get("permalink") or f"https://www.instagram.com/p/{post_id}/")
        assert_allowed_platform_url(permalink)

        urls: list[str] = []
        if item.get("media_url"):
            urls.append(assert_allowed_platform_url(str(item["media_url"])))
        children = item.get("children")
        if isinstance(children, Mapping):
            for child in children.get("data") or ():
                if isinstance(child, Mapping) and child.get("media_url"):
                    child_url = assert_allowed_platform_url(str(child["media_url"]))
                    if child_url not in urls:
                        urls.append(child_url)

        ts_raw = item.get("timestamp")
        if not ts_raw:
            raise InstagramAdapterError(
                f"Graph API media item {post_id} missing timestamp",
                code="bad_graph_item",
            )
        published_at = parse_utc_datetime(str(ts_raw))

        return InstagramPost(
            post_id=post_id,
            account_handle=handle,
            account_tier=self._registry.tier_for(handle),
            caption=str(item.get("caption") or ""),
            media_type=normalize_media_type(str(item.get("media_type") or "")),
            media_urls=tuple(urls),
            permalink=permalink,
            published_at=published_at,
            location_name=None,
            raw_sha256=compute_raw_sha256(dict(item)),
            adapter_kind=self.adapter_kind,
            checkpoint_cursor=f"{published_at.isoformat()}|{post_id}",
        )

    def _raise_for_graph_error(
        self,
        status_code: int,
        payload: Mapping[str, Any] | None,
        rate_snapshot: GraphRateLimitSnapshot,
        retry_after_header: str | None,
    ) -> None:
        err = payload.get("error") if isinstance(payload, Mapping) else None
        code = int(err.get("code", 0)) if isinstance(err, Mapping) else 0
        subcode = int(err.get("error_subcode", 0)) if isinstance(err, Mapping) else 0
        msg = str(err.get("message", "")) if isinstance(err, Mapping) else f"HTTP {status_code}"

        # Rate-limit / throttling codes on Meta Graph API
        if status_code == 429 or code in {4, 17, 32, 613}:
            retry_secs = 3600.0
            if retry_after_header and retry_after_header.isdigit():
                retry_secs = float(retry_after_header)
            elif rate_snapshot.estimated_regain_minutes is not None:
                retry_secs = rate_snapshot.estimated_regain_minutes * 60.0
            raise RateLimitBackoffError(
                f"Meta Graph API rate limit reached (code={code}): {msg}",
                retry_after_seconds=retry_secs,
                usage_pct=rate_snapshot.max_usage_pct,
            )

        # Permission / personal-account errors (10/190/200/803/2207013)
        if code in {10, 190, 200} or subcode == 2207013 or "personal" in msg.lower():
            raise PermissionBoundaryError(
                f"Meta Graph API permission/account-type error (code={code}, "
                f"subcode={subcode}): {msg}. "
                "Personal Instagram accounts cannot be queried via business_discovery and personal "
                "tokens lack instagram_basic + pages_show_list permissions.",
                code="graph_permission_denied",
            )

        raise InstagramAdapterError(
            f"Meta Graph API error HTTP {status_code} (code={code}): {msg}",
            code=f"graph_http_{status_code}",
        )

    async def fetch_since(
        self,
        handle: str,
        checkpoint: InstagramCheckpoint | None = None,
        *,
        limit: int = 25,
        max_pages: int = 3,
    ) -> AdapterFetchResult:
        """Query Meta Graph API business_discovery for a public Business/Creator target handle."""
        norm_handle = normalize_handle(handle)
        health = self.startup_check()
        if not health.ready:
            if self._config.account_type in DISALLOWED_PERSONAL_ACCOUNT_TYPES:
                raise PermissionBoundaryError(health.reason)
            raise AdapterConfigError(health.reason)

        assert self._config.ig_business_user_id is not None
        assert self._config.access_token is not None

        url = f"{self._config.graph_base_url.rstrip('/')}/{self._config.ig_business_user_id}"
        after_cursor: str | None = None
        all_posts: list[InstagramPost] = []
        warnings: list[str] = []
        last_rate_snapshot = GraphRateLimitSnapshot(max_usage_pct=0.0)
        latest_paging_cursor: str | None = None

        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.AsyncClient(timeout=self._config.timeout_seconds)
        )
        try:
            for _page_idx in range(max_pages):
                fields = self._build_fields_param(
                    norm_handle,
                    limit=min(limit, 50),
                    after_cursor=after_cursor,
                )
                params = {
                    "fields": fields,
                    "access_token": self._config.access_token,
                }
                resp = await client.get(url, params=params)
                last_rate_snapshot = parse_graph_rate_limit_headers(resp.headers)

                parsed_body: dict[str, Any] | None = None
                try:
                    raw_json = resp.json()
                    if isinstance(raw_json, dict):
                        parsed_body = raw_json
                except ValueError:
                    parsed_body = None

                if resp.status_code >= 400 or (parsed_body and "error" in parsed_body):
                    self._raise_for_graph_error(
                        resp.status_code,
                        parsed_body,
                        last_rate_snapshot,
                        resp.headers.get("retry-after"),
                    )

                if last_rate_snapshot.max_usage_pct >= self._config.hard_usage_pct:
                    regain_secs = (
                        last_rate_snapshot.estimated_regain_minutes * 60.0
                        if last_rate_snapshot.estimated_regain_minutes is not None
                        else 900.0
                    )
                    raise RateLimitBackoffError(
                        f"Graph API usage {last_rate_snapshot.max_usage_pct:.1f}% "
                        "exceeded hard threshold",
                        retry_after_seconds=regain_secs,
                        usage_pct=last_rate_snapshot.max_usage_pct,
                    )

                if last_rate_snapshot.max_usage_pct >= self._config.soft_usage_pct:
                    warnings.append(
                        f"Graph API usage approaching cap: {last_rate_snapshot.max_usage_pct:.1f}%"
                    )

                bd = (parsed_body or {}).get("business_discovery")
                if not isinstance(bd, Mapping):
                    break
                media_block = bd.get("media")
                if not isinstance(media_block, Mapping):
                    break
                items = media_block.get("data") or []
                page_posts: list[InstagramPost] = []
                for item in items:
                    if isinstance(item, Mapping):
                        page_posts.append(self._normalize_media_item(norm_handle, item))
                all_posts.extend(page_posts)

                paging = media_block.get("paging")
                next_after: str | None = None
                if isinstance(paging, Mapping):
                    cursors = paging.get("cursors")
                    if isinstance(cursors, Mapping) and cursors.get("after"):
                        next_after = str(cursors["after"])
                if next_after:
                    latest_paging_cursor = next_after

                # Early-stop pagination once we reach posts at or older than checkpoint
                if (
                    checkpoint is not None
                    and checkpoint.last_published_at is not None
                    and page_posts
                    and min(p.published_at for p in page_posts) <= checkpoint.last_published_at
                ):
                    break
                if not next_after or not media_block.get("paging", {}).get("next"):
                    break
                after_cursor = next_after
        finally:
            if owns_client:
                await client.aclose()

        filtered, next_cp = filter_incremental_posts(
            norm_handle,
            all_posts,
            checkpoint,
            cursor_override=latest_paging_cursor,
        )
        remaining_est = max(
            0,
            int(
                round(
                    self._config.hourly_request_cap
                    * max(0.0, 100.0 - last_rate_snapshot.max_usage_pct)
                    / 100.0
                )
            ),
        )
        retry_after = (
            60.0
            if last_rate_snapshot.max_usage_pct >= self._config.soft_usage_pct
            else None
        )
        return AdapterFetchResult(
            handle=norm_handle,
            adapter_kind=self.adapter_kind,
            posts=tuple(filtered),
            next_checkpoint=next_cp,
            rate_limit_remaining=remaining_est,
            retry_after_seconds=retry_after,
            warnings=tuple(warnings),
        )
