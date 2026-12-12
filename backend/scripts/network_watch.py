"""Read-only Paddock public pipeline sampler. No credentials or account requests."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

ROOT = "https://paddock-api.vercel.app"
SOURCE = "muse-instagram-cloud"


def sample(client: httpx.Client, now: datetime) -> dict[str, Any]:
    alerts: list[str] = []
    result: dict[str, Any] = {
        "at": now.isoformat(),
        "scope": "public_api",
        "alerts": alerts,
        "producer_queue": None,
        "ios_online_readback": None,
    }

    def get(path: str, **params: Any) -> dict[str, Any]:
        value = client.get(path, params=params, follow_redirects=False).raise_for_status().json()
        if not isinstance(value, dict):
            raise ValueError
        return value

    try:
        ready = get("/health/ready")
        result.update(version=ready["version"], migration=ready["migration_head"])
        if ready["status"] != "ready" or ready["database"] != "ok":
            alerts.append("database_not_ready")
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        alerts.append("readiness_unavailable")
    try:
        health = get("/v1/scheduler/health")
        result.update(reported=health["status"], runs_24h=health["total_runs_24h"])
        if health["status"] != "healthy" or health.get("alerts"):
            alerts.append("scheduler_alert")
        if not health["total_runs_24h"]:
            alerts.append("no_runs_24h")
        sources = {}
        for row in health["sources"]:
            if not row["enabled"]:
                continue
            sid = row["source_id"]
            last = row["last_success_at"]
            age = (now - datetime.fromisoformat(last)).total_seconds() if last else None
            if age is None or not -300 <= age <= 2 * row["poll_interval_seconds"]:
                alerts.append("stale:" + sid)
            if row["health_status"] != "healthy" or row.get("consecutive_failures"):
                alerts.append("source_failure:" + sid)
            sources[sid] = {
                "last_success": last,
                "last_run": row["last_run_at"],
                "discovered_total": row["items_discovered_total"],
            }
        result["sources"] = sources
        if SOURCE not in sources:
            alerts.append("muse_not_enabled")
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        alerts.append("scheduler_unavailable")
    try:
        events: dict[str, Any] = {}
        result["events"] = events
        cursors: set[str] = set()
        params: dict[str, Any] = {"limit": 100}
        for _ in range(10):
            page = get("/v1/events", **params)
            for row in page["items"]:
                eid = str(UUID(row["id"]))
                if row["kind"] == "race_weekend":
                    continue
                if eid in events or row["revision"] < 1:
                    raise ValueError
                events[eid] = {
                    "revision": row["revision"],
                    "lifecycle": row["lifecycle"],
                    "booking": row["booking_status"],
                    "muse": any(s["source_id"] == SOURCE for s in row["sources"]),
                }
            cursor = page["next_cursor"]
            if cursor is None:
                break
            if not cursor or len(cursor) > 512 or cursor in cursors:
                raise ValueError
            cursors.add(cursor)
            params["cursor"] = cursor
        else:
            alerts.append("index_truncated")
        if not events:
            alerts.append("no_public_nonrace")
        muse = [k for k, event in events.items() if event["muse"]]
        if not muse:
            alerts.append("no_public_muse")
        for eid in muse[:3]:
            detail = get("/v1/events/" + eid)
            if (
                detail["id"] != eid
                or detail["revision"] != events[eid]["revision"]
                or detail["lifecycle"] != events[eid]["lifecycle"]
                or detail["booking_status"] != events[eid]["booking"]
                or not any(s["source_id"] == SOURCE for s in detail["sources"])
            ):
                alerts.append("detail_mismatch:" + eid)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        alerts.append("publication_unavailable")
    result["state"] = "degraded" if alerts else "public_checks_passed"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    with httpx.Client(base_url=ROOT, timeout=15, follow_redirects=False) as client:
        row = sample(client, datetime.now(UTC))
    if args.log.suffix != ".jsonl":
        parser.error("Supply a dedicated jsonl log outside Git")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, sort_keys=True) + "\n")
    print(json.dumps(row))
    return 2 if row["alerts"] else 0


if __name__ == "__main__":
    sys.exit(main())
