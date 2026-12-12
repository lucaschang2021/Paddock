"""SQLAlchemy 2.0 Async ORM models for Paddock Event Radar v1.2 (`paddock` schema)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

PADDOCK_SCHEMA = "paddock"

metadata_obj = MetaData(schema=PADDOCK_SCHEMA)


class Base(DeclarativeBase):
    """Base declarative class scoped to schema `paddock`."""

    metadata = metadata_obj


class SourceModel(Base):
    """Curated F1 intelligence source registry with SHA-256 producer token hash."""

    __tablename__ = "source"
    __table_args__ = (
        CheckConstraint(r"id ~ '^[a-z][a-z0-9-]{0,63}$'", name="ck_source_id_pattern"),
        CheckConstraint("btrim(publisher) <> ''", name="ck_source_publisher_nonblank"),
        CheckConstraint("tier BETWEEN 1 AND 5", name="ck_source_tier_range"),
        CheckConstraint(
            "source_type IN ('url', 'rss', 'api')",
            name="ck_source_type_enum",
        ),
        CheckConstraint(
            "recommended_mode IS NULL OR recommended_mode IN "
            "('native_static', 'official_json_api', 'wp3_dynamic_candidate')",
            name="ck_source_recommended_mode_enum",
        ),
        CheckConstraint(
            "jsonb_typeof(allowed_hosts) = 'array' AND jsonb_array_length(allowed_hosts) >= 1",
            name="ck_source_allowed_hosts_nonempty_array",
        ),
        CheckConstraint(
            "poll_interval_minutes IS NULL OR poll_interval_minutes BETWEEN 15 AND 10080",
            name="ck_source_poll_interval_range",
        ),
        CheckConstraint(
            r"token_sha256 IS NULL OR token_sha256 ~ '^[a-f0-9]{64}$'",
            name="ck_source_token_sha256_hex",
        ),
        Index(
            "ix_source_token_sha256",
            "token_sha256",
            postgresql_where=text("token_sha256 IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    publisher: Mapped[str] = mapped_column(Text, nullable=False)
    tier: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, default="url")
    recommended_mode: Mapped[str | None] = mapped_column(
        String(32), nullable=True, default="native_static"
    )
    allowed_hosts: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    poll_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True, default=60)
    authority_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_key_rule: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventModel(Base):
    """Canonical public event identity with deferred pointer to current revision."""

    __tablename__ = "event"
    __table_args__ = (
        CheckConstraint("current_revision > 0", name="ck_event_current_revision_positive"),
        CheckConstraint(
            "parent_event_id IS NULL OR parent_event_id <> id",
            name="ck_event_no_self_parent",
        ),
        ForeignKeyConstraint(
            ["id", "current_revision"],
            [
                f"{PADDOCK_SCHEMA}.event_revision.event_id",
                f"{PADDOCK_SCHEMA}.event_revision.revision",
            ],
            name="event_current_revision_fk",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        Index(
            "ix_event_parent",
            "parent_event_id",
            postgresql_where=text("parent_event_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    parent_event_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(f"{PADDOCK_SCHEMA}.event.id", ondelete="RESTRICT"),
        nullable=True,
    )
    current_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ObservationModel(Base):
    """Immutable source evidence record with source-scoped idempotency fencing."""

    __tablename__ = "observation"
    __table_args__ = (
        UniqueConstraint("source_id", "idempotency_key", name="uq_observation_source_idempotency"),
        UniqueConstraint("id", "source_id", "external_key", name="uq_observation_id_source_extkey"),
        UniqueConstraint("id", "event_id", name="uq_observation_id_event"),
        CheckConstraint("btrim(external_key) <> ''", name="ck_observation_extkey_nonblank"),
        CheckConstraint("btrim(idempotency_key) <> ''", name="ck_observation_idemkey_nonblank"),
        CheckConstraint(r"request_sha256 ~ '^[a-f0-9]{64}$'", name="ck_observation_request_sha256"),
        CheckConstraint("source_url LIKE 'https://%'", name="ck_observation_source_url_https"),
        CheckConstraint(r"body_sha256 ~ '^[a-f0-9]{64}$'", name="ck_observation_body_sha256"),
        CheckConstraint("jsonb_typeof(facts) = 'object'", name="ck_observation_facts_object"),
        CheckConstraint(
            "extractor_version IS NULL OR btrim(extractor_version) <> ''",
            name="ck_observation_extractor_nonblank",
        ),
        CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1)",
            name="ck_observation_quality_score_range",
        ),
        CheckConstraint(
            "state IN ('pending', 'needs_review', 'applied', 'rejected')",
            name="ck_observation_state_enum",
        ),
        CheckConstraint(
            "(state = 'applied') = (event_id IS NOT NULL)",
            name="ck_observation_applied_event_link",
        ),
        CheckConstraint(
            "state = 'pending' OR ("
            "nullif(btrim(decided_by), '') IS NOT NULL "
            "AND decided_at IS NOT NULL "
            "AND nullif(btrim(decision_note), '') IS NOT NULL)",
            name="ck_observation_decision_audit",
        ),
        Index(
            "ix_observation_work",
            "received_at",
            "id",
            postgresql_where=text("state IN ('pending', 'needs_review')"),
        ),
        Index("ix_observation_history", "source_id", "external_key", text("observed_at DESC")),
        Index(
            "ix_observation_flowtracer_snapshot",
            "flowtracer_snapshot_id",
            postgresql_where=text("flowtracer_snapshot_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{PADDOCK_SCHEMA}.source.id"), nullable=False
    )
    external_key: Mapped[str] = mapped_column(String(256), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    body_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    facts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    flowtracer_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    flowtracer_raw_item_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True
    )
    extractor_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(f"{PADDOCK_SCHEMA}.event.id"), nullable=True
    )
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class EventAliasModel(Base):
    """Per-source canonical key mapping `(source_id, external_key)` -> `event_id`."""

    __tablename__ = "event_alias"
    __table_args__ = (
        ForeignKeyConstraint(
            ["first_observation_id", "source_id", "external_key"],
            [
                f"{PADDOCK_SCHEMA}.observation.id",
                f"{PADDOCK_SCHEMA}.observation.source_id",
                f"{PADDOCK_SCHEMA}.observation.external_key",
            ],
            name="fk_event_alias_obs_source_extkey",
        ),
        ForeignKeyConstraint(
            ["first_observation_id", "event_id"],
            [f"{PADDOCK_SCHEMA}.observation.id", f"{PADDOCK_SCHEMA}.observation.event_id"],
            name="fk_event_alias_obs_event",
        ),
        Index("ix_event_alias_event", "event_id"),
    )

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    external_key: Mapped[str] = mapped_column(String(256), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(f"{PADDOCK_SCHEMA}.event.id"), nullable=False
    )
    first_observation_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventRevisionModel(Base):
    """Append-only public revision ledger backing OpenAPI v1.1 and iOS DropEvent."""

    __tablename__ = "event_revision"
    __table_args__ = (
        ForeignKeyConstraint(
            ["primary_observation_id", "event_id"],
            [f"{PADDOCK_SCHEMA}.observation.id", f"{PADDOCK_SCHEMA}.observation.event_id"],
            name="fk_event_revision_primary_obs",
        ),
        CheckConstraint("revision > 0", name="ck_event_revision_positive"),
        CheckConstraint(
            "kind IN ('race_weekend', 'popup', 'merch_drop', 'watch_party', 'other')",
            name="ck_event_revision_kind_enum",
        ),
        CheckConstraint(
            "activity_category IN ("
            "'driver_appearance', 'team_fan_event', 'sponsor_activation', "
            "'popup_store', 'f1_exhibition', 'f1_arcade_event', "
            "'themed_exhibition_collab', 'race_weekend', 'other')",
            name="ck_event_revision_activity_category_enum",
        ),
        CheckConstraint(
            "lifecycle IN ('scheduled', 'postponed', 'cancelled', 'completed')",
            name="ck_event_revision_lifecycle_enum",
        ),
        CheckConstraint("btrim(title) <> ''", name="ck_event_revision_title_nonblank"),
        CheckConstraint(
            "organizer IS NULL OR btrim(organizer) <> ''",
            name="ck_event_revision_organizer_nonblank",
        ),
        CheckConstraint(
            "team IS NULL OR team IN ("
            "'mercedes', 'ferrari', 'mclaren', 'redbull', 'aston_martin', "
            "'alpine', 'williams', 'rb', 'haas', 'audi', 'cadillac', 'f1_official')",
            name="ck_event_revision_team_enum",
        ),
        CheckConstraint(
            "summary IS NULL OR btrim(summary) <> ''",
            name="ck_event_revision_summary_nonblank",
        ),
        CheckConstraint(
            "cover_title IS NULL OR btrim(cover_title) <> ''",
            name="ck_event_revision_cover_title_nonblank",
        ),
        CheckConstraint(
            "edition IS NULL OR btrim(edition) <> ''",
            name="ck_event_revision_edition_nonblank",
        ),
        CheckConstraint(
            r"accent_hex IS NULL OR accent_hex ~ '^[0-9A-Fa-f]{6}$'",
            name="ck_event_revision_accent_hex",
        ),
        CheckConstraint(
            "poster_url IS NULL OR poster_url LIKE 'https://%'",
            name="ck_event_revision_poster_url_https",
        ),
        CheckConstraint(
            "booking_url IS NULL OR booking_url LIKE 'https://%'",
            name="ck_event_revision_booking_url_https",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)",
            name="ck_event_revision_latitude_bounds",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)",
            name="ck_event_revision_longitude_bounds",
        ),
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)",
            name="ck_event_revision_paired_coordinates",
        ),
        CheckConstraint(
            "end_date IS NULL OR (start_date IS NOT NULL AND end_date >= start_date)",
            name="ck_event_revision_date_order",
        ),
        CheckConstraint(
            "ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at)",
            name="ck_event_revision_instant_order",
        ),
        CheckConstraint(
            r"time_zone IS NULL OR (btrim(time_zone) <> '' "
            r"AND time_zone ~ '^[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$')",
            name="ck_event_revision_timezone_iana",
        ),
        CheckConstraint(
            "price_min IS NULL OR price_min >= 0",
            name="ck_event_revision_price_min_nonneg",
        ),
        CheckConstraint(
            "price_max IS NULL OR price_max >= 0",
            name="ck_event_revision_price_max_nonneg",
        ),
        CheckConstraint(
            "price_min IS NULL OR price_max IS NULL OR price_min <= price_max",
            name="ck_event_revision_price_order",
        ),
        CheckConstraint(
            r"currency IS NULL OR currency ~ '^[A-Z]{3}$'",
            name="ck_event_revision_currency_iso4217",
        ),
        CheckConstraint(
            "(price_min IS NULL AND price_max IS NULL) OR currency IS NOT NULL",
            name="ck_event_revision_price_requires_currency",
        ),
        CheckConstraint(
            "price_label IS NULL OR btrim(price_label) <> ''",
            name="ck_event_revision_price_label_nonblank",
        ),
        CheckConstraint(
            "parent_event_id IS NULL OR (parent_event_id <> event_id AND kind <> 'race_weekend')",
            name="ck_event_revision_parent_hierarchy",
        ),
        CheckConstraint("btrim(decided_by) <> ''", name="ck_event_revision_decided_by_nonblank"),
        CheckConstraint("btrim(reason) <> ''", name="ck_event_revision_reason_nonblank"),
        Index("ix_event_revision_published", text("published_at DESC"), "event_id"),
        Index(
            "ix_event_revision_team_kind",
            "team",
            "kind",
            postgresql_where=text("team IS NOT NULL"),
        ),
        Index("ix_event_revision_category_lifecycle", "activity_category", "lifecycle"),
        Index("ix_event_revision_booking_status", "booking_status"),
        CheckConstraint(
            "booking_status IN "
            "('unknown', 'announced', 'open', 'waitlist', 'sold_out', 'reopened', 'closed')",
            name="ck_event_revision_booking_status_enum",
        ),
        CheckConstraint(
            "jsonb_typeof(drivers) = 'array'",
            name="ck_event_revision_drivers_array",
        ),
        CheckConstraint(
            "official_announcement_url IS NULL OR official_announcement_url LIKE 'https://%'",
            name="ck_event_revision_official_url_https",
        ),
        CheckConstraint(
            "region IS NULL OR btrim(region) <> ''",
            name="ck_event_revision_region_nonblank",
        ),
        CheckConstraint(
            "venue IS NULL OR btrim(venue) <> ''",
            name="ck_event_revision_venue_nonblank",
        ),
        CheckConstraint(
            "jsonb_typeof(conflict_evidence) = 'array'",
            name="ck_event_revision_conflict_evidence_array",
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(f"{PADDOCK_SCHEMA}.event.id"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    activity_category: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    lifecycle: Mapped[str] = mapped_column(String(20), nullable=False)
    parent_event_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(f"{PADDOCK_SCHEMA}.event.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    organizer: Mapped[str | None] = mapped_column(String(300), nullable=True)
    location: Mapped[str | None] = mapped_column(String(500), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    time_zone: Mapped[str | None] = mapped_column(String(128), nullable=True)
    booking_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    booking_channel: Mapped[str | None] = mapped_column(String(500), nullable=True)
    booking_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    team: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    cover_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    edition: Mapped[str | None] = mapped_column(String(80), nullable=True)
    accent_hex: Mapped[str | None] = mapped_column(CHAR(6), nullable=True)
    poster_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    announced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    price_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    price_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    primary_observation_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_by: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    booking_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown", server_default=text("'unknown'")
    )
    drivers: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    official_announcement_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    region: Mapped[str | None] = mapped_column(String(200), nullable=True)
    venue: Mapped[str | None] = mapped_column(String(300), nullable=True)
    conflict_evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )


class SupportingObservationModel(Base):
    """Attributable observations backing `(event_id, revision)` and `last_verified_at`."""

    __tablename__ = "supporting_observation"
    __table_args__ = (
        ForeignKeyConstraint(
            ["observation_id", "event_id"],
            [f"{PADDOCK_SCHEMA}.observation.id", f"{PADDOCK_SCHEMA}.observation.event_id"],
            name="fk_supporting_obs_event",
        ),
        ForeignKeyConstraint(
            ["event_id", "revision"],
            [
                f"{PADDOCK_SCHEMA}.event_revision.event_id",
                f"{PADDOCK_SCHEMA}.event_revision.revision",
            ],
            name="fk_supporting_obs_revision",
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    observation_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)


class ResolutionReviewTaskModel(Base):
    """Adjudication queue for ambiguous matches, authority conflicts, or terminal reversals."""

    __tablename__ = "resolution_review_task"
    __table_args__ = (
        CheckConstraint(
            "array_position(candidate_event_ids, NULL) IS NULL",
            name="ck_review_task_candidates_nonnull",
        ),
        CheckConstraint("btrim(conflict_code) <> ''", name="ck_review_task_conflict_nonblank"),
        CheckConstraint(
            "status IN ('open', 'resolved_linked', 'resolved_created', 'resolved_rejected')",
            name="ck_review_task_status_enum",
        ),
        CheckConstraint(
            "(status IN ('resolved_linked', 'resolved_created')) = (resolved_event_id IS NOT NULL)",
            name="ck_review_task_resolved_event_link",
        ),
        CheckConstraint(
            "(status = 'open') = "
            "(resolved_at IS NULL AND resolved_by IS NULL AND resolution_note IS NULL)",
            name="ck_review_task_open_null_audit",
        ),
        CheckConstraint(
            "status = 'open' OR ("
            "nullif(btrim(resolved_by), '') IS NOT NULL "
            "AND resolved_at IS NOT NULL "
            "AND nullif(btrim(resolution_note), '') IS NOT NULL)",
            name="ck_review_task_resolved_audit",
        ),
        Index(
            "ix_resolution_review_open",
            "created_at",
            "id",
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    observation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(f"{PADDOCK_SCHEMA}.observation.id"),
        unique=True,
        nullable=False,
    )
    candidate_event_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=False,
        default=list,
        server_default=text("'{}'::uuid[]"),
    )
    conflict_code: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    resolved_event_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey(f"{PADDOCK_SCHEMA}.event.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class SourceFetchFailureModel(Base):
    """Operational telemetry record proving upstream failures never mutate published events."""

    __tablename__ = "source_fetch_failure"
    __table_args__ = (
        CheckConstraint("btrim(signal_code) <> ''", name="ck_fetch_failure_signal_nonblank"),
        Index("ix_source_fetch_failure_source_time", "source_id", text("occurred_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey(f"{PADDOCK_SCHEMA}.source.id"), nullable=False
    )
    signal_code: Mapped[str] = mapped_column(String(64), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SourceScheduleStateModel(Base):
    """Independent per-source continuous scheduler state, adaptive cadence, and lease."""

    __tablename__ = "source_schedule_state"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 100", name="ck_schedule_priority_range"),
        CheckConstraint(
            "adaptive_min_seconds >= 10 AND adaptive_max_seconds >= adaptive_min_seconds",
            name="ck_schedule_adaptive_bounds",
        ),
        CheckConstraint(
            "poll_interval_seconds BETWEEN adaptive_min_seconds AND adaptive_max_seconds",
            name="ck_schedule_poll_within_bounds",
        ),
        CheckConstraint("consecutive_failures >= 0", name="ck_schedule_failures_nonneg"),
        CheckConstraint("consecutive_unchanged >= 0", name="ck_schedule_unchanged_nonneg"),
        CheckConstraint(
            "daily_budget_requests >= 1 AND requests_used_today >= 0",
            name="ck_schedule_budget_bounds",
        ),
        CheckConstraint(
            "health_status IN ('healthy', 'degraded', 'backoff', 'circuit_open', 'paused')",
            name="ck_schedule_health_status_enum",
        ),
        CheckConstraint("jsonb_typeof(checkpoint) = 'object'", name="ck_schedule_checkpoint_obj"),
        Index("ix_source_schedule_due", text("priority DESC"), "next_run_at"),
    )

    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{PADDOCK_SCHEMA}.source.id", ondelete="CASCADE"),
        primary_key=True,
    )
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    poll_interval_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=900, server_default=text("900")
    )
    adaptive_min_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=120, server_default=text("120")
    )
    adaptive_max_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=21600, server_default=text("21600")
    )
    priority: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=50, server_default=text("50")
    )
    checkpoint: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    consecutive_unchanged: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    backoff_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    circuit_open_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    daily_budget_requests: Mapped[int] = mapped_column(
        Integer, nullable=False, default=500, server_default=text("500")
    )
    requests_used_today: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    budget_reset_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    health_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="healthy", server_default=text("'healthy'")
    )
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    items_discovered_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SchedulerRunLogModel(Base):
    """Idempotent scheduler run execution ledger per source and cycle."""

    __tablename__ = "scheduler_run_log"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "idempotency_key", name="uq_scheduler_run_source_idempotency"
        ),
        CheckConstraint(
            "status IN ("
            "'running', 'success', 'not_modified', 'budget_exhausted', "
            "'circuit_open', 'failed', 'skipped')",
            name="ck_scheduler_run_status_enum",
        ),
        CheckConstraint("btrim(idempotency_key) <> ''", name="ck_scheduler_run_idem_nonblank"),
        CheckConstraint("duration_ms >= 0", name="ck_scheduler_run_duration_nonneg"),
        Index("ix_scheduler_run_log_source_started", "source_id", text("started_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{PADDOCK_SCHEMA}.source.id", ondelete="CASCADE"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    http_304_hits: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    fetched_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    new_events_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    updated_events_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    unchanged_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProducerTokenModel(Base):
    """Revocable, source-scoped SHA-256 producer bearer credentials."""

    __tablename__ = "producer_token"
    __table_args__ = (
        CheckConstraint(r"token_sha256 ~ '^[a-f0-9]{64}$'", name="ck_producer_token_sha256_hex"),
        CheckConstraint("btrim(label) <> ''", name="ck_producer_token_label_nonblank"),
        CheckConstraint("jsonb_typeof(scopes) = 'array'", name="ck_producer_token_scopes_array"),
        Index("ix_producer_token_source", "source_id"),
        Index(
            "ix_producer_token_active_sha256",
            "token_sha256",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{PADDOCK_SCHEMA}.source.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_sha256: Mapped[str] = mapped_column(CHAR(64), unique=True, nullable=False)
    label: Mapped[str] = mapped_column(
        String(120), nullable=False, default="default", server_default=text("'default'")
    )
    scopes: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["observations:write", "runs:write", "receipts:read"],
        server_default=text("'[\"observations:write\",\"runs:write\",\"receipts:read\"]'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceCandidateModel(Base):
    """Self-growing global source discovery candidate registry."""

    __tablename__ = "source_candidate"
    __table_args__ = (
        CheckConstraint("btrim(url) <> ''", name="ck_source_candidate_url_nonblank"),
        CheckConstraint("btrim(platform) <> ''", name="ck_source_candidate_platform_nonblank"),
        CheckConstraint(
            "verification_status IN "
            "('pending', 'verified', 'promoted', 'rejected', 'waf_blocked', 'prohibited')",
            name="ck_source_candidate_status_enum",
        ),
        CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1)",
            name="ck_source_candidate_quality_range",
        ),
        CheckConstraint(
            "stability_checks_passed >= 0", name="ck_source_candidate_stability_nonneg"
        ),
        Index(
            "ix_source_candidate_status_quality",
            "verification_status",
            text("quality_score DESC"),
        ),
    )

    candidate_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    handle: Mapped[str | None] = mapped_column(String(128), nullable=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    discovered_from_event_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(f"{PADDOCK_SCHEMA}.event.id", ondelete="SET NULL"),
        nullable=True,
    )
    discovered_organizer: Mapped[str | None] = mapped_column(String(300), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default=text("'pending'")
    )
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    quality_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    stability_checks_passed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    promoted_source_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey(f"{PADDOCK_SCHEMA}.source.id", ondelete="SET NULL"),
        nullable=True,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class EventNotificationModel(Base):
    """Monotonic event lifecycle & booking-status change notification ledger."""

    __tablename__ = "event_notification"
    __table_args__ = (
        CheckConstraint("revision > 0", name="ck_event_notification_rev_positive"),
        CheckConstraint(
            "notification_type IN ("
            "'event_created', 'schedule_revised', 'booking_opened', 'booking_sold_out', "
            "'booking_reopened', 'event_postponed', 'event_cancelled', 'event_completed')",
            name="ck_event_notification_type_enum",
        ),
        CheckConstraint(
            "new_lifecycle IN ('scheduled', 'postponed', 'cancelled', 'completed')",
            name="ck_event_notification_new_lifecycle_enum",
        ),
        CheckConstraint(
            "new_booking_status IN "
            "('unknown', 'announced', 'open', 'waitlist', 'sold_out', 'reopened', 'closed')",
            name="ck_event_notification_new_booking_enum",
        ),
        CheckConstraint("btrim(summary) <> ''", name="ck_event_notification_summary_nonblank"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_event_notification_payload"),
        Index("ix_event_notification_event_seq", "event_id", "seq"),
        Index("ix_event_notification_type_seq", "notification_type", "seq"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    notification_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        unique=True,
        nullable=False,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(f"{PADDOCK_SCHEMA}.event.id", ondelete="CASCADE"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    notification_type: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_lifecycle: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_lifecycle: Mapped[str] = mapped_column(String(20), nullable=False)
    previous_booking_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_booking_status: Mapped[str] = mapped_column(String(20), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
