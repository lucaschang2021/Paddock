"""Read-only public verification. No producer token, no synthetic writes."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx


class PublicationError(ValueError):
    """A reachable service did not supply evidence of publication."""


def validate_permalink(value: str) -> None:
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or url.netloc.lower() not in {"www.instagram.com", "instagram.com"}
        or not re.fullmatch(r"/(?:p|reel|tv)/[A-Za-z0-9_-]+/?", url.path)
        or url.query or url.fragment or any(c.isspace() for c in value)
    ):
        raise PublicationError("Supply the original HTTPS Instagram post URL without tracking")


def check_publication(
    client: httpx.Client,
    *,
    event_id: UUID,
    source_url: str,
    source_id: str = "muse-instagram-cloud",
    now: datetime | None = None,
) -> dict[str, Any]:
    def read(path: str, **params: str) -> dict[str, Any]:
        result = client.get(path, params=params, follow_redirects=False).raise_for_status().json()
        if not isinstance(result, dict):
            raise PublicationError("Unexpected JSON shape")
        return result

    if read("/health/ready").get("status") != "ready":
        raise PublicationError("Backend not ready")
    health = read("/v1/scheduler/health")
    state = next((x for x in health["sources"] if x["source_id"] == source_id), None)
    if not state or not state["enabled"] or not state["last_success_at"]:
        raise PublicationError("Missing source, disabled source or no successful run")
    age = (now or datetime.now(UTC)) - datetime.fromisoformat(state["last_success_at"])
    if state["health_status"] != "healthy" or not (
        -300 <= age.total_seconds() <= 2 * int(state["poll_interval_seconds"])
    ):
        raise PublicationError(f"Stale or unhealthy, last success {state['last_success_at']}")

    seen: set[str] = set()
    params = {"limit": "100"}
    for _ in range(100):
        page = read("/v1/events", **params)
        match = next((x for x in page["items"] if x["id"] == str(event_id)), None)
        if match:
            break
        cursor = page["next_cursor"]
        if cursor is None:
            raise PublicationError("Receipt UUID absent from the public index")
        if not isinstance(cursor, str) or not cursor or len(cursor) > 512 or cursor in seen:
            raise PublicationError("Invalid or repeated cursor")
        seen.add(cursor)
        params["cursor"] = cursor
    else:
        raise PublicationError("Index exceeded the verification page budget")

    detail = read(f"/v1/events/{event_id}")
    for row in (match, detail):
        if (
            row["id"] != str(event_id)
            or row["kind"] == "race_weekend"
            or not row["title"].strip()
            or row["revision"] < 1
        ):
            raise PublicationError("Invalid public non-race event")
        if not any(
            x["source_id"] == source_id and x["source_url"] == source_url for x in row["sources"]
        ):
            raise PublicationError("Producer attribution or permalink does not match")
    for key in ("revision", "lifecycle", "booking_status", "title", "start_date", "time_zone"):
        if detail[key] != match[key]:
            raise PublicationError(f"Index/detail differ at {key}, retry after the update")
    return {
        "event_id": str(event_id),
        "revision": detail["revision"],
        "source_id": source_id,
        "page": len(seen) + 1,
        "last_success_at": state["last_success_at"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-id", required=True, type=UUID, help="Applied receipt event_id")
    parser.add_argument("--source-url", required=True, help="Original Instagram permalink")
    args = parser.parse_args()
    try:
        validate_permalink(args.source_url)
        with httpx.Client(base_url="https://paddock-api.vercel.app", timeout=15) as client:
            result = check_publication(client, event_id=args.event_id, source_url=args.source_url)
        print(json.dumps(result))
        return 0
    except PublicationError as exc:
        print(str(exc), file=sys.stderr)
    except (httpx.HTTPError, TypeError, ValueError, KeyError, AttributeError) as exc:
        print(f"Public verification failed ({type(exc).__name__})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
