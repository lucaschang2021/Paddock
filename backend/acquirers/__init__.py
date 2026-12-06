"""F1 non-race activity static Scrapling 0.4.15 acquirers and Paddock API producer."""

from __future__ import annotations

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
