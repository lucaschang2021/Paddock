"""WP-2 Instagram Intelligence adapters & high-signal non-team account registry."""

from __future__ import annotations

from acquirers.instagram.account_registry import (
    CURATED_INSTAGRAM_ACCOUNTS,
    CuratedInstagramAccount,
    InstagramAccountRegistry,
)
from acquirers.instagram.base import (
    DISALLOWED_PLATFORM_DOMAINS,
    AccountCategory,
    AdapterConfigError,
    AdapterFetchResult,
    AdapterHealthCheck,
    AdapterKind,
    InstagramAdapterError,
    InstagramCheckpoint,
    InstagramPost,
    InstagramSourceAdapter,
    MediaType,
    PermissionBoundaryError,
    RateLimitBackoffError,
    assert_allowed_platform_url,
    compute_raw_sha256,
    filter_incremental_posts,
    normalize_handle,
)
from acquirers.instagram.business_discovery_adapter import (
    GRAPH_HOURLY_USER_CAP,
    BusinessDiscoveryConfig,
    GraphRateLimitSnapshot,
    InstagramBusinessDiscoveryAdapter,
    parse_graph_rate_limit_headers,
)
from acquirers.instagram.connector_adapter import (
    ConnectorAdapterConfig,
    InstagramConnectorAdapter,
)
from acquirers.instagram.muse_adapter import (
    MuseAdapterConfig,
    MuseInstagramAdapter,
)

__all__ = [
    "CURATED_INSTAGRAM_ACCOUNTS",
    "DISALLOWED_PLATFORM_DOMAINS",
    "GRAPH_HOURLY_USER_CAP",
    "AccountCategory",
    "AdapterConfigError",
    "AdapterFetchResult",
    "AdapterHealthCheck",
    "AdapterKind",
    "BusinessDiscoveryConfig",
    "ConnectorAdapterConfig",
    "CuratedInstagramAccount",
    "GraphRateLimitSnapshot",
    "InstagramAccountRegistry",
    "InstagramAdapterError",
    "InstagramBusinessDiscoveryAdapter",
    "InstagramCheckpoint",
    "InstagramConnectorAdapter",
    "InstagramPost",
    "InstagramSourceAdapter",
    "MediaType",
    "MuseAdapterConfig",
    "MuseInstagramAdapter",
    "PermissionBoundaryError",
    "RateLimitBackoffError",
    "assert_allowed_platform_url",
    "compute_raw_sha256",
    "filter_incremental_posts",
    "normalize_handle",
    "parse_graph_rate_limit_headers",
]
