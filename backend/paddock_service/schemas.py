"""Pydantic v2 wire schemas matching contracts/openapi-paddock-v1.1.yaml (1.1.0-rc1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from paddock_service.intelligence import (
    ActivityCategory,
    EventKind,
    EventLifecycle,
    ResolutionState,
    TeamLivery,
)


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


class FactsIn(BaseModel):
    """Candidate facts submitted inside POST /v1/observations."""

    model_config = ConfigDict(extra="forbid")

    kind: EventKind
    activity_category: ActivityCategory | None = None
    title: str
    organizer: str | None = None
    team: TeamLivery | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    time_zone: str | None = None
    booking_at: datetime | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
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
    title: str
    organizer: str | None = None
    team: TeamLivery | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    time_zone: str | None = None
    booking_at: str | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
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
    team: Literal["mercedes", "ferrari", "mclaren", "redbull"]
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
