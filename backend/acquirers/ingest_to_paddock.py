"""Producer module & CLI submitting verified F1 non-race observations to Paddock API."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from acquirers.non_race_extractors import (
    load_and_verify_non_race_captures,
    verify_non_race_registry,
)
from paddock_service.db import DatabaseManager
from paddock_service.intelligence import hash_producer_token
from paddock_service.models import SourceModel
from paddock_service.schemas import (
    EventPageWire,
    IOSDropEventWire,
    ObservationIn,
    ReceiptWire,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "docs" / "backend" / "sources" / "non-race-source-registry.json"
DEFAULT_CAPTURES_PATH = (
    REPO_ROOT / "docs" / "backend" / "sources" / "sprint-002-non-race-captures.json"
)


@dataclass(frozen=True, slots=True)
class IngestionReceiptSummary:
    source_id: str
    external_key: str
    idempotency_key: str
    observation_id: str
    state: str
    event_id: str | None


def build_idempotency_key(obs: ObservationIn) -> str:
    """Deterministic source-scoped retry key <= 128 ASCII chars."""
    raw = f"{obs.source_id}:{obs.external_key}:{obs.body_sha256}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    prefix = f"wp5-{obs.external_key}"[:96]
    return f"{prefix}-{digest}"


async def provision_non_race_sources(
    session: AsyncSession,
    registry_path: Path = DEFAULT_REGISTRY_PATH,
    tokens_by_source: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Upsert non-race sources in PostgreSQL with SHA-256 token digests (zero plaintext stored)."""
    entries = verify_non_race_registry(registry_path)
    issued_tokens: dict[str, str] = {}

    for sid, meta in entries.items():
        raw_token = (
            tokens_by_source[sid]
            if tokens_by_source is not None and sid in tokens_by_source
            else f"pdk_{sid}_{secrets.token_urlsafe(24)}"
        )
        token_digest = hash_producer_token(raw_token)
        is_live = str(meta.get("sprint_002_status", "")).startswith("live_captured")

        existing = (
            await session.execute(select(SourceModel).where(SourceModel.id == sid))
        ).scalar_one_or_none()

        allowed_hosts = [str(h) for h in meta.get("allowed_hosts", [])]
        if existing is None:
            session.add(
                SourceModel(
                    id=sid,
                    publisher=str(meta["publisher"]),
                    tier=int(meta["tier"]),
                    source_type=str(meta["source_type"]),
                    recommended_mode=str(meta.get("recommended_mode") or "native_static"),
                    allowed_hosts=allowed_hosts,
                    poll_interval_minutes=int(meta["poll_interval_minutes"]),
                    authority_scope=str(meta["authority_scope"]),
                    token_sha256=token_digest if is_live else None,
                    enabled=is_live,
                )
            )
        else:
            existing.publisher = str(meta["publisher"])
            existing.tier = int(meta["tier"])
            existing.source_type = str(meta["source_type"])
            existing.recommended_mode = str(meta.get("recommended_mode") or "native_static")
            existing.allowed_hosts = allowed_hosts
            existing.poll_interval_minutes = int(meta["poll_interval_minutes"])
            existing.authority_scope = str(meta["authority_scope"])
            if is_live:
                existing.token_sha256 = token_digest
                existing.enabled = True

        if is_live:
            issued_tokens[sid] = raw_token

    await session.commit()
    return issued_tokens


async def submit_observations_to_api(
    client: httpx.AsyncClient,
    observations: Sequence[ObservationIn],
    tokens_by_source: Mapping[str, str],
    *,
    verify_receipts: bool = True,
) -> list[IngestionReceiptSummary]:
    """POST verified observations to `/v1/observations` with Bearer auth & Idempotency-Key."""
    results: list[IngestionReceiptSummary] = []

    for obs in observations:
        token = tokens_by_source.get(obs.source_id)
        if not token:
            raise ValueError(f"Missing bearer token for source_id={obs.source_id!r}")
        idem_key = build_idempotency_key(obs)
        payload: dict[str, Any] = obs.model_dump(mode="json", exclude_none=True)
        headers = {
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": idem_key,
        }
        resp = await client.post("/v1/observations", json=payload, headers=headers)
        if resp.status_code != 202:
            raise RuntimeError(
                f"POST /v1/observations failed for {obs.external_key}: "
                f"HTTP {resp.status_code} {resp.text}"
            )
        receipt = ReceiptWire.model_validate(resp.json())

        if verify_receipts:
            get_resp = await client.get(
                f"/v1/observations/{receipt.observation_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            if get_resp.status_code != 200:
                raise RuntimeError(
                    f"GET /v1/observations/{receipt.observation_id} failed: "
                    f"HTTP {get_resp.status_code}"
                )
            fetched_receipt = ReceiptWire.model_validate(get_resp.json())
            if fetched_receipt.observation_id != receipt.observation_id:
                raise RuntimeError("Receipt observation_id mismatch")

        results.append(
            IngestionReceiptSummary(
                source_id=obs.source_id,
                external_key=obs.external_key,
                idempotency_key=idem_key,
                observation_id=str(receipt.observation_id),
                state=receipt.state.value,
                event_id=str(receipt.event_id) if receipt.event_id else None,
            )
        )

    return results


def _normalize_async_dsn(dsn: str) -> str:
    cleaned = dsn.strip()
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    return cleaned


def _load_tokens_map(tokens_json_arg: str | None) -> dict[str, str] | None:
    raw_source = tokens_json_arg or os.environ.get("PADDOCK_SOURCE_TOKENS_JSON")
    if not raw_source:
        return None
    candidate_path = Path(raw_source)
    if candidate_path.is_file():
        parsed = json.loads(candidate_path.read_text(encoding="utf-8"))
    else:
        parsed = json.loads(raw_source)
    if not isinstance(parsed, dict):
        raise ValueError("Tokens JSON must be an object mapping source_id -> bearer_token")
    return {str(k): str(v) for k, v in parsed.items()}


async def _run_cli(args: argparse.Namespace) -> dict[str, Any]:
    observations = load_and_verify_non_race_captures(args.captures_file)
    tokens_map = _load_tokens_map(args.tokens_json)

    dsn = args.provision_dsn or os.environ.get("PADDOCK_PROVISION_DSN")
    if dsn:
        mgr = DatabaseManager(_normalize_async_dsn(str(dsn)), pool_size=2, max_overflow=2)
        try:
            async with mgr.session_factory() as session:
                tokens_map = await provision_non_race_sources(
                    session,
                    registry_path=args.registry_file,
                    tokens_by_source=tokens_map,
                )
        finally:
            await mgr.dispose()

    if not tokens_map:
        raise RuntimeError(
            "Provide --tokens-json / PADDOCK_SOURCE_TOKENS_JSON or --provision-dsn to ingest"
        )

    async with httpx.AsyncClient(base_url=str(args.api_url), timeout=20.0) as client:
        receipts = await submit_observations_to_api(client, observations, tokens_map)
        summary: dict[str, Any] = {
            "submitted_observations": len(receipts),
            "applied_count": sum(1 for r in receipts if r.state == "applied"),
            "distinct_events": len({r.event_id for r in receipts if r.event_id}),
            "receipts": [asdict(r) for r in receipts],
        }
        if args.verify_ios:
            ev_resp = await client.get("/v1/events", params={"limit": 50})
            ev_resp.raise_for_status()
            page = EventPageWire.model_validate(ev_resp.json())

            ios_resp = await client.get("/v1/ios/drop-events")
            ios_resp.raise_for_status()
            ios_items = [IOSDropEventWire.model_validate(item) for item in ios_resp.json()]
            summary["published_events_total"] = len(page.items)
            summary["ios_drop_events_total"] = len(ios_items)
        return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url",
        default=os.environ.get("PADDOCK_API_BASE_URL", "http://127.0.0.1:8010"),
        help="Base URL of running Paddock API service",
    )
    parser.add_argument(
        "--tokens-json",
        default=None,
        help="Path to out-of-band JSON file (or JSON string) mapping source_id -> bearer token",
    )
    parser.add_argument(
        "--provision-dsn",
        default=None,
        help="Optional PostgreSQL DSN to provision non-race source rows before HTTP ingestion",
    )
    parser.add_argument(
        "--registry-file",
        type=Path,
        default=DEFAULT_REGISTRY_PATH,
        help="Path to non-race-source-registry.json",
    )
    parser.add_argument(
        "--captures-file",
        type=Path,
        default=DEFAULT_CAPTURES_PATH,
        help="Path to sprint-002-non-race-captures.json",
    )
    parser.add_argument(
        "--verify-ios",
        action="store_true",
        help="Also verify GET /v1/events and GET /v1/ios/drop-events after submission",
    )
    args = parser.parse_args()
    output = asyncio.run(_run_cli(args))
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
