-- Sprint 001 proposed schema for a new PostgreSQL 16 namespace.
-- Execute once on an empty test database. Production needs a reviewed migration.
BEGIN;
CREATE SCHEMA paddock;
SET LOCAL search_path TO paddock, pg_catalog;

CREATE TYPE event_kind AS ENUM ('race_weekend', 'popup', 'merch_drop', 'watch_party', 'other');
CREATE TYPE event_lifecycle AS ENUM ('scheduled', 'postponed', 'cancelled', 'completed');
CREATE TYPE resolution AS ENUM ('pending', 'needs_review', 'applied', 'rejected');
CREATE DOMAIN sha256 AS text CHECK (VALUE ~ '^[a-f0-9]{64}$');

CREATE TABLE source (
    id text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9-]{0,63}$'),
    publisher text NOT NULL CHECK (btrim(publisher) <> ''),
    enabled boolean NOT NULL DEFAULT false
);

-- Grants, terms, URL scope and permitted producers come from the source registry.
-- A canonical event becomes public when its first revision commits.
CREATE TABLE event (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    current_revision integer NOT NULL DEFAULT 1 CHECK (current_revision > 0)
);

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
    CHECK (state = 'pending' OR
           (nullif(btrim(decided_by), '') IS NOT NULL AND decided_at IS NOT NULL AND
            nullif(btrim(decision_note), '') IS NOT NULL))
);
CREATE INDEX observation_work ON observation (received_at, id)
    WHERE state IN ('pending', 'needs_review');
CREATE INDEX observation_history ON observation (source_id, external_key, observed_at DESC);

CREATE TABLE event_alias (
    source_id text NOT NULL,
    external_key varchar(256) NOT NULL,
    event_id uuid NOT NULL REFERENCES event(id),
    first_observation_id uuid NOT NULL,
    PRIMARY KEY (source_id, external_key),
    FOREIGN KEY (first_observation_id, source_id, external_key)
        REFERENCES observation (id, source_id, external_key),
    FOREIGN KEY (first_observation_id, event_id) REFERENCES observation (id, event_id)
);

CREATE TABLE event_revision (
    event_id uuid NOT NULL REFERENCES event(id),
    revision integer NOT NULL CHECK (revision > 0),
    kind event_kind NOT NULL,
    lifecycle event_lifecycle NOT NULL,
    title varchar(300) NOT NULL CHECK (btrim(title) <> ''),
    location varchar(500),
    start_date date,
    end_date date,
    starts_at timestamptz,
    ends_at timestamptz,
    time_zone varchar(128),
    booking_at timestamptz,
    booking_channel varchar(500),
    primary_observation_id uuid NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    decided_by text NOT NULL CHECK (btrim(decided_by) <> ''),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    PRIMARY KEY (event_id, revision),
    FOREIGN KEY (primary_observation_id, event_id) REFERENCES observation (id, event_id),
    CHECK (end_date IS NULL OR (start_date IS NOT NULL AND end_date >= start_date)),
    CHECK (ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at))
);
ALTER TABLE event ADD FOREIGN KEY (id, current_revision)
    REFERENCES event_revision (event_id, revision) DEFERRABLE INITIALLY DEFERRED;

-- Every published revision has at least its primary evidence. Carry forward
-- supporting observations for any retained facts supplied by another source.
CREATE TABLE supporting_observation (
    event_id uuid NOT NULL,
    revision integer NOT NULL,
    observation_id uuid NOT NULL,
    PRIMARY KEY (event_id, revision, observation_id),
    FOREIGN KEY (observation_id, event_id) REFERENCES observation (id, event_id),
    FOREIGN KEY (event_id, revision) REFERENCES event_revision (event_id, revision)
);
COMMIT;
