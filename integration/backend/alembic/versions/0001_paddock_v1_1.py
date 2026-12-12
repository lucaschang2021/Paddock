"""Paddock Event Radar v1.1 schema, constraints, and immutability triggers.

Revision ID: 0001_paddock_v1_1
Revises: None
Create Date: 2026-12-01 15:50:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_paddock_v1_1"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "paddock"


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")

    op.create_table(
        "source",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("publisher", sa.Text(), nullable=False),
        sa.Column("tier", sa.SmallInteger(), server_default=sa.text("3"), nullable=False),
        sa.Column(
            "source_type", sa.String(length=16), server_default=sa.text("'url'"), nullable=False
        ),
        sa.Column(
            "recommended_mode",
            sa.String(length=32),
            server_default=sa.text("'native_static'"),
            nullable=True,
        ),
        sa.Column("allowed_hosts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "poll_interval_minutes", sa.Integer(), server_default=sa.text("60"), nullable=True
        ),
        sa.Column("authority_scope", sa.Text(), nullable=True),
        sa.Column("external_key_rule", sa.Text(), nullable=True),
        sa.Column("token_sha256", sa.CHAR(length=64), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source"),
        sa.CheckConstraint(r"id ~ '^[a-z][a-z0-9-]{0,63}$'", name="ck_source_id_pattern"),
        sa.CheckConstraint("btrim(publisher) <> ''", name="ck_source_publisher_nonblank"),
        sa.CheckConstraint("tier BETWEEN 1 AND 5", name="ck_source_tier_range"),
        sa.CheckConstraint("source_type IN ('url', 'rss', 'api')", name="ck_source_type_enum"),
        sa.CheckConstraint(
            "recommended_mode IS NULL OR recommended_mode IN "
            "('native_static', 'official_json_api', 'wp3_dynamic_candidate')",
            name="ck_source_recommended_mode_enum",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(allowed_hosts) = 'array' AND jsonb_array_length(allowed_hosts) >= 1",
            name="ck_source_allowed_hosts_nonempty_array",
        ),
        sa.CheckConstraint(
            "poll_interval_minutes IS NULL OR poll_interval_minutes BETWEEN 15 AND 10080",
            name="ck_source_poll_interval_range",
        ),
        sa.CheckConstraint(
            r"token_sha256 IS NULL OR token_sha256 ~ '^[a-f0-9]{64}$'",
            name="ck_source_token_sha256_hex",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_source_token_sha256",
        "source",
        ["token_sha256"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("token_sha256 IS NOT NULL"),
    )

    op.create_table(
        "event",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("parent_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("current_revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_event"),
        sa.ForeignKeyConstraint(
            ["parent_event_id"],
            [f"{SCHEMA}.event.id"],
            name="fk_event_parent",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("current_revision > 0", name="ck_event_current_revision_positive"),
        sa.CheckConstraint(
            "parent_event_id IS NULL OR parent_event_id <> id",
            name="ck_event_no_self_parent",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_event_parent",
        "event",
        ["parent_event_id"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("parent_event_id IS NOT NULL"),
    )

    op.create_table(
        "observation",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("external_key", sa.String(length=256), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("body_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("facts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("flowtracer_snapshot_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("flowtracer_raw_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("extractor_version", sa.String(length=40), nullable=True),
        sa.Column("quality_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "state", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decided_by", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_observation"),
        sa.ForeignKeyConstraint(["source_id"], [f"{SCHEMA}.source.id"], name="fk_obs_source"),
        sa.ForeignKeyConstraint(["event_id"], [f"{SCHEMA}.event.id"], name="fk_obs_event"),
        sa.UniqueConstraint(
            "source_id", "idempotency_key", name="uq_observation_source_idempotency"
        ),
        sa.UniqueConstraint(
            "id", "source_id", "external_key", name="uq_observation_id_source_extkey"
        ),
        sa.UniqueConstraint("id", "event_id", name="uq_observation_id_event"),
        sa.CheckConstraint("btrim(external_key) <> ''", name="ck_observation_extkey_nonblank"),
        sa.CheckConstraint("btrim(idempotency_key) <> ''", name="ck_observation_idemkey_nonblank"),
        sa.CheckConstraint(
            r"request_sha256 ~ '^[a-f0-9]{64}$'", name="ck_observation_request_sha256"
        ),
        sa.CheckConstraint("source_url LIKE 'https://%'", name="ck_observation_source_url_https"),
        sa.CheckConstraint(r"body_sha256 ~ '^[a-f0-9]{64}$'", name="ck_observation_body_sha256"),
        sa.CheckConstraint("jsonb_typeof(facts) = 'object'", name="ck_observation_facts_object"),
        sa.CheckConstraint(
            "extractor_version IS NULL OR btrim(extractor_version) <> ''",
            name="ck_observation_extractor_nonblank",
        ),
        sa.CheckConstraint(
            "quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1)",
            name="ck_observation_quality_score_range",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'needs_review', 'applied', 'rejected')",
            name="ck_observation_state_enum",
        ),
        sa.CheckConstraint(
            "(state = 'applied') = (event_id IS NOT NULL)",
            name="ck_observation_applied_event_link",
        ),
        sa.CheckConstraint(
            "state = 'pending' OR ("
            "nullif(btrim(decided_by), '') IS NOT NULL "
            "AND decided_at IS NOT NULL "
            "AND nullif(btrim(decision_note), '') IS NOT NULL)",
            name="ck_observation_decision_audit",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_observation_work",
        "observation",
        ["received_at", "id"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("state IN ('pending', 'needs_review')"),
    )
    op.execute(
        f"CREATE INDEX ix_observation_history ON {SCHEMA}.observation "
        "(source_id, external_key, observed_at DESC)"
    )
    op.create_index(
        "ix_observation_flowtracer_snapshot",
        "observation",
        ["flowtracer_snapshot_id"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("flowtracer_snapshot_id IS NOT NULL"),
    )

    op.execute(
        f"""
        CREATE FUNCTION {SCHEMA}.enforce_observation_immutability() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'observation rows are immutable and cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.source_id IS DISTINCT FROM OLD.source_id
               OR NEW.external_key IS DISTINCT FROM OLD.external_key
               OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
               OR NEW.request_sha256 IS DISTINCT FROM OLD.request_sha256
               OR NEW.source_url IS DISTINCT FROM OLD.source_url
               OR NEW.observed_at IS DISTINCT FROM OLD.observed_at
               OR NEW.received_at IS DISTINCT FROM OLD.received_at
               OR NEW.body_sha256 IS DISTINCT FROM OLD.body_sha256
               OR NEW.facts IS DISTINCT FROM OLD.facts
               OR NEW.flowtracer_snapshot_id IS DISTINCT FROM OLD.flowtracer_snapshot_id
               OR NEW.flowtracer_raw_item_id IS DISTINCT FROM OLD.flowtracer_raw_item_id
               OR NEW.extractor_version IS DISTINCT FROM OLD.extractor_version
               OR NEW.quality_score IS DISTINCT FROM OLD.quality_score THEN
                RAISE EXCEPTION 'observation evidence columns are immutable after ingress'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER observation_immutability_trg
            BEFORE UPDATE OR DELETE ON {SCHEMA}.observation
            FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.enforce_observation_immutability();
        """
    )

    op.create_table(
        "event_alias",
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("external_key", sa.String(length=256), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("first_observation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("source_id", "external_key", name="pk_event_alias"),
        sa.ForeignKeyConstraint(["event_id"], [f"{SCHEMA}.event.id"], name="fk_event_alias_event"),
        sa.ForeignKeyConstraint(
            ["first_observation_id", "source_id", "external_key"],
            [
                f"{SCHEMA}.observation.id",
                f"{SCHEMA}.observation.source_id",
                f"{SCHEMA}.observation.external_key",
            ],
            name="fk_event_alias_obs_source_extkey",
        ),
        sa.ForeignKeyConstraint(
            ["first_observation_id", "event_id"],
            [f"{SCHEMA}.observation.id", f"{SCHEMA}.observation.event_id"],
            name="fk_event_alias_obs_event",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_event_alias_event", "event_alias", ["event_id"], schema=SCHEMA)

    op.create_table(
        "event_revision",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column(
            "activity_category",
            sa.String(length=40),
            server_default=sa.text("'other'"),
            nullable=False,
        ),
        sa.Column("lifecycle", sa.String(length=20), nullable=False),
        sa.Column("parent_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("organizer", sa.String(length=300), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("time_zone", sa.String(length=128), nullable=True),
        sa.Column("booking_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("booking_channel", sa.String(length=500), nullable=True),
        sa.Column("booking_url", sa.String(length=2048), nullable=True),
        sa.Column("team", sa.String(length=32), nullable=True),
        sa.Column("summary", sa.String(length=2000), nullable=True),
        sa.Column("cover_title", sa.String(length=120), nullable=True),
        sa.Column("edition", sa.String(length=80), nullable=True),
        sa.Column("accent_hex", sa.CHAR(length=6), nullable=True),
        sa.Column("poster_url", sa.String(length=2048), nullable=True),
        sa.Column("announced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("price_min", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("price_max", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("currency", sa.CHAR(length=3), nullable=True),
        sa.Column("price_label", sa.String(length=160), nullable=True),
        sa.Column("primary_observation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_by", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("event_id", "revision", name="pk_event_revision"),
        sa.ForeignKeyConstraint(
            ["event_id"], [f"{SCHEMA}.event.id"], name="fk_event_revision_event"
        ),
        sa.ForeignKeyConstraint(
            ["parent_event_id"], [f"{SCHEMA}.event.id"], name="fk_event_revision_parent"
        ),
        sa.ForeignKeyConstraint(
            ["primary_observation_id", "event_id"],
            [f"{SCHEMA}.observation.id", f"{SCHEMA}.observation.event_id"],
            name="fk_event_revision_primary_obs",
        ),
        sa.CheckConstraint("revision > 0", name="ck_event_revision_positive"),
        sa.CheckConstraint(
            "kind IN ('race_weekend', 'popup', 'merch_drop', 'watch_party', 'other')",
            name="ck_event_revision_kind_enum",
        ),
        sa.CheckConstraint(
            "activity_category IN ("
            "'driver_appearance', 'team_fan_event', 'sponsor_activation', "
            "'popup_store', 'f1_exhibition', 'f1_arcade_event', "
            "'themed_exhibition_collab', 'race_weekend', 'other')",
            name="ck_event_revision_activity_category_enum",
        ),
        sa.CheckConstraint(
            "lifecycle IN ('scheduled', 'postponed', 'cancelled', 'completed')",
            name="ck_event_revision_lifecycle_enum",
        ),
        sa.CheckConstraint("btrim(title) <> ''", name="ck_event_revision_title_nonblank"),
        sa.CheckConstraint(
            "organizer IS NULL OR btrim(organizer) <> ''",
            name="ck_event_revision_organizer_nonblank",
        ),
        sa.CheckConstraint(
            "team IS NULL OR team IN ("
            "'mercedes', 'ferrari', 'mclaren', 'redbull', 'aston_martin', "
            "'alpine', 'williams', 'rb', 'haas', 'audi', 'cadillac', 'f1_official')",
            name="ck_event_revision_team_enum",
        ),
        sa.CheckConstraint(
            "summary IS NULL OR btrim(summary) <> ''",
            name="ck_event_revision_summary_nonblank",
        ),
        sa.CheckConstraint(
            "cover_title IS NULL OR btrim(cover_title) <> ''",
            name="ck_event_revision_cover_title_nonblank",
        ),
        sa.CheckConstraint(
            "edition IS NULL OR btrim(edition) <> ''",
            name="ck_event_revision_edition_nonblank",
        ),
        sa.CheckConstraint(
            r"accent_hex IS NULL OR accent_hex ~ '^[0-9A-Fa-f]{6}$'",
            name="ck_event_revision_accent_hex",
        ),
        sa.CheckConstraint(
            "poster_url IS NULL OR poster_url LIKE 'https://%'",
            name="ck_event_revision_poster_url_https",
        ),
        sa.CheckConstraint(
            "booking_url IS NULL OR booking_url LIKE 'https://%'",
            name="ck_event_revision_booking_url_https",
        ),
        sa.CheckConstraint(
            "latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)",
            name="ck_event_revision_latitude_bounds",
        ),
        sa.CheckConstraint(
            "longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)",
            name="ck_event_revision_longitude_bounds",
        ),
        sa.CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)",
            name="ck_event_revision_paired_coordinates",
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR (start_date IS NOT NULL AND end_date >= start_date)",
            name="ck_event_revision_date_order",
        ),
        sa.CheckConstraint(
            "ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at)",
            name="ck_event_revision_instant_order",
        ),
        sa.CheckConstraint(
            r"time_zone IS NULL OR (btrim(time_zone) <> '' "
            r"AND time_zone ~ '^[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$')",
            name="ck_event_revision_timezone_iana",
        ),
        sa.CheckConstraint(
            "price_min IS NULL OR price_min >= 0",
            name="ck_event_revision_price_min_nonneg",
        ),
        sa.CheckConstraint(
            "price_max IS NULL OR price_max >= 0",
            name="ck_event_revision_price_max_nonneg",
        ),
        sa.CheckConstraint(
            "price_min IS NULL OR price_max IS NULL OR price_min <= price_max",
            name="ck_event_revision_price_order",
        ),
        sa.CheckConstraint(
            r"currency IS NULL OR currency ~ '^[A-Z]{3}$'",
            name="ck_event_revision_currency_iso4217",
        ),
        sa.CheckConstraint(
            "(price_min IS NULL AND price_max IS NULL) OR currency IS NOT NULL",
            name="ck_event_revision_price_requires_currency",
        ),
        sa.CheckConstraint(
            "price_label IS NULL OR btrim(price_label) <> ''",
            name="ck_event_revision_price_label_nonblank",
        ),
        sa.CheckConstraint(
            "parent_event_id IS NULL OR (parent_event_id <> event_id AND kind <> 'race_weekend')",
            name="ck_event_revision_parent_hierarchy",
        ),
        sa.CheckConstraint("btrim(decided_by) <> ''", name="ck_event_revision_decided_by_nonblank"),
        sa.CheckConstraint("btrim(reason) <> ''", name="ck_event_revision_reason_nonblank"),
        schema=SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_event_revision_published ON {SCHEMA}.event_revision "
        "(published_at DESC, event_id)"
    )
    op.create_index(
        "ix_event_revision_team_kind",
        "event_revision",
        ["team", "kind"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("team IS NOT NULL"),
    )
    op.create_index(
        "ix_event_revision_category_lifecycle",
        "event_revision",
        ["activity_category", "lifecycle"],
        unique=False,
        schema=SCHEMA,
    )

    op.execute(
        f"""
        CREATE FUNCTION {SCHEMA}.forbid_revision_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'event_revision is append-only (% forbidden)', TG_OP
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER event_revision_append_only_trg
            BEFORE UPDATE OR DELETE ON {SCHEMA}.event_revision
            FOR EACH ROW EXECUTE FUNCTION {SCHEMA}.forbid_revision_mutation();
        """
    )

    op.execute(
        f"""
        ALTER TABLE {SCHEMA}.event
            ADD CONSTRAINT event_current_revision_fk
            FOREIGN KEY (id, current_revision)
            REFERENCES {SCHEMA}.event_revision (event_id, revision)
            DEFERRABLE INITIALLY DEFERRED;
        """
    )

    op.create_table(
        "supporting_observation",
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("observation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.PrimaryKeyConstraint("event_id", "revision", "observation_id", name="pk_supporting_obs"),
        sa.ForeignKeyConstraint(
            ["observation_id", "event_id"],
            [f"{SCHEMA}.observation.id", f"{SCHEMA}.observation.event_id"],
            name="fk_supporting_obs_event",
        ),
        sa.ForeignKeyConstraint(
            ["event_id", "revision"],
            [f"{SCHEMA}.event_revision.event_id", f"{SCHEMA}.event_revision.revision"],
            name="fk_supporting_obs_revision",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "resolution_review_task",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("observation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "candidate_event_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("conflict_code", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'open'"), nullable=False),
        sa.Column("resolved_event_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("resolved_by", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_resolution_review_task"),
        sa.UniqueConstraint("observation_id", name="uq_review_task_observation"),
        sa.ForeignKeyConstraint(
            ["observation_id"], [f"{SCHEMA}.observation.id"], name="fk_review_task_obs"
        ),
        sa.ForeignKeyConstraint(
            ["resolved_event_id"], [f"{SCHEMA}.event.id"], name="fk_review_task_resolved_event"
        ),
        sa.CheckConstraint(
            "array_position(candidate_event_ids, NULL) IS NULL",
            name="ck_review_task_candidates_nonnull",
        ),
        sa.CheckConstraint("btrim(conflict_code) <> ''", name="ck_review_task_conflict_nonblank"),
        sa.CheckConstraint(
            "status IN ('open', 'resolved_linked', 'resolved_created', 'resolved_rejected')",
            name="ck_review_task_status_enum",
        ),
        sa.CheckConstraint(
            "(status IN ('resolved_linked', 'resolved_created')) = (resolved_event_id IS NOT NULL)",
            name="ck_review_task_resolved_event_link",
        ),
        sa.CheckConstraint(
            "(status = 'open') = "
            "(resolved_at IS NULL AND resolved_by IS NULL AND resolution_note IS NULL)",
            name="ck_review_task_open_null_audit",
        ),
        sa.CheckConstraint(
            "status = 'open' OR ("
            "nullif(btrim(resolved_by), '') IS NOT NULL "
            "AND resolved_at IS NOT NULL "
            "AND nullif(btrim(resolution_note), '') IS NOT NULL)",
            name="ck_review_task_resolved_audit",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_resolution_review_open",
        "resolution_review_task",
        ["created_at", "id"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'open'"),
    )

    op.create_table(
        "source_fetch_failure",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("signal_code", sa.String(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_fetch_failure"),
        sa.ForeignKeyConstraint(
            ["source_id"], [f"{SCHEMA}.source.id"], name="fk_fetch_failure_source"
        ),
        sa.CheckConstraint("btrim(signal_code) <> ''", name="ck_fetch_failure_signal_nonblank"),
        schema=SCHEMA,
    )
    op.execute(
        f"CREATE INDEX ix_source_fetch_failure_source_time ON {SCHEMA}.source_fetch_failure "
        "(source_id, occurred_at DESC)"
    )


def downgrade() -> None:
    op.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
