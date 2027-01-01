"""WP-5 Event lifecycle/booking separation, validation, and atomic notification emission."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection

from paddock_service.intelligence import (
    SHA256_RE,
    EventLifecycle,
    PaddockDomainError,
    booking_entry,
    format_rfc3339,
    require_aware_datetime,
    validate_https_url,
)
from paddock_service.models import EventNotificationModel, EventRevisionModel
from paddock_service.schemas import BookingStatus, ConflictEvidenceItem, NotificationType
from paddock_service.trial_wakeup import notification_inserted


@event.listens_for(EventNotificationModel, "before_insert")
def _serialize_notification_insert(
    _mapper: Any, connection: Connection, _row: EventNotificationModel
) -> None:
    # BIGSERIAL allocates on INSERT, not commit. A later writer must never become
    # visible first, or consumers of seq > cursor will miss a delayed commit.
    # Service writes lock/create the parent event first and flush notifications
    # last. Keep this lock after those row locks, before nextval, through commit.
    # The two-key namespace is disjoint from the single-key ingestion locks.
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(1346454596, 1)"))


event.listen(EventNotificationModel, "after_insert", notification_inserted)


@dataclass(frozen=True, slots=True)
class ExtendedRevisionFields:
    """Sprint 003 additive event revision fields validated alongside EventFacts."""

    booking_status: BookingStatus = BookingStatus.UNKNOWN
    drivers: tuple[str, ...] = ()
    official_announcement_url: str | None = None
    region: str | None = None
    venue: str | None = None
    conflict_evidence: tuple[dict[str, Any], ...] = ()


def normalize_drivers(raw_drivers: Sequence[str]) -> tuple[str, ...]:
    """Deduplicate driver names case-insensitively while preserving order."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_drivers:
        name = item.strip()
        if not name:
            continue
        if len(name) > 120:
            raise PaddockDomainError(
                "driver name must be <= 120 characters", code="bad_drivers"
            )
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(name)
    return tuple(cleaned)


def normalize_conflict_evidence(
    items: Sequence[ConflictEvidenceItem | dict[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """Validate and normalize conflict evidence dictionaries for JSONB persistence."""
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, ConflictEvidenceItem):
            raw_obs = (
                format_rfc3339(item.observed_at)
                if isinstance(item.observed_at, datetime)
                else str(item.observed_at)
            )
            entry = {
                "source_id": item.source_id.strip(),
                "field": item.field.strip(),
                "value": item.value,
                "source_url": item.source_url.strip(),
                "observed_at": raw_obs,
                "evidence_sha256": item.evidence_sha256.strip().lower(),
            }
        else:
            entry = {
                "source_id": str(item.get("source_id", "")).strip(),
                "field": str(item.get("field", "")).strip(),
                "value": item.get("value"),
                "source_url": str(item.get("source_url", "")).strip(),
                "observed_at": (
                    format_rfc3339(item["observed_at"])
                    if isinstance(item.get("observed_at"), datetime)
                    else str(item.get("observed_at", "")).strip()
                ),
                "evidence_sha256": str(item.get("evidence_sha256", "")).strip().lower(),
            }
        if not entry["source_id"] or not entry["field"]:
            raise PaddockDomainError(
                "conflict_evidence items require non-blank source_id and field",
                code="bad_conflict_evidence",
            )
        if not entry["source_url"].startswith("https://"):
            raise PaddockDomainError(
                "conflict_evidence source_url must use https://",
                code="bad_conflict_evidence",
            )
        if not SHA256_RE.fullmatch(entry["evidence_sha256"]):
            raise PaddockDomainError(
                "conflict_evidence evidence_sha256 must be 64-char hex",
                code="bad_conflict_evidence",
            )
        dedup_key = (entry["source_id"], entry["field"], entry["evidence_sha256"])
        if dedup_key not in seen:
            seen.add(dedup_key)
            out.append(entry)
    return tuple(out)


def validate_extended_fields(
    *,
    booking_status: BookingStatus,
    drivers: Sequence[str],
    official_announcement_url: str | None,
    region: str | None,
    venue: str | None,
    conflict_evidence: Sequence[ConflictEvidenceItem | dict[str, Any]],
) -> ExtendedRevisionFields:
    """Validate and normalize Sprint 003 extended revision attributes."""
    clean_url: str | None = None
    if official_announcement_url is not None:
        stripped = official_announcement_url.strip()
        if stripped:
            validate_https_url(stripped, field_name="official_announcement_url")
            clean_url = stripped

    clean_region: str | None = None
    if region is not None:
        stripped_region = region.strip()
        if stripped_region:
            if len(stripped_region) > 200:
                raise PaddockDomainError(
                    "region must be <= 200 characters", code="bad_region"
                )
            clean_region = stripped_region

    clean_venue: str | None = None
    if venue is not None:
        stripped_venue = venue.strip()
        if stripped_venue:
            if len(stripped_venue) > 300:
                raise PaddockDomainError("venue must be <= 300 characters", code="bad_venue")
            clean_venue = stripped_venue

    return ExtendedRevisionFields(
        booking_status=booking_status,
        drivers=normalize_drivers(drivers),
        official_announcement_url=clean_url,
        region=clean_region,
        venue=clean_venue,
        conflict_evidence=normalize_conflict_evidence(conflict_evidence),
    )


def merge_extended_fields(
    *,
    existing: EventRevisionModel,
    incoming: ExtendedRevisionFields,
    incoming_wins: bool,
    explicit_status: bool = False,
) -> ExtendedRevisionFields:
    """Merge Sprint 003 extended fields across revisions or cross-platform sources."""
    existing_booking = BookingStatus(existing.booking_status)
    if incoming_wins:
        next_booking = (
            incoming.booking_status
            if explicit_status or incoming.booking_status is not BookingStatus.UNKNOWN
            else existing_booking
        )
        next_official_url = (
            incoming.official_announcement_url or existing.official_announcement_url
        )
        next_region = incoming.region or existing.region
        next_venue = incoming.venue or existing.venue
    else:
        next_booking = (
            existing_booking
            if existing_booking is not BookingStatus.UNKNOWN
            else incoming.booking_status
        )
        next_official_url = (
            existing.official_announcement_url or incoming.official_announcement_url
        )
        next_region = existing.region or incoming.region
        next_venue = existing.venue or incoming.venue

    merged_drivers = normalize_drivers([*(existing.drivers or []), *incoming.drivers])
    merged_evidence = normalize_conflict_evidence(
        [*(existing.conflict_evidence or []), *incoming.conflict_evidence]
    )

    return ExtendedRevisionFields(
        booking_status=next_booking,
        drivers=merged_drivers,
        official_announcement_url=next_official_url,
        region=next_region,
        venue=next_venue,
        conflict_evidence=merged_evidence,
    )


def extended_fields_changed(
    existing: EventRevisionModel, merged: ExtendedRevisionFields
) -> bool:
    """Return True if any Sprint 003 additive column changed relative to current revision."""
    return (
        existing.booking_status != merged.booking_status.value
        or list(existing.drivers or []) != list(merged.drivers)
        or existing.official_announcement_url != merged.official_announcement_url
        or existing.region != merged.region
        or existing.venue != merged.venue
        or list(existing.conflict_evidence or []) != list(merged.conflict_evidence)
    )


def build_notifications_for_revision(
    *,
    event_id: uuid.UUID,
    revision: int,
    new_rev: EventRevisionModel,
    prev_rev: EventRevisionModel | None,
    created_at: datetime,
    source_id: str,
) -> list[EventNotificationModel]:
    """Compute atomic event_notification rows for creation or revision transitions."""
    require_aware_datetime(created_at, "created_at")

    new_lc = EventLifecycle(new_rev.lifecycle)
    new_bk = BookingStatus(new_rev.booking_status)
    prev_lc = EventLifecycle(prev_rev.lifecycle) if prev_rev is not None else None
    prev_bk = BookingStatus(prev_rev.booking_status) if prev_rev is not None else None

    emitted: list[tuple[NotificationType, str]] = []
    if prev_rev is None:
        summary = f"Created {new_rev.title} ({new_lc.value}, booking={new_bk.value})"
        emitted.append((NotificationType.EVENT_CREATED, summary))
    else:
        assert prev_lc is not None and prev_bk is not None
        # 1. Lifecycle state transitions
        if new_lc is not prev_lc:
            if new_lc is EventLifecycle.POSTPONED:
                emitted.append(
                    (NotificationType.EVENT_POSTPONED, f"{new_rev.title} postponed")
                )
            elif new_lc is EventLifecycle.CANCELLED:
                emitted.append(
                    (NotificationType.EVENT_CANCELLED, f"{new_rev.title} cancelled")
                )
            elif new_lc is EventLifecycle.COMPLETED:
                emitted.append(
                    (NotificationType.EVENT_COMPLETED, f"{new_rev.title} completed")
                )
            elif prev_lc is EventLifecycle.POSTPONED and new_lc is EventLifecycle.SCHEDULED:
                emitted.append(
                    (
                        NotificationType.SCHEDULE_REVISED,
                        f"{new_rev.title} rescheduled to confirmed dates",
                    )
                )

        # 2. Independent booking status transitions
        usable = booking_entry(
            new_rev.lifecycle, new_bk, new_rev.booking_url, new_rev.official_announcement_url
        )
        prior = booking_entry(
            prev_rev.lifecycle, prev_bk, prev_rev.booking_url, prev_rev.official_announcement_url
        )
        if new_bk is not prev_bk or (usable and not prior):
            if new_bk is BookingStatus.OPEN and usable:
                emitted.append(
                    (
                        NotificationType.BOOKING_OPENED,
                        f"Booking opened for {new_rev.title}",
                    )
                )
            elif new_bk is BookingStatus.SOLD_OUT:
                emitted.append(
                    (
                        NotificationType.BOOKING_SOLD_OUT,
                        f"Booking sold out for {new_rev.title}",
                    )
                )
            elif new_bk is BookingStatus.REOPENED and usable:
                emitted.append(
                    (
                        NotificationType.BOOKING_REOPENED,
                        f"Booking reopened for {new_rev.title}",
                    )
                )

        # 3. Schedule/venue/metadata revision check
        schedule_shifted = (
            prev_rev.start_date != new_rev.start_date
            or prev_rev.end_date != new_rev.end_date
            or prev_rev.starts_at != new_rev.starts_at
            or prev_rev.ends_at != new_rev.ends_at
            or prev_rev.booking_at != new_rev.booking_at
            or prev_rev.location != new_rev.location
            or prev_rev.venue != new_rev.venue
            or prev_rev.region != new_rev.region
        )
        already_types = {t for t, _ in emitted}
        if (
            (schedule_shifted or not emitted)
            and NotificationType.SCHEDULE_REVISED not in already_types
        ):
            emitted.append(
                (
                    NotificationType.SCHEDULE_REVISED,
                    f"Updated schedule/details for {new_rev.title} (rev {revision})",
                )
            )

    base_payload: dict[str, Any] = {
        "title": new_rev.title,
        "organizer": new_rev.organizer,
        "team": new_rev.team,
        "activity_category": new_rev.activity_category,
        "region": new_rev.region,
        "venue": new_rev.venue,
        "location": new_rev.location,
        "booking_url": None,  # A notification is an invalidation, never a ticket.
        "source_id": source_id,
    }
    return [
        EventNotificationModel(
            notification_id=uuid.uuid4(),
            event_id=event_id,
            revision=revision,
            notification_type=notif_type.value,
            previous_lifecycle=prev_lc.value if prev_lc else None,
            new_lifecycle=new_lc.value,
            previous_booking_status=prev_bk.value if prev_bk else None,
            new_booking_status=new_bk.value,
            summary=summary,
            payload=base_payload,
            created_at=created_at,
        )
        for notif_type, summary in emitted
    ]
