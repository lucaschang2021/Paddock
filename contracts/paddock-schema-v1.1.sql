-- Sprint 001 reconciled PostgreSQL 16 schema (v1.1) for Paddock Event Radar.
-- Coexists cleanly alongside the baseline `paddock` (v1.0) namespace.
-- Execute once on an empty test database. Production requires a reviewed migration.
BEGIN;
CREATE SCHEMA paddock_v1_1;
SET LOCAL search_path TO paddock_v1_1, pg_catalog;

CREATE TYPE event_kind AS ENUM ('race_weekend', 'popup', 'merch_drop', 'watch_party', 'other');
CREATE TYPE event_lifecycle AS ENUM ('scheduled', 'postponed', 'cancelled', 'completed');
CREATE TYPE resolution AS ENUM ('pending', 'needs_review', 'applied', 'rejected');
CREATE TYPE team_livery AS ENUM (
    'mercedes',
    'ferrari',
    'mclaren',
    'redbull',
    'aston_martin',
    'alpine',
    'williams',
    'rb',
    'haas',
    'audi',
    'cadillac',
    'f1_official'
);
CREATE TYPE source_kind AS ENUM ('url', 'rss', 'api');
CREATE TYPE acquisition_mode_recommendation AS ENUM (
    'native_static',
    'official_json_api',
    'wp3_dynamic_candidate'
);
CREATE TYPE review_task_status AS ENUM (
    'open',
    'resolved_linked',
    'resolved_created',
    'resolved_rejected'
);

CREATE DOMAIN sha256 AS text CHECK (VALUE ~ '^[a-f0-9]{64}$');
CREATE DOMAIN hex_color AS char(6) CHECK (VALUE ~ '^[0-9A-Fa-f]{6}$');
CREATE DOMAIN iso_currency AS char(3) CHECK (VALUE ~ '^[A-Z]{3}$');

-- Curated F1 intelligence source registry with tier precedence and URL host scope.
CREATE TABLE source (
    id text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9-]{0,63}$'),
    publisher text NOT NULL CHECK (btrim(publisher) <> ''),
    tier smallint NOT NULL DEFAULT 3 CHECK (tier BETWEEN 1 AND 5),
    source_type source_kind NOT NULL DEFAULT 'url',
    recommended_mode acquisition_mode_recommendation NOT NULL DEFAULT 'native_static',
    allowed_hosts text[] NOT NULL CHECK (
        cardinality(allowed_hosts) >= 1
        AND array_position(allowed_hosts, NULL) IS NULL
        AND array_position(allowed_hosts, '') IS NULL
    ),
    poll_interval_minutes integer NOT NULL DEFAULT 60
        CHECK (poll_interval_minutes BETWEEN 15 AND 10080),
    authority_scope text,
    external_key_rule text,
    enabled boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Canonical public event identity. Satellite popups/watch_parties/merch_drops
-- may reference their parent race_weekend via parent_event_id.
CREATE TABLE event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_event_id uuid REFERENCES event(id) ON DELETE RESTRICT,
    current_revision integer NOT NULL DEFAULT 1 CHECK (current_revision > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (parent_event_id IS NULL OR parent_event_id <> id)
);
CREATE INDEX event_parent_idx ON event (parent_event_id)
    WHERE parent_event_id IS NOT NULL;

-- Immutable source evidence record with source-scoped idempotency fencing
-- and optional FlowTracer ACQ-1F snapshot / RawItem provenance links.
CREATE TABLE observation (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id text NOT NULL REFERENCES source(id),
    external_key varchar(256) NOT NULL CHECK (btrim(external_key) <> ''),
    idempotency_key varchar(128) NOT NULL CHECK (btrim(idempotency_key) <> ''),
    request_sha256 sha256 NOT NULL,
    source_url varchar(2048) NOT NULL CHECK (source_url LIKE 'https://%'),
    observed_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    body_sha256 sha256 NOT NULL,
    flowtracer_snapshot_id uuid,
    flowtracer_raw_item_id uuid,
    extractor_version varchar(40)
        CHECK (extractor_version IS NULL OR btrim(extractor_version) <> ''),
    quality_score numeric(5, 4)
        CHECK (quality_score IS NULL OR (quality_score >= 0 AND quality_score <= 1)),
    facts jsonb NOT NULL CHECK (jsonb_typeof(facts) = 'object'),
    state resolution NOT NULL DEFAULT 'pending',
    event_id uuid REFERENCES event(id),
    decision_note text,
    decided_by text,
    decided_at timestamptz,
    UNIQUE (source_id, idempotency_key),
    UNIQUE (id, source_id, external_key),
    UNIQUE (id, event_id),
    CHECK ((state = 'applied') = (event_id IS NOT NULL)),
    CHECK (
        state = 'pending'
        OR (
            nullif(btrim(decided_by), '') IS NOT NULL
            AND decided_at IS NOT NULL
            AND nullif(btrim(decision_note), '') IS NOT NULL
        )
    )
);
CREATE INDEX observation_work ON observation (received_at, id)
    WHERE state IN ('pending', 'needs_review');
CREATE INDEX observation_history ON observation (source_id, external_key, observed_at DESC);
CREATE INDEX observation_flowtracer_snapshot_idx ON observation (flowtracer_snapshot_id)
    WHERE flowtracer_snapshot_id IS NOT NULL;

CREATE FUNCTION enforce_observation_immutability() RETURNS trigger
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
       OR NEW.flowtracer_snapshot_id IS DISTINCT FROM OLD.flowtracer_snapshot_id
       OR NEW.flowtracer_raw_item_id IS DISTINCT FROM OLD.flowtracer_raw_item_id
       OR NEW.extractor_version IS DISTINCT FROM OLD.extractor_version
       OR NEW.quality_score IS DISTINCT FROM OLD.quality_score
       OR NEW.facts IS DISTINCT FROM OLD.facts THEN
        RAISE EXCEPTION 'observation evidence columns are immutable after ingress'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER observation_immutability_trg
    BEFORE UPDATE OR DELETE ON observation
    FOR EACH ROW EXECUTE FUNCTION enforce_observation_immutability();

CREATE TABLE event_alias (
    source_id text NOT NULL,
    external_key varchar(256) NOT NULL,
    event_id uuid NOT NULL REFERENCES event(id),
    first_observation_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source_id, external_key),
    FOREIGN KEY (first_observation_id, source_id, external_key)
        REFERENCES observation (id, source_id, external_key),
    FOREIGN KEY (first_observation_id, event_id)
        REFERENCES observation (id, event_id)
);
CREATE INDEX event_alias_event_idx ON event_alias (event_id);

-- Append-only public revision ledger backing both v1.0 readers and iOS 26 DropEvent.
CREATE TABLE event_revision (
    event_id uuid NOT NULL REFERENCES event(id),
    revision integer NOT NULL CHECK (revision > 0),
    kind event_kind NOT NULL,
    lifecycle event_lifecycle NOT NULL,
    parent_event_id uuid REFERENCES event(id),
    team team_livery,
    title varchar(300) NOT NULL CHECK (btrim(title) <> ''),
    summary varchar(2000) CHECK (summary IS NULL OR btrim(summary) <> ''),
    cover_title varchar(120) CHECK (cover_title IS NULL OR btrim(cover_title) <> ''),
    edition varchar(80) CHECK (edition IS NULL OR btrim(edition) <> ''),
    accent_hex hex_color,
    poster_url varchar(2048) CHECK (poster_url IS NULL OR poster_url LIKE 'https://%'),
    location varchar(500),
    latitude double precision
        CHECK (latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)),
    longitude double precision
        CHECK (longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)),
    start_date date,
    end_date date,
    starts_at timestamptz,
    ends_at timestamptz,
    time_zone varchar(128) CHECK (
        time_zone IS NULL
        OR (
            btrim(time_zone) <> ''
            AND time_zone ~ '^[A-Za-z0-9_+.-]+(/[A-Za-z0-9_+.-]+)*$'
        )
    ),
    announced_at timestamptz,
    booking_at timestamptz,
    booking_channel varchar(500),
    price_min numeric(12, 2) CHECK (price_min IS NULL OR price_min >= 0),
    price_max numeric(12, 2) CHECK (price_max IS NULL OR price_max >= 0),
    currency iso_currency,
    price_display_label varchar(160)
        CHECK (price_display_label IS NULL OR btrim(price_display_label) <> ''),
    primary_observation_id uuid NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    decided_by text NOT NULL CHECK (btrim(decided_by) <> ''),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    PRIMARY KEY (event_id, revision),
    FOREIGN KEY (primary_observation_id, event_id)
        REFERENCES observation (id, event_id),
    CHECK (parent_event_id IS NULL OR (parent_event_id <> event_id AND kind <> 'race_weekend')),
    CHECK ((latitude IS NULL) = (longitude IS NULL)),
    CHECK (end_date IS NULL OR (start_date IS NOT NULL AND end_date >= start_date)),
    CHECK (ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at)),
    CHECK (price_min IS NULL OR price_max IS NULL OR price_min <= price_max),
    CHECK ((price_min IS NULL AND price_max IS NULL) OR currency IS NOT NULL)
);
CREATE INDEX event_revision_published_idx ON event_revision (published_at DESC, event_id);
CREATE INDEX event_revision_team_kind_idx ON event_revision (team, kind)
    WHERE team IS NOT NULL;

CREATE FUNCTION forbid_revision_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'event_revision is append-only (% forbidden)', TG_OP
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER event_revision_append_only_trg
    BEFORE UPDATE OR DELETE ON event_revision
    FOR EACH ROW EXECUTE FUNCTION forbid_revision_mutation();

ALTER TABLE event ADD CONSTRAINT event_current_revision_fk
    FOREIGN KEY (id, current_revision)
    REFERENCES event_revision (event_id, revision) DEFERRABLE INITIALLY DEFERRED;

-- Carry forward supporting observations for any retained facts supplied by another source.
CREATE TABLE supporting_observation (
    event_id uuid NOT NULL,
    revision integer NOT NULL,
    observation_id uuid NOT NULL,
    PRIMARY KEY (event_id, revision, observation_id),
    FOREIGN KEY (observation_id, event_id)
        REFERENCES observation (id, event_id),
    FOREIGN KEY (event_id, revision)
        REFERENCES event_revision (event_id, revision)
);

-- Adjudication queue for cross-publisher matches, date shifts without alias,
-- conflicting authorities, or terminal lifecycle reversals.
CREATE TABLE resolution_review_task (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    observation_id uuid NOT NULL UNIQUE REFERENCES observation(id),
    candidate_event_ids uuid[] NOT NULL DEFAULT '{}'
        CHECK (array_position(candidate_event_ids, NULL) IS NULL),
    conflict_code varchar(80) NOT NULL CHECK (btrim(conflict_code) <> ''),
    status review_task_status NOT NULL DEFAULT 'open',
    resolved_event_id uuid REFERENCES event(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    resolved_by text,
    resolved_at timestamptz,
    resolution_note text,
    CHECK ((status IN ('resolved_linked', 'resolved_created')) = (resolved_event_id IS NOT NULL)),
    CHECK (
        (status = 'open')
        = (resolved_at IS NULL AND resolved_by IS NULL AND resolution_note IS NULL)
    ),
    CHECK (
        status = 'open'
        OR (
            nullif(btrim(resolved_by), '') IS NOT NULL
            AND resolved_at IS NOT NULL
            AND nullif(btrim(resolution_note), '') IS NOT NULL
        )
    )
);
CREATE INDEX resolution_review_open_idx ON resolution_review_task (created_at, id)
    WHERE status = 'open';

COMMIT;
