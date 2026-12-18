-- Run after paddock-schema-v1.1.sql in a disposable PostgreSQL 16 database.
-- Validates valid v1.1 race_weekend + satellite DropEvent writes and refuses
-- invalid idempotency, referential, geospatial, pricing, hierarchy, review-queue,
-- and append-only/immutability mutations. All fixture writes roll back.
BEGIN;
SET LOCAL search_path TO paddock_v1_1, pg_catalog;

DO $checks_v1_1$
DECLARE
    race_event uuid := gen_random_uuid();
    popup_event uuid := gen_random_uuid();
    orphan_event uuid := gen_random_uuid();
    race_obs uuid;
    popup_obs uuid;
    review_obs uuid;
BEGIN
    INSERT INTO source (
        id, publisher, tier, source_type, recommended_mode, allowed_hosts, poll_interval_minutes, enabled
    ) VALUES
        ('fia-f1-calendar', 'Federation Internationale de l''Automobile', 1, 'url', 'native_static',
         ARRAY['www.fia.com'], 360, true),
        ('mercedes-team-events', 'Mercedes-AMG PETRONAS Formula One Team', 4, 'url', 'native_static',
         ARRAY['www.mercedesamgf1.com', 'shop.mercedesamgf1.com'], 360, true);

    INSERT INTO event (id, parent_event_id, current_revision)
    VALUES
        (race_event, NULL, 1),
        (popup_event, race_event, 1);

    INSERT INTO observation (
        source_id, external_key, idempotency_key, request_sha256, source_url,
        observed_at, body_sha256, flowtracer_snapshot_id, flowtracer_raw_item_id,
        extractor_version, quality_score, facts, state, event_id, decided_by, decided_at, decision_note
    ) VALUES (
        'fia-f1-calendar', 'f1-2026-abu-dhabi', 'idem-fia-001', repeat('a', 64),
        'https://www.fia.com/news/fia-and-formula-1-announce-2026-calendar',
        '2026-12-01T06:01:23.6944965Z',
        '169b579735e4f812de9b481fcb91bca4cccc856b19eafc9c1db62c762f1f6784',
        NULL, NULL, 'scrapling-0.4.15', 0.9400,
        '{"kind":"race_weekend","title":"2026 Abu Dhabi Grand Prix"}'::jsonb,
        'applied', race_event, 'resolver-v1.1', now(), 'authoritative tier-1 schedule'
    ) RETURNING id INTO race_obs;

    INSERT INTO observation (
        source_id, external_key, idempotency_key, request_sha256, source_url,
        observed_at, body_sha256, flowtracer_snapshot_id, flowtracer_raw_item_id,
        extractor_version, quality_score, facts, state, event_id, decided_by, decided_at, decision_note
    ) VALUES (
        'mercedes-team-events', 'mercedes-2026-shanghai-popup', 'idem-merc-001', repeat('b', 64),
        'https://www.mercedesamgf1.com/news/shanghai-fan-popup-2026',
        '2026-03-08T04:15:00Z', repeat('c', 64),
        gen_random_uuid(), gen_random_uuid(), 'static-extractor-v1', 0.8265,
        '{"kind":"popup","title":"Mercedes-AMG Shanghai Popup","team":"mercedes"}'::jsonb,
        'applied', popup_event, 'resolver-v1.1', now(), 'linked satellite popup'
    ) RETURNING id INTO popup_obs;

    INSERT INTO observation (
        source_id, external_key, idempotency_key, request_sha256, source_url,
        observed_at, body_sha256, facts, state, event_id, decided_by, decided_at, decision_note
    ) VALUES (
        'mercedes-team-events', 'ambiguous-shanghai-watch', 'idem-merc-review-001', repeat('d', 64),
        'https://www.mercedesamgf1.com/news/shanghai-watch-2026',
        now(), repeat('e', 64),
        '{"kind":"watch_party","title":"Shanghai Watch Night"}'::jsonb,
        'needs_review', NULL, 'resolver-v1.1', now(), 'date overlap requires manual review'
    ) RETURNING id INTO review_obs;

    INSERT INTO resolution_review_task (observation_id, candidate_event_ids, conflict_code)
    VALUES (review_obs, ARRAY[popup_event], 'ambiguous_fan_event');

    INSERT INTO event_alias (source_id, external_key, event_id, first_observation_id)
    VALUES
        ('fia-f1-calendar', 'f1-2026-abu-dhabi', race_event, race_obs),
        ('mercedes-team-events', 'mercedes-2026-shanghai-popup', popup_event, popup_obs);

    INSERT INTO event_revision (
        event_id, revision, kind, lifecycle, parent_event_id, team, title,
        summary, cover_title, edition, accent_hex, poster_url, location,
        latitude, longitude, start_date, end_date, starts_at, ends_at,
        time_zone, announced_at, booking_at, booking_channel,
        price_min, price_max, currency, price_display_label,
        primary_observation_id, decided_by, reason
    ) VALUES
        (
            race_event, 1, 'race_weekend', 'scheduled', NULL, 'f1_official',
            '2026 Abu Dhabi Grand Prix',
            'Season finale at Yas Marina Circuit.', e'Yas\nFinale', 'ABU DHABI',
            'E10600', NULL, 'Yas Marina, Abu Dhabi',
            24.4672, 54.6031, '2026-12-04', '2026-12-06', NULL, NULL,
            'Asia/Dubai', '2025-06-10T09:00:00Z', NULL, NULL,
            NULL, NULL, NULL, NULL,
            race_obs, 'resolver-v1.1', 'initial publication'
        ),
        (
            popup_event, 1, 'popup', 'scheduled', race_event, 'mercedes',
            '梅赛德斯-AMG 上海站快闪',
            '银箭展车驶入静安。', e'Silver\nArrows', 'SHANGHAI',
            '00D2BE', 'https://cdn.paddock.example/posters/silver-arrows.jpg',
            '上海 · 静安大悦城南座 3F',
            31.2446, 121.4728, '2026-03-13', '2026-03-15',
            '2026-03-13T10:00:00+08:00', '2026-03-15T21:30:00+08:00',
            'Asia/Shanghai', '2026-03-08T04:00:00Z', '2026-03-10T12:00:00+08:00',
            '微信小程序：静安大悦城',
            0.00, 0.00, 'CNY', 'CNY 0.00 · 免费预约',
            popup_obs, 'resolver-v1.1', 'initial publication'
        );

    INSERT INTO supporting_observation (event_id, revision, observation_id)
    VALUES (race_event, 1, race_obs), (popup_event, 1, popup_obs);

    SET CONSTRAINTS ALL IMMEDIATE;

    -- 1. Duplicate (source_id, idempotency_key) must fail.
    BEGIN
        INSERT INTO observation (
            source_id, external_key, idempotency_key, request_sha256, source_url,
            observed_at, body_sha256, facts
        ) VALUES (
            'fia-f1-calendar', 'f1-2026-bahrain', 'idem-fia-001', repeat('1', 64),
            'https://www.fia.com/news/bahrain', now(), repeat('2', 64), '{}'::jsonb
        );
        RAISE EXCEPTION 'Duplicate source idempotency key accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;

    -- 2. Alias cross-event evidence must fail.
    BEGIN
        INSERT INTO event_alias (source_id, external_key, event_id, first_observation_id)
        VALUES ('mercedes-team-events', 'cross-alias', race_event, popup_obs);
        RAISE EXCEPTION 'Alias used evidence from another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 3. Revision cross-event primary evidence must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title,
            primary_observation_id, decided_by, reason
        ) VALUES (
            race_event, 2, 'race_weekend', 'scheduled', 'Cross Evidence Race',
            popup_obs, 'fixture', 'illegal cross-event evidence'
        );
        RAISE EXCEPTION 'Revision used primary evidence from another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 4. Supporting observation from another event must fail.
    BEGIN
        INSERT INTO supporting_observation VALUES (race_event, 1, popup_obs);
        RAISE EXCEPTION 'Supporting evidence used another event';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 5. Reversed calendar date range must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, start_date, end_date,
            primary_observation_id, decided_by, reason
        ) VALUES (
            race_event, 2, 'race_weekend', 'scheduled', 'Bad Dates', '2026-12-06', '2026-12-04',
            race_obs, 'fixture', 'reversed dates'
        );
        RAISE EXCEPTION 'Reversed calendar range accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 6. Orphan ends_at without starts_at must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, ends_at,
            primary_observation_id, decided_by, reason
        ) VALUES (
            popup_event, 2, 'popup', 'scheduled', 'Orphan End', now(),
            popup_obs, 'fixture', 'orphan ends_at'
        );
        RAISE EXCEPTION 'Orphan occurrence end accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 7. Latitude out of [-90, 90] must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, latitude, longitude,
            primary_observation_id, decided_by, reason
        ) VALUES (
            popup_event, 2, 'popup', 'scheduled', 'Invalid Lat', 91.2, 121.4,
            popup_obs, 'fixture', 'latitude out of range'
        );
        RAISE EXCEPTION 'Out-of-range latitude accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 8. Unpaired coordinates (latitude without longitude) must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, latitude, longitude,
            primary_observation_id, decided_by, reason
        ) VALUES (
            popup_event, 2, 'popup', 'scheduled', 'Unpaired Coord', 31.2, NULL,
            popup_obs, 'fixture', 'missing longitude'
        );
        RAISE EXCEPTION 'Unpaired coordinate accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 9. Inverted price range (price_min > price_max) must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, price_min, price_max, currency,
            primary_observation_id, decided_by, reason
        ) VALUES (
            popup_event, 2, 'popup', 'scheduled', 'Inverted Price', 200.00, 100.00, 'CNY',
            popup_obs, 'fixture', 'price_min > price_max'
        );
        RAISE EXCEPTION 'Inverted price range accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 10. Numeric price without ISO-4217 currency must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, title, price_min, price_max, currency,
            primary_observation_id, decided_by, reason
        ) VALUES (
            popup_event, 2, 'popup', 'scheduled', 'Missing Currency', 50.00, 50.00, NULL,
            popup_obs, 'fixture', 'missing currency'
        );
        RAISE EXCEPTION 'Numeric price without currency accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 11. race_weekend with parent_event_id must fail.
    BEGIN
        INSERT INTO event_revision (
            event_id, revision, kind, lifecycle, parent_event_id, title,
            primary_observation_id, decided_by, reason
        ) VALUES (
            race_event, 2, 'race_weekend', 'scheduled', popup_event, 'Nested Race Weekend',
            race_obs, 'fixture', 'race_weekend cannot have parent'
        );
        RAISE EXCEPTION 'Nested race_weekend parent_event_id accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 12. Self-parenting event must fail.
    BEGIN
        INSERT INTO event (id, parent_event_id, current_revision)
        VALUES (orphan_event, orphan_event, 1);
        RAISE EXCEPTION 'Self-parenting event accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 13. Rejected observation retaining non-null event_id must fail.
    BEGIN
        UPDATE observation SET state = 'rejected' WHERE id = race_obs;
        RAISE EXCEPTION 'Rejected observation retained a published event';
    EXCEPTION WHEN check_violation THEN NULL;
    END;

    -- 14. Pointer to missing current_revision must fail.
    BEGIN
        UPDATE event SET current_revision = 99 WHERE id = race_event;
        RAISE EXCEPTION 'Pointer to missing revision accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;

    -- 15. Append-only event_revision mutation must fail with SQLSTATE 55000.
    BEGIN
        UPDATE event_revision SET title = 'Mutated In Place' WHERE event_id = race_event AND revision = 1;
        RAISE EXCEPTION 'In-place event_revision mutation accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN NULL;
    END;

    -- 16. Immutable observation evidence mutation must fail with SQLSTATE 55000.
    BEGIN
        UPDATE observation SET body_sha256 = repeat('f', 64) WHERE id = race_obs;
        RAISE EXCEPTION 'Immutable observation body_sha256 mutation accepted';
    EXCEPTION WHEN SQLSTATE '55000' THEN NULL;
    END;

    -- 17. Resolved review task without resolved_event_id must fail.
    BEGIN
        UPDATE resolution_review_task
        SET status = 'resolved_linked',
            resolved_by = 'reviewer',
            resolved_at = now(),
            resolution_note = 'missing event link'
        WHERE observation_id = review_obs;
        RAISE EXCEPTION 'resolved_linked review task without resolved_event_id accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END
$checks_v1_1$;

ROLLBACK;
