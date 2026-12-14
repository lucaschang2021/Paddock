"""Independent workstation. Issue a single reviewed observation, never a general signing grant."""

import argparse
import hmac
import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field

from paddock_service.intelligence import validate_https_url
from paddock_service.schemas import BookingStatus, ObservationIn
from scripts.muse_relay import Json, digest, parse, source_for
from scripts.prepare_muse_replay import Review, Snapshot, prepare, read

SOCIAL_DOMAINS = (
    "instagram.com", "xiaohongshu.com", "xhslink.com", "douyin.com", "threads.net", "threads.com",
)


class Decision(Review):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    lifecycle: Literal["scheduled", "completed", "cancelled", "postponed"]
    verified_booking_url: str | None = None
    availability: BookingStatus = BookingStatus.UNKNOWN
    admission_note: str | None = Field(default=None, min_length=1, max_length=180)


def issue(raw: Json, review: Decision, key: bytes) -> Json:
    event = parse(raw)
    fingerprint = digest(event)
    if len(key) < 32 or review.fingerprint != fingerprint:
        raise ValueError("stale review or missing key")
    canonical = {
        k: v
        for k, v in event.items()
        if k not in {"content_hash", "idempotency_key", "event_status"}
    }
    snapshot = Snapshot.model_validate(canonical)
    reviewed = prepare(snapshot, review)
    if not reviewed or (event.get("event_status") or "scheduled") != review.lifecycle:
        raise ValueError("requires manual reconciliation")
    for url in (review.announcement, review.verified_booking_url):
        if url:
            validate_https_url(url)
            host = (urlsplit(url).hostname or "").lower()
            if (
                urlsplit(url).query
                or urlsplit(url).fragment
                or "." not in host
                or re.fullmatch(r"[.0-9]+", host)
                or host.endswith((".local", ".internal", "."))
                or any(host == domain or host.endswith("." + domain) for domain in SOCIAL_DOMAINS)
            ):
                raise ValueError("require independent, public, clean URLs")
    facts = reviewed["facts"]
    facts["lifecycle"] = review.lifecycle
    if review.admission_note:
        if "://" in review.admission_note or not review.admission_note.strip():
            raise ValueError("admission notes must be plain text")
        facts["booking_channel"] = review.admission_note
    if review.availability != BookingStatus.UNKNOWN:
        if review.availability.value != snapshot.booking_status or review.booking_status not in (
            "unknown",
            review.availability.value,
        ):
            raise ValueError("conflicting availability")
        facts["booking_status"] = review.availability.value
    actionable = facts["booking_status"] in ("open", "reopened", "waitlist")
    if actionable and review.lifecycle != "scheduled":
        raise ValueError("inactive event cannot take bookings")
    if review.verified_booking_url:
        if not actionable:
            raise ValueError("do not publish a link for inactive bookings")
        if snapshot.booking_url != review.verified_booking_url:
            raise ValueError("link mismatch")
        facts["booking_url"] = review.verified_booking_url
    if actionable and not facts.get("booking_url"):
        raise ValueError("missing verified booking entry")
    body = {
        "source_id": source_for(event),
        "external_key": event["event_id"],
        "observed_at": reviewed["observed_at"],
        "source_url": reviewed["permalink"],
        "facts": facts,
        "body_sha256": fingerprint,
        "extractor_version": "muse-reviewed-v2",
    }
    ObservationIn.model_validate(body)
    proof = hmac.digest(key, b"paddock:review:v1:" + digest(body).encode(), "sha256").hex()
    return {"fingerprint": fingerprint, "body": body, "proof": proof}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--decision", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ticket = issue(
            json.loads(read(args.record)),
            Decision.model_validate_json(read(args.decision)),
            os.environ["PADDOCK_MUSE_REVIEW_KEY"].encode(),
        )
        path = args.output.resolve()
        if any((p / ".git").exists() for p in path.parents):
            raise ValueError("store outside Git")
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(ticket, stream)
        print("Prepared one reviewed revision")
        return 0
    except (KeyError, ValueError, OSError, TypeError) as exc:
        print(f"Review blocked ({type(exc).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
