"""Sprint 003 schema: WP-1 scheduler, discovery candidates, WP-5 lifecycle & notifications.

Revision ID: 0002_sprint003_continuous_intel
Revises: 0001_paddock_v1_1
Create Date: 2026-12-07 09:25:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_sprint003_continuous_intel"
down_revision: str | None = "0001_paddock_v1_1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "paddock"


def upgrade() -> None:
    # 1. Non-breaking Sprint 003 extensions on paddock.event_revision
    op.add_column(
        "event_revision",
        sa.Column(
            "booking_status",
            sa.String(length=20),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "event_revision",
        sa.Column(
            "drivers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        schema=SCHEMA,
    )
    op.add_column(
        "event_revision",
        sa.Column("official_announcement_url", sa.String(length=2048), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "event_revision",
        sa.Column("region", sa.String(length=200), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "event_revision",
        sa.Column("venue", sa.String(length=300), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        "event_revision",
        sa.Column(
            "conflict_evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_booking_status_enum",
        "event_revision",
        "booking_status IN "
        "('unknown', 'announced', 'open', 'waitlist', 'sold_out', 'reopened', 'closed')",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_drivers_array",
        "event_revision",
        "jsonb_typeof(drivers) = 'array'",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_official_url_https",
        "event_revision",
        "official_announcement_url IS NULL OR official_announcement_url LIKE 'https://%'",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_region_nonblank",
        "event_revision",
        "region IS NULL OR btrim(region) <> ''",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_venue_nonblank",
        "event_revision",
        "venue IS NULL OR btrim(venue) <> ''",
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "ck_event_revision_conflict_evidence_array",
        "event_revision",
        "jsonb_typeof(conflict_evidence) = 'array'",
        schema=SCHEMA,
    )
    op.create_index(
        "ix_event_revision_booking_status",
        "event_revision",
        ["booking_status"],
        unique=False,
        schema=SCHEMA,
    )

    # 2. WP-1 Independent per-source scheduler state
    op.create_table(
        "source_schedule_state",
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column(
            "next_run_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "poll_interval_seconds", sa.Integer(), server_default=sa.text("900"), nullable=False
        ),
        sa.Column(
            "adaptive_min_seconds", sa.Integer(), server_default=sa.text("120"), nullable=False
        ),
        sa.Column(
            "adaptive_max_seconds", sa.Integer(), server_default=sa.text("21600"), nullable=False
        ),
        sa.Column("priority", sa.SmallInteger(), server_default=sa.text("50"), nullable=False),
        sa.Column(
            "checkpoint",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "consecutive_failures", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "consecutive_unchanged", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("backoff_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("circuit_open_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "daily_budget_requests", sa.Integer(), server_default=sa.text("500"), nullable=False
        ),
        sa.Column(
            "requests_used_today", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "budget_reset_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "health_status",
            sa.String(length=24),
            server_default=sa.text("'healthy'"),
            nullable=False,
        ),
        sa.Column("lease_owner", sa.String(length=128), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_latency_ms", sa.Integer(), nullable=True),
        sa.Column("avg_latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "items_discovered_total", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("source_id", name="pk_source_schedule_state"),
        sa.ForeignKeyConstraint(
            ["source_id"],
            [f"{SCHEMA}.source.id"],
            name="fk_source_schedule_source",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("priority BETWEEN 1 AND 100", name="ck_schedule_priority_range"),
        sa.CheckConstraint(
            "adaptive_min_seconds >= 10 AND adaptive_max_seconds >= adaptive_min_seconds",
            name="ck_schedule_adaptive_bounds",
        ),
        sa.CheckConstraint(
            "poll_interval_seconds BETWEEN adaptive_min_seconds AND adaptive_max_seconds",
            name="ck_schedule_poll_within_bounds",
        ),
        sa.CheckConstraint("consecutive_failures >= 0", name="ck_schedule_failures_nonneg"),
        sa.CheckConstraint("consecutive_unchanged >= 0", name="ck_schedule_unchanged_nonneg"),
        sa.CheckConstraint(
            "daily_budget_requests >= 1 AND requests_used_today >= 0",
            name="ck_schedule_budget_bounds",
        ),
        sa.CheckConstraint(
            "health_status IN ('healthy', 'degraded', 'backoff', 'circuit_open', 'paused')",
            name="ck_schedule_health_status_enum",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(checkpoint) = 'object'", name="ck_schedule_checkpoint_obj"
        ),
        schema=SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_source_schedule_due ON {SCHEMA}.source_schedule_state "
        "(priority DESC, next_run_at ASC)"
    )

    # 3. WP-1 Idempotent scheduler run ledger
    op.create_table(
        "scheduler_run_log",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("http_304_hits", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("fetched_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("new_events_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "updated_events_count", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("unchanged_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_scheduler_run_log"),
        sa.ForeignKeyConstraint(
            ["source_id"],
            [f"{SCHEMA}.source.id"],
            name="fk_scheduler_run_source",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "source_id", "idempotency_key", name="uq_scheduler_run_source_idempotency"
        ),
        sa.CheckConstraint(
            "status IN ("
            "'running', 'success', 'not_modified', 'budget_exhausted', "
            "'circuit_open', 'failed', 'skipped')",
            name="ck_scheduler_run_status_enum",
        ),
        sa.CheckConstraint("btrim(idempotency_key) <> ''", name="ck_scheduler_run_idem_nonblank"),
        sa.CheckConstraint("duration_ms >= 0", name="ck_scheduler_run_duration_nonneg"),
        schema=SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_scheduler_run_log_source_started ON {SCHEMA}.scheduler_run_log "
        "(source_id, started_at DESC)"
    )

    # 4. WP-3 Self-growing source discovery candidate registry
    op.create_table(
        "source_candidate",
        sa.Column("candidate_id", sa.String(length=128), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("handle", sa.String(length=128), nullable=True),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("discovered_from_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("discovered_organizer", sa.String(length=300), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("robots_allowed", sa.Boolean(), nullable=True),
        sa.Column("quality_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "stability_checks_passed", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("promoted_source_id", sa.String(length=64), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("candidate_id", name="pk_source_candidate"),
        sa.ForeignKeyConstraint(
            ["discovered_from_event_id"],
            [f"{SCHEMA}.event.id"],
            name="fk_source_candidate_event",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["promoted_source_id"],
            [f"{SCHEMA}.source.id"],
            name="fk_source_candidate_promoted_source",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("btrim(url) <> ''", name="ck_source_candidate_url_nonblank"),
        sa.CheckConstraint("btrim(platform) <> ''", name="ck_source_candidate_platform_nonblank"),
        sa.CheckConstraint(
            "verification_status IN "
            "('pending', 'verified', 'promoted', 'rejected', 'waf_blocked', 'prohibited')",
            name="ck_source_candidate_status_enum",
        ),
        sa.CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1)",
            name="ck_source_candidate_quality_range",
        ),
        sa.CheckConstraint(
            "stability_checks_passed >= 0",
            name="ck_source_candidate_stability_nonneg",
        ),
        schema=SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_source_candidate_status_quality ON {SCHEMA}.source_candidate "
        "(verification_status, quality_score DESC)"
    )

    # 5. WP-5 Monotonic event notification & incremental change feed
    op.create_table(
        "event_notification",
        sa.Column("seq", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "notification_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("notification_type", sa.String(length=32), nullable=False),
        sa.Column("previous_lifecycle", sa.String(length=20), nullable=True),
        sa.Column("new_lifecycle", sa.String(length=20), nullable=False),
        sa.Column("previous_booking_status", sa.String(length=20), nullable=True),
        sa.Column("new_booking_status", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("seq", name="pk_event_notification"),
        sa.UniqueConstraint("notification_id", name="uq_event_notification_uuid"),
        sa.ForeignKeyConstraint(
            ["event_id"],
            [f"{SCHEMA}.event.id"],
            name="fk_event_notification_event",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("revision > 0", name="ck_event_notification_rev_positive"),
        sa.CheckConstraint(
            "notification_type IN ("
            "'event_created', 'schedule_revised', 'booking_opened', 'booking_sold_out', "
            "'booking_reopened', 'event_postponed', 'event_cancelled', 'event_completed')",
            name="ck_event_notification_type_enum",
        ),
        sa.CheckConstraint(
            "new_lifecycle IN ('scheduled', 'postponed', 'cancelled', 'completed')",
            name="ck_event_notification_new_lifecycle_enum",
        ),
        sa.CheckConstraint(
            "new_booking_status IN "
            "('unknown', 'announced', 'open', 'waitlist', 'sold_out', 'reopened', 'closed')",
            name="ck_event_notification_new_booking_enum",
        ),
        sa.CheckConstraint("btrim(summary) <> ''", name="ck_event_notification_summary_nonblank"),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name="ck_event_notification_payload"
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_event_notification_event_seq",
        "event_notification",
        ["event_id", "seq"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_event_notification_type_seq",
        "event_notification",
        ["notification_type", "seq"],
        unique=False,
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_index("ix_event_notification_type_seq", table_name="event_notification", schema=SCHEMA)
    op.drop_index("ix_event_notification_event_seq", table_name="event_notification", schema=SCHEMA)
    op.drop_table("event_notification", schema=SCHEMA)

    op.drop_index(
        "ix_source_candidate_status_quality", table_name="source_candidate", schema=SCHEMA
    )
    op.drop_table("source_candidate", schema=SCHEMA)

    op.drop_index(
        "ix_scheduler_run_log_source_started", table_name="scheduler_run_log", schema=SCHEMA
    )
    op.drop_table("scheduler_run_log", schema=SCHEMA)

    op.drop_index("ix_source_schedule_due", table_name="source_schedule_state", schema=SCHEMA)
    op.drop_table("source_schedule_state", schema=SCHEMA)

    op.drop_index("ix_event_revision_booking_status", table_name="event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_conflict_evidence_array", "event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_venue_nonblank", "event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_region_nonblank", "event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_official_url_https", "event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_drivers_array", "event_revision", schema=SCHEMA)
    op.drop_constraint("ck_event_revision_booking_status_enum", "event_revision", schema=SCHEMA)

    op.drop_column("event_revision", "conflict_evidence", schema=SCHEMA)
    op.drop_column("event_revision", "venue", schema=SCHEMA)
    op.drop_column("event_revision", "region", schema=SCHEMA)
    op.drop_column("event_revision", "official_announcement_url", schema=SCHEMA)
    op.drop_column("event_revision", "drivers", schema=SCHEMA)
    op.drop_column("event_revision", "booking_status", schema=SCHEMA)
