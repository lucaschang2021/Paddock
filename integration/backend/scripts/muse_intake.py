"""Bind a trusted review to a separately delivered, minimal Muse public record.

Neither an envelope nor its hash alone can authorize publication. Keep the
review, signing key and source-scoped producer token outside the listener.
"""

import hashlib
import hmac
import json
import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from paddock_service.schemas import BookingStatus
from scripts import muse_relay as relay
from scripts.review_muse import Decision, issue


class PublicFacts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    title: str = Field(min_length=1, max_length=300)
    venue: str = Field(min_length=1)
    city: str = Field(min_length=1)
    country: str = Field(min_length=1)
    timezone: str
    first_day: date
    last_day: date
    # Date-only exhibits omit both fields. A reviewed timed session must
    # retain its offset and pass the venue date checks in prepare().
    start_datetime: str | None = None
    end_datetime: str | None = None
    observed_at: str
    announcement: str
    booking_status: BookingStatus
    booking_url: str | None


class Approval(BaseModel):
    """Only the independent reviewer may supply this input or assign an event ID."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    event_id: str = Field(pattern=r"^evt-[A-Za-z0-9_-]{1,72}$")
    event_type: str
    account: str
    organizer: str
    lifecycle: Literal["scheduled", "postponed", "cancelled", "completed"]
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    facts: PublicFacts
    admission_note: str | None = Field(default=None, min_length=1, max_length=180)


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def admit(blob: bytes, approval: Approval, key: bytes) -> tuple[relay.Json, relay.Json]:
    if len(blob) > 4096 or not hmac.compare_digest(
        hashlib.sha256(blob).hexdigest(), approval.sha256
    ):
        raise ValueError("receipt digest mismatch")
    payload = json.loads(blob.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(payload, dict) or not isinstance(payload.get("delivery_id"), str):
        raise ValueError("missing delivery identifier")
    if uuid.UUID(payload.pop("delivery_id")).version != 4:
        raise ValueError("invalid delivery identifier")
    if payload != approval.facts.model_dump(mode="json", exclude_unset=True):
        raise ValueError("unreviewed evidence")
    # The delivery ID never enters the event identity or the idempotency key.
    event = PublicFacts.model_validate(payload)
    if event.booking_status in {BookingStatus.OPEN, BookingStatus.REOPENED, BookingStatus.WAITLIST}:
        if not event.booking_url:
            raise ValueError("missing verified booking entry")
    elif event.booking_url is not None:
        raise ValueError("unexpected booking entry")
    raw: relay.Json = dict(
        event_id=approval.event_id,
        event_name=event.title,
        event_type=approval.event_type,
        source_platform="official",
        source_account=approval.account,
        organizer=approval.organizer,
        country=event.country,
        city=event.city,
        venue=event.venue,
        start_datetime=event.start_datetime,
        end_datetime=event.end_datetime,
        timezone=event.timezone,
        drivers=[],
        booking_status=event.booking_status.value,
        booking_url=event.booking_url,
        confidence="high",
        verification_status="verified",
        event_status=approval.lifecycle,
        first_seen_at=event.observed_at,
        last_checked_at=event.observed_at,
        post_url=event.announcement,
        post_published_at=None,
    )
    raw["content_hash"], raw["idempotency_key"] = relay.identity(raw)
    decision = Decision(
        event_id=approval.event_id,
        post_url=approval.facts.announcement,
        announcement=approval.facts.announcement,
        first_day=approval.facts.first_day,
        last_day=approval.facts.last_day,
        time_scope="whole_event",
        verified_booking_url=approval.facts.booking_url,
        availability=approval.facts.booking_status,
        admission_note=approval.admission_note,
        lifecycle=approval.lifecycle,
        fingerprint=relay.digest(raw),
    )
    return raw, issue(raw, decision, key)
