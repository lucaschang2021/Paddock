"""F1 non-race activity static Scrapling 0.4.15 acquirers and Paddock API producer."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

# Muse's delivery client must import on a bare stdlib runtime. Preserve the
# public re-exports, loading optional scraping/HTTP integrations on demand.
if TYPE_CHECKING:
    from acquirers.ingest_to_paddock import (
        DEFAULT_CAPTURES_PATH,
        DEFAULT_REGISTRY_PATH,
        IngestionReceiptSummary,
        build_idempotency_key,
        provision_non_race_sources,
        submit_observations_to_api,
    )
    from acquirers.non_race_extractors import (
        BROWSER_DYNAMIC_ENABLED,
        EXTRACTOR_VERSION,
        extract_observation_from_capture,
        load_and_verify_non_race_captures,
        verify_non_race_registry,
    )

_MODULES = {
    "DEFAULT_CAPTURES_PATH": ".ingest_to_paddock",
    "DEFAULT_REGISTRY_PATH": ".ingest_to_paddock",
    "IngestionReceiptSummary": ".ingest_to_paddock",
    "build_idempotency_key": ".ingest_to_paddock",
    "provision_non_race_sources": ".ingest_to_paddock",
    "submit_observations_to_api": ".ingest_to_paddock",
    "BROWSER_DYNAMIC_ENABLED": ".non_race_extractors",
    "EXTRACTOR_VERSION": ".non_race_extractors",
    "extract_observation_from_capture": ".non_race_extractors",
    "load_and_verify_non_race_captures": ".non_race_extractors",
    "verify_non_race_registry": ".non_race_extractors",
}


def __getattr__(name: str) -> Any:
    if name not in _MODULES:
        raise AttributeError(name)
    value = getattr(import_module(_MODULES[name], __name__), name)
    globals()[name] = value
    return value


__all__ = [
    "BROWSER_DYNAMIC_ENABLED",
    "DEFAULT_CAPTURES_PATH",
    "DEFAULT_REGISTRY_PATH",
    "EXTRACTOR_VERSION",
    "IngestionReceiptSummary",
    "build_idempotency_key",
    "extract_observation_from_capture",
    "load_and_verify_non_race_captures",
    "provision_non_race_sources",
    "submit_observations_to_api",
    "verify_non_race_registry",
]
