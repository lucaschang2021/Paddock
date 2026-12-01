-- Run after paddock.sql in a disposable database. All fixture writes roll back.
BEGIN;
SET LOCAL search_path TO paddock, pg_catalog;
DO $checks$
DECLARE
    first_event uuid := gen_random_uuid();
    second_event uuid := gen_random_uuid();
    first_evidence uuid;
    second_evidence uuid;
BEGIN
    INSERT INTO source (id, publisher) VALUES ('fixture-calendar', 'SQL regression fixture');
    INSERT INTO event (id) VALUES (first_event), (second_event);
    INSERT INTO observation (source_id, external_key, idempotency_key, request_sha256, source_url,
                             observed_at, body_sha256, facts, state, event_id, decided_by, decided_at, decision_note)
    VALUES ('fixture-calendar', 'race-a', 'retry-a', repeat('a', 64), 'https://example.invalid/calendar',
            now(), repeat('b', 64), '{}', 'applied', first_event, 'fixture', now(), 'initial fixture')
    RETURNING id INTO first_evidence;
    INSERT INTO observation (source_id, external_key, idempotency_key, request_sha256, source_url,
                             observed_at, body_sha256, facts, state, event_id, decided_by, decided_at, decision_note)
    VALUES ('fixture-calendar', 'race-b', 'retry-b', repeat('c', 64), 'https://example.invalid/calendar',
            now(), repeat('d', 64), '{}', 'applied', second_event, 'fixture', now(), 'initial fixture')
    RETURNING id INTO second_evidence;
    INSERT INTO event_alias VALUES ('fixture-calendar', 'race-a', first_event, first_evidence);
    INSERT INTO event_revision (event_id, revision, kind, lifecycle, title, start_date, end_date,
                                primary_observation_id, decided_by, reason)
    VALUES (first_event, 1, 'race_weekend', 'scheduled', 'Fixture A', '2026-12-04', '2026-12-06',
            first_evidence, 'fixture', 'published locally'),
           (second_event, 1, 'watch_party', 'scheduled', 'Fixture B', NULL, NULL,
            second_evidence, 'fixture', 'published locally');
    SET CONSTRAINTS ALL IMMEDIATE;
    BEGIN
        UPDATE observation SET idempotency_key = 'retry-a' WHERE id = second_evidence;
        RAISE EXCEPTION 'Duplicate source retry key accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO event_alias VALUES ('fixture-calendar', 'race-b', first_event, second_evidence);
        RAISE EXCEPTION 'Alias used evidence from another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE event_revision SET primary_observation_id = second_evidence WHERE event_id = first_event;
        RAISE EXCEPTION 'Revision used evidence from another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO supporting_observation VALUES (first_event, 1, second_evidence);
        RAISE EXCEPTION 'Supporting evidence used another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE event_revision SET end_date = start_date - 1 WHERE event_id = first_event;
        RAISE EXCEPTION 'Reversed calendar range accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE event_revision SET ends_at = now() WHERE event_id = second_event;
        RAISE EXCEPTION 'Orphan occurrence end accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE observation SET state = 'rejected' WHERE id = first_evidence;
        RAISE EXCEPTION 'Rejected observation retained a published event';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE event SET current_revision = 2 WHERE id = first_event;
        RAISE EXCEPTION 'Pointer to missing revision accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
END
$checks$;
ROLLBACK;
