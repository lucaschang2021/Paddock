"""Provision source registry rows, mint/rotate/revoke SHA-256 producer tokens out-of-band.

Security invariants:
1. Plaintext producer tokens (`pdk_live_<random>`) are NEVER stored in PostgreSQL;
   only `SHA-256(token)` is persisted in `paddock.producer_token` (and `paddock.source`).
2. Plaintext tokens are NEVER emitted to structured server logs.
3. If `--output-credentials` or `--output-tokens-map` is provided, the output path MUST
   reside outside the Git repository working tree so credentials cannot be committed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import or_, select  # noqa: E402

from paddock_service.config import Settings  # noqa: E402
from paddock_service.db import DatabaseManager  # noqa: E402
from paddock_service.intelligence import SOURCE_ID_RE, hash_producer_token  # noqa: E402
from paddock_service.models import ProducerTokenModel, SourceModel  # noqa: E402

VALID_SOURCE_TYPES = {"url", "rss", "api"}
VALID_RECOMMENDED_MODES = {"native_static", "official_json_api", "wp3_dynamic_candidate"}
DEFAULT_SCOPES = ["observations:write", "runs:write", "receipts:read"]

MUSE_SOURCE_SPEC: dict[str, Any] = {
    "source_id": "muse-instagram-cloud",
    "publisher": "Muse Cloud Instagram Connector",
    "tier": 5,
    "source_type": "api",
    "recommended_mode": "official_json_api",
    "allowed_hosts": ["www.instagram.com", "instagram.com"],
    "poll_interval_minutes": 60,
    "authority_scope": "Instagram scheduled non-race F1 intelligence via Muse Cloud",
    "enabled": True,
}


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


def _parse_scopes(raw_scopes: list[str] | None) -> list[str]:
    if not raw_scopes:
        return list(DEFAULT_SCOPES)
    parsed: list[str] = []
    seen: set[str] = set()
    for entry in raw_scopes:
        for tok in entry.split(","):
            clean = tok.strip()
            if clean and clean not in seen:
                seen.add(clean)
                parsed.append(clean)
    return parsed or list(DEFAULT_SCOPES)


async def provision_sources_and_tokens(
    entries: list[dict[str, Any]],
    *,
    database_url: str,
    rotate_existing: bool,
    label: str = "default",
    scopes: list[str] | None = None,
    expires_days: int | None = None,
) -> dict[str, Any]:
    db = DatabaseManager(database_url, pool_size=2, max_overflow=2)
    minted_tokens: dict[str, str] = {}
    provisioned_meta: list[dict[str, Any]] = []
    effective_scopes = list(scopes) if scopes else list(DEFAULT_SCOPES)
    now_utc = datetime.now(UTC)
    expires_at = (
        now_utc + timedelta(days=expires_days)
        if expires_days is not None and expires_days > 0
        else None
    )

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

                    active_tokens = list(
                        (
                            await session.execute(
                                select(ProducerTokenModel).where(
                                    ProducerTokenModel.source_id == source_id,
                                    ProducerTokenModel.revoked_at.is_(None),
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )

                    has_active_token = bool(active_tokens) or (
                        existing is not None and existing.token_sha256 is not None
                    )
                    should_mint = bool(spec["enabled"]) and (
                        not has_active_token or rotate_existing
                    )
                    token_digest: str | None = (
                        existing.token_sha256 if (existing and spec["enabled"]) else None
                    )
                    token_id_str: str | None = None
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
                        await session.flush()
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

                    if should_mint and token_digest is not None:
                        pt_id = uuid.uuid4()
                        token_id_str = str(pt_id)
                        session.add(
                            ProducerTokenModel(
                                id=pt_id,
                                source_id=source_id,
                                token_sha256=token_digest,
                                label=label.strip() or "default",
                                scopes=effective_scopes,
                                expires_at=expires_at,
                            )
                        )

                    provisioned_meta.append(
                        {
                            "source_id": source_id,
                            "tier": spec["tier"],
                            "allowed_hosts": spec["allowed_hosts"],
                            "enabled": spec["enabled"],
                            "token_minted": should_mint,
                            "token_id": token_id_str,
                            "label": label if should_mint else None,
                            "scopes": effective_scopes if should_mint else None,
                            "expires_at": (
                                expires_at.isoformat().replace("+00:00", "Z")
                                if (should_mint and expires_at)
                                else None
                            ),
                            "token_sha256_prefix": (token_digest or "")[:12],
                        }
                    )
    finally:
        await db.dispose()

    return {
        "generated_at": now_utc.isoformat().replace("+00:00", "Z"),
        "sources": provisioned_meta,
        "tokens": minted_tokens,
    }


async def revoke_producer_token(
    *,
    database_url: str,
    identifier: str,
    reason: str,
) -> dict[str, Any]:
    """Revoke a producer token by UUID or SHA-256 hex/prefix without disabling the source."""
    db = DatabaseManager(database_url, pool_size=2, max_overflow=2)
    now_utc = datetime.now(UTC)
    clean_id = identifier.strip()
    try:
        async with db.session_factory() as session:
            async with session.begin():
                parsed_uuid: uuid.UUID | None = None
                try:
                    parsed_uuid = uuid.UUID(clean_id)
                except ValueError:
                    parsed_uuid = None

                if parsed_uuid is not None:
                    stmt = select(ProducerTokenModel).where(ProducerTokenModel.id == parsed_uuid)
                else:
                    stmt = select(ProducerTokenModel).where(
                        or_(
                            ProducerTokenModel.token_sha256 == clean_id.lower(),
                            ProducerTokenModel.token_sha256.startswith(clean_id.lower()),
                        )
                    )
                matches = list((await session.execute(stmt)).scalars().all())
                if not matches:
                    raise ValueError(f"No producer_token matched identifier '{clean_id}'")
                if len(matches) > 1:
                    raise ValueError(
                        f"Ambiguous token prefix '{clean_id}' matched {len(matches)} rows"
                    )
                token_row = matches[0]
                token_row.revoked_at = now_utc
                token_row.revoked_reason = reason.strip() or "revoked_by_operator"

                # Also clear legacy source.token_sha256 if it matched the same digest
                src_row = (
                    await session.execute(
                        select(SourceModel).where(SourceModel.id == token_row.source_id)
                    )
                ).scalar_one_or_none()
                if src_row is not None and src_row.token_sha256 == token_row.token_sha256:
                    src_row.token_sha256 = None

                return {
                    "revoked": True,
                    "token_id": str(token_row.id),
                    "source_id": token_row.source_id,
                    "token_sha256_prefix": token_row.token_sha256[:12],
                    "revoked_at": now_utc.isoformat().replace("+00:00", "Z"),
                    "revoked_reason": token_row.revoked_reason,
                }
    finally:
        await db.dispose()


async def list_producer_tokens(
    *,
    database_url: str,
    source_id: str | None = None,
) -> list[dict[str, Any]]:
    """List producer token metadata (never plaintext)."""
    db = DatabaseManager(database_url, pool_size=2, max_overflow=2)
    try:
        async with db.session_factory() as session:
            stmt = select(ProducerTokenModel).order_by(ProducerTokenModel.created_at.desc())
            if source_id:
                stmt = stmt.where(ProducerTokenModel.source_id == source_id)
            rows = (await session.execute(stmt)).scalars().all()
            return [
                {
                    "token_id": str(r.id),
                    "source_id": r.source_id,
                    "label": r.label,
                    "scopes": list(r.scopes or []),
                    "token_sha256_prefix": r.token_sha256[:12],
                    "created_at": r.created_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                    "expires_at": (
                        r.expires_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                        if r.expires_at
                        else None
                    ),
                    "revoked_at": (
                        r.revoked_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                        if r.revoked_at
                        else None
                    ),
                    "revoked_reason": r.revoked_reason,
                    "last_used_at": (
                        r.last_used_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                        if r.last_used_at
                        else None
                    ),
                }
                for r in rows
            ]
    finally:
        await db.dispose()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Provision Paddock sources and mint/revoke SHA-256 producer tokens."
    )
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--registry", type=Path, action="append", default=[])
    parser.add_argument("--source-id", type=str, default=None)
    parser.add_argument("--publisher", type=str, default=None)
    parser.add_argument("--tier", type=int, default=3, choices=[1, 2, 3, 4, 5])
    parser.add_argument("--source-type", type=str, default="url", choices=["url", "rss", "api"])
    parser.add_argument("--allowed-host", action="append", default=[])
    parser.add_argument("--enable-all", action="store_true")
    parser.add_argument("--rotate", action="store_true")
    parser.add_argument("--label", type=str, default="default")
    parser.add_argument("--scopes", action="append", default=[])
    parser.add_argument("--expires-days", type=int, default=None)
    parser.add_argument(
        "--register-muse",
        action="store_true",
        help="Register built-in `muse-instagram-cloud` source and mint a scoped token.",
    )
    parser.add_argument(
        "--revoke",
        type=str,
        default=None,
        help="Revoke an existing producer token by UUID or SHA-256 hex/prefix.",
    )
    parser.add_argument("--revoke-reason", type=str, default="revoked_by_operator")
    parser.add_argument(
        "--list",
        action="store_true",
        dest="list_tokens",
        help="List producer_token metadata (optionally filtered by --source-id).",
    )
    parser.add_argument("--output-credentials", type=Path, default=None)
    parser.add_argument("--output-tokens-map", type=Path, default=None)
    parser.add_argument("--print-tokens", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.env_file is not None:
        _load_env_file(args.env_file)

    settings = Settings()
    database_url = settings.require_database_url()

    if args.revoke:
        rev_res = asyncio.run(
            revoke_producer_token(
                database_url=database_url,
                identifier=args.revoke,
                reason=args.revoke_reason,
            )
        )
        sys.stdout.write(json.dumps(rev_res, indent=2) + "\n")
        return 0

    if args.list_tokens:
        listed = asyncio.run(
            list_producer_tokens(
                database_url=database_url,
                source_id=args.source_id,
            )
        )
        sys.stdout.write(json.dumps({"tokens": listed}, indent=2) + "\n")
        return 0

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

    if args.register_muse:
        muse_spec = _normalize_registry_entry(MUSE_SOURCE_SPEC, force_enable=True)
        if muse_spec["id"] not in seen_ids:
            seen_ids.add(muse_spec["id"])
            normalized_entries.append(muse_spec)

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
        raise SystemExit(
            "Provide --registry, --source-id, --register-muse, --revoke, or --list."
        )

    result = asyncio.run(
        provision_sources_and_tokens(
            normalized_entries,
            database_url=database_url,
            rotate_existing=args.rotate,
            label=args.label,
            scopes=_parse_scopes(args.scopes),
            expires_days=args.expires_days,
        )
    )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        existing_tokens: dict[str, str] = {}
        if output_path.exists():
            try:
                prev_doc = json.loads(output_path.read_text(encoding="utf-8"))
                if isinstance(prev_doc, dict) and isinstance(prev_doc.get("tokens"), dict):
                    existing_tokens = {str(k): str(v) for k, v in prev_doc["tokens"].items()}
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
