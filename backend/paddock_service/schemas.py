"""Pydantic v2 wire schemas matching contracts/openapi-paddock-v1.2.yaml (superset of v1.1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from paddock_service.intelligence import (
    ActivityCategory,
    EventKind,
    EventLifecycle,
    ResolutionState,
    TeamLivery,
)


class BookingStatus(StrEnum):
    """Independent ticket/reservation availability state (strictly separated from lifecycle)."""

    UNKNOWN = "unknown"
    ANNOUNCED = "announced"
    OPEN = "open"
    WAITLIST = "waitlist"
    SOLD_OUT = "sold_out"
    REOPENED = "reopened"
    CLOSED = "closed"


class NotificationType(StrEnum):
    """Monotonic event change & booking notification taxonomy."""

    EVENT_CREATED = "event_created"
    SCHEDULE_REVISED = "schedule_revised"
    BOOKING_OPENED = "booking_opened"
    BOOKING_SOLD_OUT = "booking_sold_out"
    BOOKING_REOPENED = "booking_reopened"
    EVENT_POSTPONED = "event_postponed"
    EVENT_CANCELLED = "event_cancelled"
    EVENT_COMPLETED = "event_completed"


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class LivenessStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str
    version: str


class ReadinessStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "degraded"]
    service: str
    version: str
    database: Literal["ok", "error"]
    migration_head: str | None


class CoordinatesWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class PricingWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_min: float | None = None
    amount_max: float | None = None
    currency: str | None = None
    display_label: str | None = None


class ConflictEvidenceItem(BaseModel):
    """Structured provenance record preserving multimodal/multi-source disagreements."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    field: str
    value: Any = None
    source_url: str
    observed_at: datetime | str
    evidence_sha256: str


class FactsIn(BaseModel):
    """Candidate facts submitted inside POST /v1/observations (v1.1 + v1.2 additive fields)."""

    model_config = ConfigDict(extra="forbid")

    kind: EventKind
    activity_category: ActivityCategory | None = None
    title: str
    organizer: str | None = None
    team: TeamLivery | None = None
    location: str | None = None
    region: str | None = None
    venue: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    time_zone: str | None = None
    booking_at: datetime | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
    booking_status: BookingStatus = BookingStatus.UNKNOWN
    drivers: list[str] = Field(default_factory=list)
    official_announcement_url: str | None = None
    official_url_verified: bool = False
    conflict_evidence: list[ConflictEvidenceItem] = Field(default_factory=list)
    announced_at: datetime | None = None
    summary: str | None = None
    cover_title: str | None = None
    edition: str | None = None
    accent_hex: str | None = None
    poster_url: str | None = None
    coordinates: CoordinatesWire | None = None
    pricing: PricingWire | None = None
    parent_event_id: uuid.UUID | None = None
    lifecycle: EventLifecycle = EventLifecycle.SCHEDULED


class ObservationIn(BaseModel):
    """POST /v1/observations request body."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    external_key: str
    source_url: str
    observed_at: datetime
    body_sha256: str
    flowtracer_snapshot_id: uuid.UUID | None = None
    flowtracer_raw_item_id: uuid.UUID | None = None
    extractor_version: str | None = None
    quality_score: Decimal | None = None
    facts: FactsIn


class ReceiptWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation_id: uuid.UUID
    state: ResolutionState
    event_id: uuid.UUID | None
    review_task_id: uuid.UUID | None = None


class AttributionWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    source_url: str
    observed_at: str
    flowtracer_snapshot_id: uuid.UUID | None = None
    flowtracer_raw_item_id: uuid.UUID | None = None
    extractor_version: str | None = None
    quality_score: float | None = None


class EventWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    revision: int = Field(ge=1)
    kind: EventKind
    activity_category: ActivityCategory
    lifecycle: EventLifecycle
    booking_status: BookingStatus = BookingStatus.UNKNOWN
    title: str
    organizer: str | None = None
    team: TeamLivery | None = None
    location: str | None = None
    region: str | None = None
    venue: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    time_zone: str | None = None
    booking_at: str | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
    drivers: list[str] = Field(default_factory=list)
    official_announcement_url: str | None = None
    official_url_verified: bool = False
    conflict_evidence: list[ConflictEvidenceItem] = Field(default_factory=list)
    announced_at: str | None = None
    last_verified_at: str | None = None
    summary: str | None = None
    cover_title: str | None = None
    edition: str | None = None
    accent_hex: str | None = None
    poster_url: str | None = None
    coordinates: CoordinatesWire | None = None
    pricing: PricingWire | None = None
    parent_event_id: uuid.UUID | None = None
    sources: list[AttributionWire]


class EventPageWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EventWire]
    next_cursor: str | None


class EventRevisionWire(EventWire):
    published_at: str
    decided_by: str
    reason: str


class EventRevisionPageWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: uuid.UUID
    current_revision: int = Field(ge=1)
    items: list[EventRevisionWire]
    next_cursor: str | None


class SourceRegistryEntryWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    publisher: str
    tier: int = Field(ge=1, le=5)
    source_type: Literal["url", "rss", "api"]
    recommended_mode: (
        Literal["native_static", "official_json_api", "wp3_dynamic_candidate"] | None
    ) = None
    allowed_hosts: list[str]
    poll_interval_minutes: int | None = None
    authority_scope: str | None = None
    enabled: bool


class SourceListWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SourceRegistryEntryWire]


class IOSEventSourceWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sourceID: str
    sourceURL: str
    observedAt: str


class IOSDropEventWire(BaseModel):
    """Exact Codable wire projection for Paddock/Domain/DropEvent.swift."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    title: str
    team: TeamLivery | None
    category: Literal["popup", "merchDrop", "watchParty"]
    location: str
    bookingStartTime: str | None
    bookingChannel: str
    posterURL: str
    accentHex: str
    summary: str
    coverTitle: str
    edition: str
    timeZoneID: str
    announcedAt: str
    revision: int = Field(ge=1)
    publishedLifecycle: EventLifecycle
    startDate: str | None = None
    endDate: str | None = None
    startsAt: str | None = None
    endsAt: str | None = None
    attributions: list[IOSEventSourceWire]


class EventNotificationWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    notification_id: uuid.UUID
    event_id: uuid.UUID
    revision: int = Field(ge=1)
    notification_type: NotificationType
    previous_lifecycle: EventLifecycle | None = None
    new_lifecycle: EventLifecycle
    previous_booking_status: BookingStatus | None = None
    new_booking_status: BookingStatus
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class NotificationFeedWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EventNotificationWire]
    next_seq: int = Field(ge=0)
    has_more: bool = False


class EventChangeItemWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seq: int = Field(ge=1)
    notification_type: NotificationType
    changed_at: str
    event: EventWire


class EventChangesFeedWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EventChangeItemWire]
    next_seq: int = Field(ge=0)
    head_seq: int = Field(default=0, ge=0)
    has_more: bool = False


class SourceHealthItemWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    publisher: str
    tier: int = Field(ge=1, le=5)
    enabled: bool
    health_status: str
    priority: int = Field(ge=1, le=100)
    poll_interval_seconds: int = Field(ge=10)
    next_run_at: str
    last_run_at: str | None = None
    last_success_at: str | None = None
    last_status: str | None = None
    last_error_code: str | None = None
    runs_24h: int = Field(default=0, ge=0)
    consecutive_failures: int = Field(ge=0)
    consecutive_unchanged: int = Field(ge=0)
    requests_used_today: int = Field(ge=0)
    daily_budget_requests: int = Field(ge=1)
    last_latency_ms: int | None = None
    avg_latency_ms: float | None = None
    items_discovered_total: int = Field(ge=0)
    backoff_until: str | None = None
    circuit_open_until: str | None = None


class SchedulerHealthWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["healthy", "stale", "degraded", "idle"]
    total_sources: int = Field(ge=0)
    enabled_sources: int = Field(ge=0)
    healthy_sources: int = Field(ge=0)
    stale_sources: int = Field(default=0, ge=0)
    degraded_sources: int = Field(ge=0)
    backoff_sources: int = Field(ge=0)
    circuit_open_sources: int = Field(ge=0)
    total_runs_24h: int = Field(ge=0)
    http_304_hit_rate: float = Field(ge=0.0, le=1.0)
    p50_latency_ms: int | None = None
    p95_latency_ms: int | None = None
    alerts: list[str] = Field(default_factory=list)
    sources: list[SourceHealthItemWire] = Field(default_factory=list)


class SourceCandidateWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    url: str
    handle: str | None = None
    platform: str
    discovered_from_event_id: uuid.UUID | None = None
    discovered_organizer: str | None = None
    verification_status: str
    http_status: int | None = None
    robots_allowed: bool | None = None
    quality_score: float | None = None
    stability_checks_passed: int = Field(ge=0)
    promoted_source_id: str | None = None
    rejection_reason: str | None = None
    verified_at: str | None = None
    created_at: str


class SourceCandidateListWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SourceCandidateWire]
    total: int = Field(ge=0)


class ProducerRunIn(BaseModel):
    """POST /v1/producer-runs request body for external producer run reports & heartbeats."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    status: Literal["success", "not_modified", "failed", "skipped"]
    started_at: datetime | None = None
    finished_at: datetime | None = None
    fetched_count: int = Field(default=0, ge=0)
    new_events_count: int = Field(default=0, ge=0)
    updated_events_count: int = Field(default=0, ge=0)
    unchanged_count: int = Field(default=0, ge=0)
    http_304_hits: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)
    error_code: str | None = Field(default=None, max_length=64)
    checkpoint: dict[str, Any] | None = None


class ProducerRunReceipt(BaseModel):
    """Response for POST /v1/producer-runs and GET /v1/producer-runs/{run_id}."""

    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID
    source_id: str
    status: Literal["success", "not_modified", "failed", "skipped"]
    fetched_count: int = Field(ge=0)
    new_events_count: int = Field(ge=0)
    updated_events_count: int = Field(ge=0)
    unchanged_count: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    error_code: str | None = None
    checkpoint: dict[str, Any] = Field(default_factory=dict)
    recorded_at: str


class ReviewTaskWire(BaseModel):
    """Admin review queue entry for quarantined or conflicting observations."""

    model_config = ConfigDict(extra="forbid")

    task_id: uuid.UUID
    observation_id: uuid.UUID
    source_id: str
    external_key: str
    source_url: str
    observed_at: str
    conflict_code: str
    status: Literal["open", "resolved_linked", "resolved_created", "resolved_rejected"]
    candidate_event_ids: list[uuid.UUID] = Field(default_factory=list)
    resolved_event_id: uuid.UUID | None = None
    resolved_by: str | None = None
    resolved_at: str | None = None
    resolution_note: str | None = None
    facts: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ReviewTaskListWire(BaseModel):
    """Response for GET /v1/admin/reviews."""

    model_config = ConfigDict(extra="forbid")

    items: list[ReviewTaskWire]
    total: int = Field(ge=0)


class ReviewResolveIn(BaseModel):
    """Request body for POST /v1/admin/reviews/{task_id}/resolve."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["approve_create", "approve_link", "reject", "override"]
    target_event_id: uuid.UUID | None = None
    resolved_by: str = Field(min_length=1, max_length=120)
    note: str = Field(min_length=1, max_length=1000)
    overrides: dict[str, Any] | None = None
    allow_terminal_reversal: bool = False


class AdminBootstrapSourcesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    created: list[str]
    updated: list[str]
    unchanged: list[str]
    total_defined: int
    enabled_sources: list[str]


class AdminMintTokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=120)
    allowed_source_ids: list[str] = Field(min_length=1, max_length=64)
    scopes: list[str] = Field(
        default_factory=lambda: ["observations:write", "producer_runs:write"],
        min_length=1,
        max_length=16,
    )
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class AdminMintTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_id: uuid.UUID
    label: str
    allowed_source_ids: list[str]
    scopes: list[str]
    token: str
    expires_at: str | None = None


class AdminRevokeTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_id: uuid.UUID
    revoked_at: str


class AdminWithdrawEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["cancel", "unpublish"] = "unpublish"
    reason: str = Field(default="withdrawn_by_admin", min_length=1, max_length=500)


class AdminWithdrawEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: uuid.UUID
    mode: Literal["cancel", "unpublish"]
    previous_revision: int = Field(ge=1)
    revision: int = Field(ge=1)
    lifecycle: EventLifecycle
    booking_status: BookingStatus
    booking_url: str | None = None
    withdrawn: bool
    notification_type: NotificationType
    reason: str
    withdrawn_at: str
