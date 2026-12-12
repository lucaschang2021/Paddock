"""WP-2 Instagram Intelligence adapters & high-signal non-team account registry."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

# Muse's delivery client must import on a bare stdlib runtime. Preserve the
# public re-exports, loading optional scraping/HTTP integrations on demand.
if TYPE_CHECKING:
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

_MODULES = {
    "CURATED_INSTAGRAM_ACCOUNTS": ".account_registry",
    "CuratedInstagramAccount": ".account_registry",
    "InstagramAccountRegistry": ".account_registry",
    "DISALLOWED_PLATFORM_DOMAINS": ".base",
    "AccountCategory": ".base",
    "AdapterConfigError": ".base",
    "AdapterFetchResult": ".base",
    "AdapterHealthCheck": ".base",
    "AdapterKind": ".base",
    "InstagramAdapterError": ".base",
    "InstagramCheckpoint": ".base",
    "InstagramPost": ".base",
    "InstagramSourceAdapter": ".base",
    "MediaType": ".base",
    "PermissionBoundaryError": ".base",
    "RateLimitBackoffError": ".base",
    "assert_allowed_platform_url": ".base",
    "compute_raw_sha256": ".base",
    "filter_incremental_posts": ".base",
    "normalize_handle": ".base",
    "GRAPH_HOURLY_USER_CAP": ".business_discovery_adapter",
    "BusinessDiscoveryConfig": ".business_discovery_adapter",
    "GraphRateLimitSnapshot": ".business_discovery_adapter",
    "InstagramBusinessDiscoveryAdapter": ".business_discovery_adapter",
    "parse_graph_rate_limit_headers": ".business_discovery_adapter",
    "ConnectorAdapterConfig": ".connector_adapter",
    "InstagramConnectorAdapter": ".connector_adapter",
    "MuseAdapterConfig": ".muse_adapter",
    "MuseInstagramAdapter": ".muse_adapter",
}


def __getattr__(name: str) -> Any:
    if name not in _MODULES:
        raise AttributeError(name)
    value = getattr(import_module(_MODULES[name], __name__), name)
    globals()[name] = value
    return value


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
