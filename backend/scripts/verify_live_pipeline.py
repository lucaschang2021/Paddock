"""Live pipeline & production acceptance verifier for Paddock Event Radar v2.0.

Zero-theater smoke, contract, and staging fault-injection verifier:
- `--probe-prod`: STRICTLY READ-ONLY GET audit against a live URL (default:
  https://paddock-api.vercel.app). Refuses to pass when `/v1/events` is empty or
  `/v1/scheduler/health` is stale/degraded/idle.
- Validates every returned EventWire against iOS 26 `WireEvent` decoding invariants
  (RFC3339 timestamps, lifecycle/kind enums, HTTPS source URLs, date order, and
  `/v1/events/changes` + ETag `304 Not Modified` round-trip).
- Optional `--fault-injection --confirm-staging` exercises idempotency replay,
  409 conflict, 401 auth rejection, and 422 payload validation on a non-prod
  staging target (strictly forbidden when `--probe-prod` is set).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

DEFAULT_PROD_URL = "https://paddock-api.vercel.app"
ALLOWED_LIFECYCLES = frozenset({"scheduled", "postponed", "cancelled", "completed"})
ALLOWED_KINDS = frozenset({"race_weekend", "popup", "merch_drop", "watch_party", "other"})
ALLOWED_BOOKING_STATUSES = frozenset(
    {"unknown", "announced", "open", "waitlist", "sold_out", "reopened", "closed"}
)
PROHIBITED_LIVE_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(slots=True)
class CheckResult:
    name: str
    passed: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class VerificationReport:
    target_url: str
    mode: str
    checked_at: str
    all_passed: bool
    checks: list[CheckResult]
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_url": self.target_url,
            "mode": self.mode,
            "checked_at": self.checked_at,
            "all_passed": self.all_passed,
            "summary": self.summary,
            "checks": [asdict(c) for c in self.checks],
        }


def _parse_iso_datetime(raw: str) -> datetime:
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone offset: {raw!r}")
    return dt


def _is_valid_https_url(raw: str) -> bool:
    parsed = urlsplit(raw.strip())
    return parsed.scheme.lower() == "https" and bool(parsed.hostname)


def validate_ios_wire_event(item: dict[str, Any]) -> list[str]:
    """Check canonical EventWire fields for strict iOS WireEvent compatibility."""
    errors: list[str] = []
    raw_id = item.get("id")
    try:
        uuid.UUID(str(raw_id))
    except (ValueError, TypeError):
        errors.append(f"invalid id: {raw_id!r}")

    rev = item.get("revision")
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 1:
        errors.append(f"invalid revision: {rev!r}")

    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("missing or blank title")

    kind = item.get("kind")
    if kind not in ALLOWED_KINDS:
        errors.append(f"unsupported kind: {kind!r}")

    lifecycle = item.get("lifecycle")
    if lifecycle not in ALLOWED_LIFECYCLES:
        errors.append(f"unsupported lifecycle: {lifecycle!r}")

    booking_status = item.get("booking_status")
    if booking_status is not None and booking_status not in ALLOWED_BOOKING_STATUSES:
        errors.append(f"unsupported booking_status: {booking_status!r}")

    start_d: date | None = None
    end_d: date | None = None
    if item.get("start_date") is not None:
        try:
            start_d = date.fromisoformat(str(item["start_date"]))
        except ValueError:
            errors.append(f"invalid start_date: {item['start_date']!r}")
    if item.get("end_date") is not None:
        try:
            end_d = date.fromisoformat(str(item["end_date"]))
        except ValueError:
            errors.append(f"invalid end_date: {item['end_date']!r}")
    if end_d is not None and start_d is None:
        errors.append("end_date present without start_date")
    if start_d is not None and end_d is not None and end_d < start_d:
        errors.append(f"end_date {end_d} < start_date {start_d}")

    starts_dt: datetime | None = None
    ends_dt: datetime | None = None
    for ts_field in ("starts_at", "ends_at", "booking_at", "announced_at", "last_verified_at"):
        val = item.get(ts_field)
        if val is None:
            continue
        try:
            parsed = _parse_iso_datetime(str(val))
            if ts_field == "starts_at":
                starts_dt = parsed
            elif ts_field == "ends_at":
                ends_dt = parsed
        except ValueError as exc:
            errors.append(f"bad {ts_field}: {exc}")

    if ends_dt is not None and starts_dt is None:
        errors.append("ends_at present without starts_at")
    if starts_dt is not None and ends_dt is not None and ends_dt < starts_dt:
        errors.append("ends_at precedes starts_at")

    for url_field in ("booking_url", "poster_url", "official_announcement_url"):
        val = item.get(url_field)
        if val is not None and val != "" and not _is_valid_https_url(str(val)):
            errors.append(f"non-https {url_field}: {val!r}")

    sources = item.get("sources")
    if not isinstance(sources, list):
        errors.append("sources is not a list")
    else:
        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                errors.append(f"sources[{idx}] not object")
                continue
            if not isinstance(src.get("source_id"), str) or not src["source_id"].strip():
                errors.append(f"sources[{idx}] missing source_id")
            src_url = src.get("source_url")
            if not isinstance(src_url, str) or not _is_valid_https_url(src_url):
                errors.append(f"sources[{idx}] invalid source_url: {src_url!r}")
            obs_at = src.get("observed_at")
            if not isinstance(obs_at, str):
                errors.append(f"sources[{idx}] missing observed_at")
            else:
                try:
                    _parse_iso_datetime(obs_at)
                except ValueError as exc:
                    errors.append(f"sources[{idx}] bad observed_at: {exc}")

    return errors


def _validate_base_url(base_url: str, *, allow_http_loopback: bool = True) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host:
        return cleaned
    if allow_http_loopback and parsed.scheme == "http" and host in PROHIBITED_LIVE_HOSTS:
        return cleaned
    raise ValueError(f"Base URL must use https:// (got {base_url!r})")


def run_readonly_probe(
    client: httpx.Client,
    base_url: str,
    *,
    min_events: int = 1,
    require_fresh_scheduler: bool = True,
    max_stale_multiplier: float = 2.0,
) -> VerificationReport:
    """Execute strict read-only verification of health, scheduler freshness, events, and sync."""
    checks: list[CheckResult] = []
    now_utc = datetime.now(UTC)

    # 1. /health/live & /health/ready
    live_resp = client.get(f"{base_url}/health/live")
    ready_resp = client.get(f"{base_url}/health/ready")
    ready_json: dict[str, Any] = {}
    try:
        ready_json = ready_resp.json()
    except ValueError:
        pass
    health_ok = (
        live_resp.status_code == 200
        and ready_resp.status_code == 200
        and ready_json.get("status") == "ready"
        and ready_json.get("database") == "ok"
    )
    checks.append(
        CheckResult(
            name="health_live_ready",
            passed=health_ok,
            detail=(
                f"live={live_resp.status_code}, ready={ready_resp.status_code}, "
                f"db={ready_json.get('database')}, head={ready_json.get('migration_head')}"
            ),
            data={
                "version": ready_json.get("version"),
                "migration_head": ready_json.get("migration_head"),
                "review_policy": ready_resp.headers.get("X-Paddock-Review-Policy"),
            },
        )
    )

    # 2. /v1/scheduler/health (anti-greenwashing freshness check)
    sched_resp = client.get(f"{base_url}/v1/scheduler/health")
    sched_json: dict[str, Any] = {}
    if sched_resp.status_code == 200:
        try:
            sched_json = sched_resp.json()
        except ValueError:
            sched_json = {}

    enabled_sources = int(sched_json.get("enabled_sources") or 0)
    total_runs_24h = int(sched_json.get("total_runs_24h") or 0)
    sched_status = str(sched_json.get("status") or "unknown")
    overdue_sources: list[str] = []
    unhealthy_sources: list[str] = []
    for src in sched_json.get("sources") or []:
        if not isinstance(src, dict) or not src.get("enabled"):
            continue
        sid = str(src.get("source_id") or "unknown")
        h_status = str(src.get("health_status") or "unknown")
        if h_status != "healthy":
            unhealthy_sources.append(f"{sid}:{h_status}")
        interval = int(src.get("poll_interval_seconds") or 3600)
        last_success_raw = src.get("last_success_at")
        if not last_success_raw:
            overdue_sources.append(f"{sid}:never_succeeded")
        else:
            try:
                age_sec = (now_utc - _parse_iso_datetime(str(last_success_raw))).total_seconds()
                if age_sec > interval * max_stale_multiplier:
                    overdue_sources.append(f"{sid}:age={int(age_sec)}s>max={int(interval * 2)}s")
            except ValueError:
                overdue_sources.append(f"{sid}:bad_last_success_at")

    sched_fresh = (
        sched_resp.status_code == 200
        and enabled_sources >= 1
        and total_runs_24h >= 1
        and sched_status == "healthy"
        and not unhealthy_sources
        and not overdue_sources
    )
    checks.append(
        CheckResult(
            name="scheduler_freshness",
            passed=sched_fresh if require_fresh_scheduler else sched_resp.status_code == 200,
            detail=(
                f"status={sched_status}, enabled={enabled_sources}, runs_24h={total_runs_24h}, "
                f"unhealthy={unhealthy_sources}, overdue={overdue_sources}"
            ),
            data={
                "status": sched_status,
                "total_sources": sched_json.get("total_sources"),
                "enabled_sources": enabled_sources,
                "healthy_sources": sched_json.get("healthy_sources"),
                "total_runs_24h": total_runs_24h,
                "overdue_sources": overdue_sources,
                "unhealthy_sources": unhealthy_sources,
                "alerts": sched_json.get("alerts") or [],
            },
        )
    )

    # 3. /v1/events + iOS WireEvent compatibility + ETag 304 round-trip
    events_resp = client.get(f"{base_url}/v1/events", params={"limit": 100})
    items: list[dict[str, Any]] = []
    events_etag = events_resp.headers.get("ETag")
    if events_resp.status_code == 200:
        try:
            body = events_resp.json()
            raw_items = body.get("items")
            if isinstance(raw_items, list):
                items = [i for i in raw_items if isinstance(i, dict)]
        except ValueError:
            items = []

    decode_failures: list[dict[str, Any]] = []
    sample_event_ids: list[str] = []
    for item in items:
        errs = validate_ios_wire_event(item)
        if errs:
            decode_failures.append({"id": item.get("id"), "errors": errs})
        elif len(sample_event_ids) < 5:
            sample_event_ids.append(str(item.get("id")))

    events_ok = (
        events_resp.status_code == 200
        and len(items) >= min_events
        and not decode_failures
    )
    checks.append(
        CheckResult(
            name="events_nonempty_and_ios_compatible",
            passed=events_ok,
            detail=(
                f"http={events_resp.status_code}, count={len(items)} (min={min_events}), "
                f"decode_failures={len(decode_failures)}"
            ),
            data={
                "event_count": len(items),
                "sample_event_ids": sample_event_ids,
                "decode_failures": decode_failures[:10],
            },
        )
    )

    etag_ok = False
    etag_status: int | None = None
    if events_etag:
        cond_resp = client.get(
            f"{base_url}/v1/events",
            params={"limit": 100},
            headers={"If-None-Match": events_etag},
        )
        etag_status = cond_resp.status_code
        etag_ok = cond_resp.status_code == 304
    checks.append(
        CheckResult(
            name="events_etag_304",
            passed=etag_ok,
            detail=f"etag={events_etag!r}, conditional_status={etag_status}",
            data={"etag": events_etag, "conditional_status": etag_status},
        )
    )

    # 4. /v1/events/changes?since_seq=0 + /v1/sources
    changes_resp = client.get(f"{base_url}/v1/events/changes", params={"since_seq": 0, "limit": 50})
    changes_json: dict[str, Any] = {}
    if changes_resp.status_code == 200:
        try:
            changes_json = changes_resp.json()
        except ValueError:
            changes_json = {}
    changes_ok = (
        changes_resp.status_code == 200
        and isinstance(changes_json.get("items"), list)
        and isinstance(changes_json.get("next_seq"), int)
    )
    checks.append(
        CheckResult(
            name="events_changes_feed",
            passed=changes_ok,
            detail=(
                f"http={changes_resp.status_code}, items={len(changes_json.get('items') or [])}, "
                f"next_seq={changes_json.get('next_seq')}"
            ),
            data={"next_seq": changes_json.get("next_seq")},
        )
    )

    sources_resp = client.get(f"{base_url}/v1/sources")
    sources_json: dict[str, Any] = {}
    if sources_resp.status_code == 200:
        try:
            sources_json = sources_resp.json()
        except ValueError:
            sources_json = {}
    source_rows = sources_json.get("items") if isinstance(sources_json.get("items"), list) else []
    registered_ids = [
        str(s.get("source_id"))
        for s in source_rows
        if isinstance(s, dict) and s.get("source_id")
    ]
    checks.append(
        CheckResult(
            name="registered_sources",
            passed=sources_resp.status_code == 200 and len(registered_ids) >= 1,
            detail=f"http={sources_resp.status_code}, count={len(registered_ids)}",
            data={"source_ids": registered_ids[:25]},
        )
    )

    all_passed = all(c.passed for c in checks)
    return VerificationReport(
        target_url=base_url,
        mode="readonly_probe",
        checked_at=now_utc.isoformat().replace("+00:00", "Z"),
        all_passed=all_passed,
        checks=checks,
        summary={
            "event_count": len(items),
            "enabled_sources": enabled_sources,
            "total_runs_24h": total_runs_24h,
            "scheduler_status": sched_status,
            "migration_head": ready_json.get("migration_head"),
        },
    )


def run_staging_fault_injection(
    client: httpx.Client,
    base_url: str,
    *,
    producer_token: str,
    source_id: str,
) -> list[CheckResult]:
    """Run non-destructive staging fault-injection checks against an isolated staging API."""
    results: list[CheckResult] = []
    now_iso = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    idem_key = f"v2-verify-{uuid.uuid4().hex[:16]}"
    ext_key = f"v2-verify-ext-{uuid.uuid4().hex[:12]}"
    sample_body: dict[str, Any] = {
        "source_id": source_id,
        "external_key": ext_key,
        "source_url": "https://www.formula1.com/en/latest",
        "observed_at": now_iso,
        "body_sha256": "a" * 64,
        "extractor_version": "verify-live-v2",
        "facts": {
            "kind": "popup",
            "activity_category": "popup_store",
            "title": "Staging Verification Probe Event",
            "organizer": "Formula 1",
            "location": "London, UK",
            "time_zone": "Europe/London",
            "lifecycle": "scheduled",
            "booking_status": "unknown",
        },
    }

    # 1. Invalid token -> 401
    bad_auth = client.post(
        f"{base_url}/v1/observations",
        json=sample_body,
        headers={
            "Authorization": "Bearer invalid-token-probe",
            "Idempotency-Key": f"{idem_key}-401",
        },
    )
    results.append(
        CheckResult(
            name="fault_invalid_token_401",
            passed=bad_auth.status_code == 401,
            detail=f"expected 401, got {bad_auth.status_code}",
        )
    )

    # 2. Malformed payload (non-https URL) -> 422
    bad_payload = dict(sample_body)
    bad_payload["source_url"] = "http://insecure.example.com/event"
    bad_obs = client.post(
        f"{base_url}/v1/observations",
        json=bad_payload,
        headers={
            "Authorization": f"Bearer {producer_token}",
            "Idempotency-Key": f"{idem_key}-422",
        },
    )
    results.append(
        CheckResult(
            name="fault_insecure_url_422",
            passed=bad_obs.status_code == 422,
            detail=f"expected 422, got {bad_obs.status_code}",
        )
    )

    # 3. Idempotent replay (202 == 202 same observation_id) + mutated body conflict (409)
    first = client.post(
        f"{base_url}/v1/observations",
        json=sample_body,
        headers={"Authorization": f"Bearer {producer_token}", "Idempotency-Key": idem_key},
    )
    replay = client.post(
        f"{base_url}/v1/observations",
        json=sample_body,
        headers={"Authorization": f"Bearer {producer_token}", "Idempotency-Key": idem_key},
    )
    mutated = dict(sample_body)
    mutated["body_sha256"] = "b" * 64
    conflict = client.post(
        f"{base_url}/v1/observations",
        json=mutated,
        headers={"Authorization": f"Bearer {producer_token}", "Idempotency-Key": idem_key},
    )
    first_oid = first.json().get("observation_id") if first.status_code == 202 else None
    replay_oid = replay.json().get("observation_id") if replay.status_code == 202 else None
    results.append(
        CheckResult(
            name="fault_idempotency_and_409_conflict",
            passed=(
                first.status_code == 202
                and replay.status_code == 202
                and first_oid is not None
                and first_oid == replay_oid
                and conflict.status_code == 409
            ),
            detail=(
                f"first={first.status_code}, replay={replay.status_code} "
                f"(same_oid={first_oid == replay_oid}), conflict={conflict.status_code}"
            ),
        )
    )
    return results


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("PADDOCK_API_BASE_URL", DEFAULT_PROD_URL),
        help=f"Target Paddock API URL (default: {DEFAULT_PROD_URL})",
    )
    parser.add_argument(
        "--probe-prod",
        action="store_true",
        help="Strict read-only GET audit mode (forbids writes; fails on empty events/stale runs).",
    )
    parser.add_argument(
        "--min-events",
        type=int,
        default=1,
        help="Minimum published events required to pass (default: 1).",
    )
    parser.add_argument(
        "--allow-stale-scheduler",
        action="store_true",
        help="Do not fail solely on stale/0-run scheduler health (not recommended for release).",
    )
    parser.add_argument(
        "--fault-injection",
        action="store_true",
        help="Run write-path fault injection against an isolated staging instance.",
    )
    parser.add_argument(
        "--confirm-staging",
        action="store_true",
        help="Required confirmation flag to permit --fault-injection writes.",
    )
    parser.add_argument(
        "--token-env",
        default="PADDOCK_PRODUCER_TOKEN",
        help="Environment variable holding producer Bearer token for --fault-injection.",
    )
    parser.add_argument(
        "--source-id",
        default="f1-official-rss",
        help="Source ID used during staging --fault-injection.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        help="HTTP request timeout in seconds (default: 20.0).",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write structured verification report JSON.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        base_url = _validate_base_url(args.base_url, allow_http_loopback=not args.probe_prod)
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    if args.probe_prod and args.fault_injection:
        print(
            json.dumps(
                {"error": "--probe-prod is strictly read-only; cannot run --fault-injection"}
            ),
            file=sys.stderr,
        )
        return 1

    if args.fault_injection and not args.confirm_staging:
        print(
            json.dumps({"error": "--fault-injection requires --confirm-staging"}),
            file=sys.stderr,
        )
        return 1

    try:
        with httpx.Client(timeout=args.timeout, follow_redirects=False) as client:
            report = run_readonly_probe(
                client,
                base_url,
                min_events=args.min_events,
                require_fresh_scheduler=not args.allow_stale_scheduler,
            )
            if args.fault_injection:
                token = os.environ.get(args.token_env, "").strip()
                if not token:
                    print(
                        json.dumps({"error": f"Missing env var {args.token_env}"}),
                        file=sys.stderr,
                    )
                    return 1
                report.mode = "staging_probe_and_fault_injection"
                report.checks.extend(
                    run_staging_fault_injection(
                        client,
                        base_url,
                        producer_token=token,
                        source_id=args.source_id,
                    )
                )
                report.all_passed = all(c.passed for c in report.checks)
    except httpx.HTTPError as exc:
        print(json.dumps({"error": f"HTTP transport failure: {exc}"}), file=sys.stderr)
        return 1

    payload_text = json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(payload_text + "\n", encoding="utf-8")
    print(payload_text)
    return 0 if report.all_passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
