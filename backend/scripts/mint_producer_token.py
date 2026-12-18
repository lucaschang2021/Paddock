"""Provision source registry rows and mint SHA-256 hashed producer tokens out-of-band.

Security invariants:
1. Plaintext producer tokens (`pdk_live_<random>`) are NEVER stored in PostgreSQL;
   only `SHA-256(token)` is persisted in `paddock.source.token_sha256`.
2. Plaintext tokens are NEVER emitted to structured server logs.
3. If `--output-credentials` is provided, the output path MUST reside outside the Git
   repository working tree so credentials cannot be accidentally committed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from paddock_service.config import Settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.intelligence import SOURCE_ID_RE, hash_producer_token  # noqa: E402
from paddock_service.models import SourceModel  # noqa: E402

VALID_SOURCE_TYPES = {"url", "rss", "api"}
VALID_RECOMMENDED_MODES = {"native_static", "official_json_api", "wp3_dynamic_candidate"}


def _load_env_file(env_file: Path) -> None:
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        clean_key = key.strip()
        clean_val = value.strip().strip('"').strip("'")
        if clean_key and clean_key not in os.environ:
            os.environ[clean_key] = clean_val


def _assert_outside_git_worktree(target: Path) -> Path:
    resolved = target.expanduser().resolve()
    repo_resolved = REPO_ROOT.resolve()
    try:
        resolved.relative_to(repo_resolved)
    except ValueError:
        return resolved
    raise ValueError(
        f"Refusing to write plaintext producer credentials inside repository tree: {resolved}"
    )


def _normalize_registry_entry(entry: dict[str, Any], *, force_enable: bool) -> dict[str, Any]:
    raw_id = str(entry.get("source_id") or entry.get("id") or "").strip()
    if not SOURCE_ID_RE.fullmatch(raw_id):
        raise ValueError(f"Invalid source_id '{raw_id}' in registry")

    publisher = str(entry.get("publisher") or entry.get("organizer") or raw_id).strip()
    tier = int(entry.get("tier", 3))
    if not (1 <= tier <= 5):
        tier = max(1, min(5, tier))

    raw_type = str(entry.get("source_type") or "url").strip().lower()
    source_type = raw_type if raw_type in VALID_SOURCE_TYPES else "url"

    raw_mode = entry.get("recommended_mode") or entry.get("recommended_acquisition_mode")
    recommended_mode: str | None = None
    if isinstance(raw_mode, str) and raw_mode.strip() in VALID_RECOMMENDED_MODES:
        recommended_mode = raw_mode.strip()
    elif source_type == "api":
        recommended_mode = "official_json_api"
    else:
        recommended_mode = "native_static"

    raw_hosts = entry.get("allowed_hosts")
    allowed_hosts: list[str] = []
    if isinstance(raw_hosts, list):
        allowed_hosts = [str(h).strip().lower() for h in raw_hosts if str(h).strip()]
    if not allowed_hosts:
        seed_url = str(entry.get("seed_url") or entry.get("source_url") or "").strip()
        parsed = urlsplit(seed_url)
        if parsed.hostname:
            allowed_hosts = [parsed.hostname.lower()]
    if not allowed_hosts:
        raise ValueError(f"Source '{raw_id}' must declare at least one allowed_hosts entry")

    raw_poll = entry.get("poll_interval_minutes")
    poll_interval: int | None = None
    if isinstance(raw_poll, int):
        poll_interval = max(15, min(10080, raw_poll))

    authority_scope = entry.get("authority_scope")
    external_key_rule = entry.get("external_key_rule")
    if force_enable:
        enabled = True
    elif "enabled" in entry:
        enabled = bool(entry["enabled"])
    elif "sprint_002_status" in entry:
        enabled = str(entry["sprint_002_status"]).startswith("live_captured")
    else:
        enabled = True

    return {
        "id": raw_id,
        "publisher": publisher,
        "tier": tier,
        "source_type": source_type,
        "recommended_mode": recommended_mode,
        "allowed_hosts": allowed_hosts,
        "poll_interval_minutes": poll_interval,
        "authority_scope": str(authority_scope).strip() if authority_scope else None,
        "external_key_rule": str(external_key_rule).strip() if external_key_rule else None,
        "enabled": enabled,
    }


def _generate_producer_token(source_id: str) -> str:
    prefix_slug = source_id.replace("-", "_")[:20]
    return f"pdk_live_{prefix_slug}_{secrets.token_urlsafe(32)}"


async def provision_sources_and_tokens(
    entries: list[dict[str, Any]],
    *,
    database_url: str,
    rotate_existing: bool,
) -> dict[str, Any]:
    db = DatabaseManager(database_url, pool_size=2, max_overflow=2)
    minted_tokens: dict[str, str] = {}
    provisioned_meta: list[dict[str, Any]] = []
    try:
        async with db.session_factory() as session:
            async with session.begin():
                for spec in entries:
                    source_id = spec["id"]
                    existing = (
                        await session.execute(
                            select(SourceModel).where(SourceModel.id == source_id)
                        )
                    ).scalar_one_or_none()

                    should_mint = bool(spec["enabled"]) and (
                        existing is None
                        or existing.token_sha256 is None
                        or rotate_existing
                    )
                    token_digest: str | None = (
                        existing.token_sha256 if (existing and spec["enabled"]) else None
                    )
                    if should_mint:
                        raw_token = _generate_producer_token(source_id)
                        token_digest = hash_producer_token(raw_token)
                        minted_tokens[source_id] = raw_token

                    if existing is None:
                        row = SourceModel(
                            id=source_id,
                            publisher=spec["publisher"],
                            tier=spec["tier"],
                            source_type=spec["source_type"],
                            recommended_mode=spec["recommended_mode"],
                            allowed_hosts=spec["allowed_hosts"],
                            poll_interval_minutes=spec["poll_interval_minutes"],
                            authority_scope=spec["authority_scope"],
                            external_key_rule=spec["external_key_rule"],
                            token_sha256=token_digest,
                            enabled=spec["enabled"],
                        )
                        session.add(row)
                    else:
                        existing.publisher = spec["publisher"]
                        existing.tier = spec["tier"]
                        existing.source_type = spec["source_type"]
                        existing.recommended_mode = spec["recommended_mode"]
                        existing.allowed_hosts = spec["allowed_hosts"]
                        existing.poll_interval_minutes = spec["poll_interval_minutes"]
                        existing.authority_scope = spec["authority_scope"]
                        existing.external_key_rule = spec["external_key_rule"]
                        existing.enabled = spec["enabled"]
                        existing.token_sha256 = token_digest if spec["enabled"] else None

                    provisioned_meta.append(
                        {
                            "source_id": source_id,
                            "tier": spec["tier"],
                            "allowed_hosts": spec["allowed_hosts"],
                            "enabled": spec["enabled"],
                            "token_minted": should_mint,
                            "token_sha256_prefix": (token_digest or "")[:12],
                        }
                    )
    finally:
        await db.dispose()

    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "sources": provisioned_meta,
        "tokens": minted_tokens,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Provision Paddock sources and mint out-of-band SHA-256 producer tokens."
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional untracked .env file supplying PADDOCK_DATABASE_URL.",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        action="append",
        default=[],
        help="Path to a source-registry JSON file (repeatable).",
    )
    parser.add_argument(
        "--source-id",
        type=str,
        default=None,
        help="Single source_id to provision/mint when not passing --registry.",
    )
    parser.add_argument(
        "--publisher",
        type=str,
        default=None,
        help="Publisher name for --source-id.",
    )
    parser.add_argument(
        "--tier",
        type=int,
        default=3,
        choices=[1, 2, 3, 4, 5],
        help="Authority tier (1..5) for --source-id.",
    )
    parser.add_argument(
        "--source-type",
        type=str,
        default="url",
        choices=["url", "rss", "api"],
        help="Source type for --source-id.",
    )
    parser.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Allowed HTTPS hostname for --source-id (repeatable).",
    )
    parser.add_argument(
        "--enable-all",
        action="store_true",
        help="Mark provisioned sources as enabled=True in paddock.source.",
    )
    parser.add_argument(
        "--rotate",
        action="store_true",
        help="Rotate/re-mint tokens even if a source already has a token_sha256 digest.",
    )
    parser.add_argument(
        "--output-credentials",
        type=Path,
        default=None,
        help="Out-of-band file path OUTSIDE the git repo to write minted bearer tokens JSON.",
    )
    parser.add_argument(
        "--output-tokens-map",
        type=Path,
        default=None,
        help="Out-of-band file path OUTSIDE the git repo to write flat {source_id: token} JSON.",
    )
    parser.add_argument(
        "--print-tokens",
        action="store_true",
        help="Emit plaintext tokens to stdout JSON (for one-time interactive operator delivery).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.env_file is not None:
        _load_env_file(args.env_file)

    output_path: Path | None = None
    if args.output_credentials is not None:
        output_path = _assert_outside_git_worktree(args.output_credentials)
    tokens_map_path: Path | None = None
    if args.output_tokens_map is not None:
        tokens_map_path = _assert_outside_git_worktree(args.output_tokens_map)

    normalized_entries: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for reg_path in args.registry:
        raw_doc: Any = json.loads(reg_path.read_text(encoding="utf-8"))
        raw_list = raw_doc.get("sources", []) if isinstance(raw_doc, dict) else raw_doc
        if not isinstance(raw_list, list):
            raise ValueError(f"Registry file {reg_path} does not contain a 'sources' array")
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            spec = _normalize_registry_entry(item, force_enable=args.enable_all)
            if spec["id"] not in seen_ids:
                seen_ids.add(spec["id"])
                normalized_entries.append(spec)

    if args.source_id:
        single_spec = _normalize_registry_entry(
            {
                "source_id": args.source_id,
                "publisher": args.publisher or args.source_id,
                "tier": args.tier,
                "source_type": args.source_type,
                "allowed_hosts": args.allowed_host,
                "enabled": True,
            },
            force_enable=True,
        )
        if single_spec["id"] not in seen_ids:
            seen_ids.add(single_spec["id"])
            normalized_entries.append(single_spec)

    if not normalized_entries:
        raise SystemExit("Provide at least one --registry <file.json> or --source-id <id>.")

    settings = Settings()
    database_url = settings.require_database_url()
    result = asyncio.run(
        provision_sources_and_tokens(
            normalized_entries,
            database_url=database_url,
            rotate_existing=args.rotate,
        )
    )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        existing_tokens: dict[str, str] = {}
        if output_path.exists():
            try:
                prev_doc = json.loads(output_path.read_text(encoding="utf-8"))
                if isinstance(prev_doc, dict) and isinstance(prev_doc.get("tokens"), dict):
                    existing_tokens = {
                        str(k): str(v) for k, v in prev_doc["tokens"].items()
                    }
            except json.JSONDecodeError:
                existing_tokens = {}
        merged_tokens = {**existing_tokens, **result["tokens"]}
        credential_bundle = {
            "generated_at": result["generated_at"],
            "sources": result["sources"],
            "tokens": merged_tokens,
        }
        output_path.write_text(
            json.dumps(credential_bundle, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    if tokens_map_path is not None:
        tokens_map_path.parent.mkdir(parents=True, exist_ok=True)
        prev_map: dict[str, str] = {}
        if tokens_map_path.exists():
            try:
                loaded_map = json.loads(tokens_map_path.read_text(encoding="utf-8"))
                if isinstance(loaded_map, dict):
                    prev_map = {str(k): str(v) for k, v in loaded_map.items()}
            except json.JSONDecodeError:
                prev_map = {}
        tokens_map_path.write_text(
            json.dumps({**prev_map, **result["tokens"]}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    safe_summary: dict[str, Any] = {
        "generated_at": result["generated_at"],
        "provisioned_count": len(result["sources"]),
        "minted_count": len(result["tokens"]),
        "credentials_file": str(output_path) if output_path else None,
        "tokens_map_file": str(tokens_map_path) if tokens_map_path else None,
        "sources": result["sources"],
    }
    if args.print_tokens:
        safe_summary["tokens"] = result["tokens"]

    sys.stdout.write(json.dumps(safe_summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
