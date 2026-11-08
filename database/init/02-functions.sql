-- UHAI development schema, part 2 of 3: functions and triggers.
-- Requires 01-schema.sql. Defines the import functions; none is invoked here.
\set ON_ERROR_STOP on
BEGIN;

CREATE OR REPLACE FUNCTION uhai.check_meteo_observation_value()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    variable record;
BEGIN
    SELECT code, valid_min, valid_max INTO STRICT variable
        FROM uhai.meteo_variable WHERE pkid = NEW.fk_meteo_variable;
    IF NEW.value < variable.valid_min OR NEW.value > variable.valid_max THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation',
            MESSAGE = format('Value %s is outside the plausibility bounds of %s', NEW.value, variable.code);
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_meteo_observation_value
    BEFORE INSERT OR UPDATE OF fk_meteo_variable, value ON uhai.meteo_observation
    FOR EACH ROW EXECUTE FUNCTION uhai.check_meteo_observation_value();

-- Text parsing helpers for raw staging values. They return NULL instead of
-- raising, so a malformed field is classified rather than aborting an import.
CREATE OR REPLACE FUNCTION staging.is_absent_measurement(p_text text)
RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT p_text IS NULL OR btrim(p_text) = '' OR lower(btrim(p_text)) = 'null'
$$;
COMMENT ON FUNCTION staging.is_absent_measurement(text) IS 'True for SQL NULL, blank and the literal text NULL: no measurement, never zero';

-- Plain decimal or exponent notation only: NaN, Infinity and text are NULL.
-- The length/exponent limits keep every accepted value inside float8 range.
CREATE OR REPLACE FUNCTION staging.parse_float8(p_text text)
RETURNS float8
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT CASE WHEN length(btrim(p_text)) <= 64
        AND btrim(p_text) ~ '^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]{1,2})?$'
        THEN btrim(p_text)::float8 END
$$;

-- YYYY-MM-DD HH:MM:SS (or T separator, optional fraction) without offset,
-- independent of DateStyle; NULL for any other text or an impossible date.
CREATE OR REPLACE FUNCTION staging.parse_timestamp(p_text text)
RETURNS timestamp
LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
DECLARE
    parts text[];
    y int; mo int; d int; h int; mi int; s numeric;
BEGIN
    parts := regexp_match(btrim(p_text),
        '^([0-9]{4})-([0-9]{2})-([0-9]{2})[ T]([0-9]{2}):([0-9]{2}):([0-9]{2}([.][0-9]{1,6})?)$');
    IF parts IS NULL THEN
        RETURN NULL;
    END IF;
    y := parts[1]::int; mo := parts[2]::int; d := parts[3]::int;
    h := parts[4]::int; mi := parts[5]::int; s := parts[6]::numeric;
    IF y < 1 OR mo NOT BETWEEN 1 AND 12 OR d < 1 OR h > 23 OR mi > 59 OR s >= 60 THEN
        RETURN NULL;
    END IF;
    IF d > extract(day FROM make_date(y, mo, 1) + interval '1 month' - interval '1 day') THEN
        RETURN NULL;
    END IF;
    RETURN make_timestamp(y, mo, d, h, mi, s::float8);
END;
$$;

-- Per-call work tables shared by the source importers (dropped at commit).
-- meteo_import_measurement holds every candidate measurement of the source,
-- including rows outside this run (selected = false), which are used only to
-- detect source rows that disagree on the same station/variable/instant.
CREATE OR REPLACE FUNCTION staging.create_meteo_import_tables()
RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
BEGIN
    DROP TABLE IF EXISTS pg_temp.meteo_import_measurement;
    DROP TABLE IF EXISTS pg_temp.meteo_import_new_station;
    CREATE TEMP TABLE meteo_import_measurement (
        measurement_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        row_ref text NOT NULL,
        selected boolean NOT NULL,
        station_code text NOT NULL,
        station_pkid int4,
        variable_code text NOT NULL,
        context_code text NOT NULL,
        variable_pkid int4,
        context_pkid int4,
        observed_at timestamptz NOT NULL,
        value float8,
        status text CHECK (status IN ('inserted', 'duplicate', 'invalid', 'conflict'))
    ) ON COMMIT DROP;
    CREATE TEMP TABLE meteo_import_new_station (pkid int4 PRIMARY KEY) ON COMMIT DROP;
END;
$$;

-- Classifies and inserts the selected candidate measurements, set-based:
-- invalid (unparsable, non-finite or outside the variable bounds), conflict
-- (source rows disagree, the stored value/context differs, or the station's
-- series already uses another context), duplicate (identical value already
-- stored or repeated in the source) or inserted. Never overwrites.
CREATE OR REPLACE FUNCTION staging.promote_meteo_measurements(
    OUT measurements_inserted bigint, OUT measurements_duplicate bigint,
    OUT measurements_invalid bigint, OUT measurements_conflict bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    UPDATE pg_temp.meteo_import_measurement m SET variable_pkid = v.pkid
        FROM uhai.meteo_variable v WHERE v.code = m.variable_code;
    UPDATE pg_temp.meteo_import_measurement m SET context_pkid = c.pkid
        FROM uhai.meteo_context c WHERE c.code = m.context_code;
    IF EXISTS (SELECT 1 FROM pg_temp.meteo_import_measurement
               WHERE variable_pkid IS NULL OR context_pkid IS NULL) THEN
        RAISE EXCEPTION 'Unknown operational variable or context code; load database/init/03-data.sql';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_temp.meteo_import_measurement
               WHERE selected AND status IS NULL AND station_pkid IS NULL) THEN
        RAISE EXCEPTION 'Selected measurement without a resolved station';
    END IF;
    ANALYZE pg_temp.meteo_import_measurement;

    UPDATE pg_temp.meteo_import_measurement m SET status = 'invalid'
        FROM uhai.meteo_variable v
        WHERE v.pkid = m.variable_pkid AND m.status IS NULL
          AND (m.value IS NULL OR NOT (m.value > '-Infinity'::float8 AND m.value < 'Infinity'::float8)
               OR m.value < v.valid_min OR m.value > v.valid_max);

    -- Source rows (loaded or not) disagreeing on one identity: no row wins.
    UPDATE pg_temp.meteo_import_measurement m SET status = 'conflict'
        FROM (SELECT station_code, variable_pkid, observed_at
              FROM pg_temp.meteo_import_measurement WHERE status IS NULL
              GROUP BY station_code, variable_pkid, observed_at
              HAVING count(DISTINCT value) > 1 OR count(DISTINCT context_pkid) > 1) a
        WHERE m.selected AND m.status IS NULL AND m.station_code = a.station_code
          AND m.variable_pkid = a.variable_pkid AND m.observed_at = a.observed_at;

    UPDATE pg_temp.meteo_import_measurement m
        SET status = CASE WHEN o.value = m.value AND o.fk_meteo_context = m.context_pkid
                          THEN 'duplicate' ELSE 'conflict' END
        FROM uhai.meteo_observation o
        WHERE m.selected AND m.status IS NULL AND o.fk_meteo_station = m.station_pkid
          AND o.fk_meteo_variable = m.variable_pkid AND o.observed_at = m.observed_at;

    -- One context per station/variable series: the stored series (one row
    -- suffices, the rule holds for all of them) and this batch must agree.
    UPDATE pg_temp.meteo_import_measurement m SET status = 'conflict'
        FROM (SELECT s.station_pkid, s.variable_pkid
              FROM (SELECT station_pkid, variable_pkid, min(context_pkid) AS context_pkid,
                           count(DISTINCT context_pkid) AS contexts
                    FROM pg_temp.meteo_import_measurement
                    WHERE selected AND status IS NULL GROUP BY station_pkid, variable_pkid) s
              LEFT JOIN LATERAL (SELECT o.fk_meteo_context FROM uhai.meteo_observation o
                                 WHERE o.fk_meteo_station = s.station_pkid
                                   AND o.fk_meteo_variable = s.variable_pkid LIMIT 1) stored ON true
              WHERE s.contexts > 1 OR stored.fk_meteo_context <> s.context_pkid) bad
        WHERE m.selected AND m.status IS NULL
          AND m.station_pkid = bad.station_pkid AND m.variable_pkid = bad.variable_pkid;

    -- Identical repetitions in the source: insert once, count the rest.
    UPDATE pg_temp.meteo_import_measurement m SET status = 'duplicate'
        FROM (SELECT measurement_id, row_number() OVER (
                  PARTITION BY station_pkid, variable_pkid, observed_at ORDER BY measurement_id) AS rn
              FROM pg_temp.meteo_import_measurement WHERE selected AND status IS NULL) d
        WHERE d.measurement_id = m.measurement_id AND d.rn > 1;

    INSERT INTO uhai.meteo_observation
        (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value, registered_at)
    SELECT station_pkid, variable_pkid, context_pkid, observed_at, value, NULL
    FROM pg_temp.meteo_import_measurement
    WHERE selected AND status IS NULL
    ORDER BY station_pkid, variable_pkid, observed_at;
    UPDATE pg_temp.meteo_import_measurement SET status = 'inserted' WHERE selected AND status IS NULL;

    SELECT count(*) FILTER (WHERE status = 'inserted'), count(*) FILTER (WHERE status = 'duplicate'),
           count(*) FILTER (WHERE status = 'invalid'), count(*) FILTER (WHERE status = 'conflict')
    INTO measurements_inserted, measurements_duplicate, measurements_invalid, measurements_conflict
    FROM pg_temp.meteo_import_measurement WHERE selected;
END;
$$;

-- Removes stations created by this call that received no observation, so
-- invalid or conflicting input never leaves an orphan station. Returns the
-- number of new stations kept.
CREATE OR REPLACE FUNCTION staging.finish_meteo_new_stations()
RETURNS bigint
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    kept bigint;
BEGIN
    DELETE FROM uhai.meteo_station s
        USING pg_temp.meteo_import_new_station n
        WHERE s.pkid = n.pkid
          AND NOT EXISTS (SELECT 1 FROM uhai.meteo_observation o WHERE o.fk_meteo_station = s.pkid);
    SELECT count(*) INTO kept FROM pg_temp.meteo_import_new_station n
        JOIN uhai.meteo_station s ON s.pkid = n.pkid;
    RETURN kept;
END;
$$;

-- Marks a source row loaded only when every available supported measurement
-- in it was inserted or recognized as identical. A row with any invalid or
-- conflicting measurement stays pending, so nothing becomes unrecoverable.
CREATE OR REPLACE FUNCTION staging.complete_meteo_import_rows()
RETURNS TABLE (row_ref text)
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RETURN QUERY
        SELECT m.row_ref FROM pg_temp.meteo_import_measurement m
        WHERE m.selected
        GROUP BY m.row_ref
        HAVING bool_and(m.status IN ('inserted', 'duplicate'));
END;
$$;

-- SIR/MeteoHub source variables with a verified operational meaning.
-- value_uhai = value / divisor + offset_value (K - 273.15; Pa / 100).
-- Other variables and contexts (e.g. B13012 fresh snow depth) stay in staging.
CREATE OR REPLACE FUNCTION staging.sir_measurement_mapping()
RETURNS TABLE (sir_code text, unit_code text, level_type int4, level_value float8,
    timerange int4[], variable_code text, context_code text, divisor float8, offset_value float8)
LANGUAGE sql IMMUTABLE AS $$
    VALUES
    ('B12101', 'K', 103, 2000::float8, ARRAY[254,0,0], 'AIR_TEMP', 'INSTANT_2M', 1::float8, -273.15::float8),
    ('B13003', '%', 103, 2000::float8, ARRAY[254,0,0], 'REL_HUMIDITY', 'INSTANT_2M', 1::float8, 0::float8),
    ('B10004', 'Pa', 1, NULL::float8, ARRAY[254,0,0], 'ATM_PRESSURE', 'INSTANT_SURFACE', 100::float8, 0::float8),
    ('B11001', 'degree true', 103, 10000::float8, ARRAY[254,0,0], 'WIND_DIRECTION', 'INSTANT_10M', 1::float8, 0::float8),
    ('B11002', 'm/s', 103, 10000::float8, ARRAY[254,0,0], 'WIND_SPEED', 'INSTANT_10M', 1::float8, 0::float8),
    ('B13011', 'kg m-2', 1, NULL::float8, ARRAY[1,0,900], 'PRECIPITATION', 'SUM_900S_SURFACE', 1::float8, 0::float8)
$$;

-- Result columns shared by every importer:
-- rows_read: source rows examined (pending only, or all when replaying);
-- rows_loaded: loaded markers incremented (always 0 when replaying);
-- rows_rejected: rows unusable as a whole (timestamp, station, coordinates)
--   or without any available supported measurement;
-- measurements_*: per-measurement outcome; unsupported counts values of
--   source variables/contexts without a verified mapping (kept in staging);
-- stations_inserted / coordinates_updated: station catalog changes;
-- coordinate_conflicts: stations whose most recent admissible reading has
--   discordant coordinates (AirQino and SkyTel; see staging.import_airqino2).
-- One statement, no work tables: staging rows are classified and promoted in
-- a single pass, with the same rules as the shared helpers above (used by the
-- other importers). Each SIR staging row carries exactly one measurement, so
-- a row is loaded when its measurement is inserted or a duplicate.
CREATE OR REPLACE FUNCTION staging.import_sir(p_replay boolean DEFAULT false)
RETURNS TABLE (rows_read bigint, rows_loaded bigint, rows_rejected bigint,
    measurements_inserted bigint, measurements_duplicate bigint, measurements_invalid bigint,
    measurements_conflict bigint, measurements_unsupported bigint,
    stations_inserted bigint, coordinates_updated bigint, coordinate_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
DECLARE
    network_id int4;
BEGIN
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    LOCK TABLE staging.sir_observation IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE staging.sir_station, staging.sir_variable, staging.sir_unit IN SHARE MODE;
    LOCK TABLE uhai.meteo_station, uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    SELECT n.pkid INTO network_id
        FROM uhai.meteo_network n JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        WHERE src.code = 'MH' AND n.code = 'SIR';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Provider MH / network SIR not found; load database/init/03-data.sql';
    END IF;
    IF EXISTS (SELECT 1 FROM staging.sir_measurement_mapping() map
               LEFT JOIN uhai.meteo_variable v ON v.code = map.variable_code
               LEFT JOIN uhai.meteo_context c ON c.code = map.context_code
               WHERE v.pkid IS NULL OR c.pkid IS NULL) THEN
        RAISE EXCEPTION 'Unknown operational variable or context code; load database/init/03-data.sql';
    END IF;

    WITH station AS (
        -- Per staging station (not per row): synthetic code, MD5 of the
        -- EPSG:4326 point EWKB in fixed XDR byte order (no official
        -- identifier exists in the extract).
        SELECT s.pkid, s.display_name, s.elevation, s.geom,
               'SIR-' || md5(encode(public.ST_AsEWKB(s.geom, 'XDR'), 'hex')) AS station_code,
               (s.source = 'meteohub' AND s.network = 'sir-toscana') AS in_network,
               (public.ST_IsEmpty(s.geom)
                OR NOT (public.ST_X(s.geom) BETWEEN -180 AND 180)
                OR NOT (public.ST_Y(s.geom) BETWEEN -90 AND 90)) AS bad_geom
        FROM staging.sir_station s
    ), ambiguous AS (
        -- Collocated network stations with different metadata: resolve manually.
        SELECT station_code FROM station WHERE in_network
        GROUP BY station_code
        HAVING count(DISTINCT format('%s|%s', display_name, elevation)) > 1
    ), station_checked AS (
        SELECT st.*, op.pkid AS station_pkid,
               (st.bad_geom OR a.station_code IS NOT NULL
                -- An existing operational station with other metadata.
                OR (op.pkid IS NOT NULL
                    AND (public.ST_AsEWKB(op.geom, 'XDR') IS DISTINCT FROM public.ST_AsEWKB(st.geom, 'XDR')
                         OR op.elevation IS DISTINCT FROM st.elevation
                         OR op.display_name IS DISTINCT FROM st.display_name))) AS rejected
        FROM station st
        LEFT JOIN ambiguous a ON a.station_code = st.station_code
        LEFT JOIN uhai.meteo_station op
          ON op.fk_meteo_network = network_id AND op.code = st.station_code
    ), measurement AS (
        -- Every staging row (pending or not): rows outside this run are used
        -- only to detect source rows that disagree on one identity.
        SELECT o.pkid AS row_pkid, (p_replay OR o.loaded = 0) AS selected, o.observed_at,
               sc.pkid AS sir_station_pkid, sc.station_code, sc.station_pkid,
               (sc.in_network AND map.variable_code IS NOT NULL) AS supported,
               (sc.rejected OR NOT isfinite(o.observed_at)) AS rejected,
               v.pkid AS variable_pkid, c.pkid AS context_pkid, conv.value,
               (conv.value > '-Infinity'::float8 AND conv.value < 'Infinity'::float8
                AND (v.valid_min IS NULL OR conv.value >= v.valid_min)
                AND (v.valid_max IS NULL OR conv.value <= v.valid_max)) IS TRUE AS valid
        FROM staging.sir_observation o
        JOIN station_checked sc ON sc.pkid = o.fk_sir_station
        JOIN staging.sir_variable sv ON sv.pkid = o.fk_sir_variable
        LEFT JOIN staging.sir_unit u ON u.pkid = sv.fk_sir_unit
        LEFT JOIN staging.sir_measurement_mapping() map
          ON map.sir_code = sv.code
         AND o.level_type IS NOT DISTINCT FROM map.level_type
         AND o.level_value IS NOT DISTINCT FROM map.level_value
         AND o.level_type2 IS NULL AND o.level_value2 IS NULL
         AND o.timerange IS NOT DISTINCT FROM map.timerange
        LEFT JOIN uhai.meteo_variable v ON v.code = map.variable_code
        LEFT JOIN uhai.meteo_context c ON c.code = map.context_code
        -- value_uhai = value / divisor + offset_value; a mapped variable with
        -- another unit has no value and is invalid.
        CROSS JOIN LATERAL (SELECT CASE WHEN u.code IS NOT DISTINCT FROM map.unit_code
                                        THEN o.value / map.divisor + map.offset_value END AS value) conv
    ), source_conflict AS (
        -- Source rows (loaded or not) disagreeing on one identity: no row wins.
        SELECT station_code, variable_pkid, observed_at
        FROM measurement WHERE supported AND NOT rejected AND valid
        GROUP BY station_code, variable_pkid, observed_at
        HAVING count(DISTINCT value) > 1 OR count(DISTINCT context_pkid) > 1
    ), candidate AS (
        SELECT m.*,
               CASE WHEN NOT m.valid THEN 'invalid'
                    WHEN sc.station_code IS NOT NULL THEN 'conflict'
                    WHEN o.pkid IS NOT NULL THEN
                         CASE WHEN o.value = m.value AND o.fk_meteo_context = m.context_pkid
                              THEN 'duplicate' ELSE 'conflict' END
               END AS status
        FROM measurement m
        LEFT JOIN source_conflict sc
          ON sc.station_code = m.station_code AND sc.variable_pkid = m.variable_pkid
         AND sc.observed_at = m.observed_at
        LEFT JOIN uhai.meteo_observation o
          ON o.fk_meteo_station = m.station_pkid AND o.fk_meteo_variable = m.variable_pkid
         AND o.observed_at = m.observed_at
        WHERE m.selected AND m.supported AND NOT m.rejected
    ), series_conflict AS (
        -- One context per station/variable series: the stored series (one row
        -- suffices, the rule holds for all of them) and this run must agree.
        SELECT s.station_code, s.variable_pkid
        FROM (SELECT station_code, station_pkid, variable_pkid, min(context_pkid) AS context_pkid,
                     count(DISTINCT context_pkid) AS contexts
              FROM candidate WHERE status IS NULL
              GROUP BY station_code, station_pkid, variable_pkid) s
        LEFT JOIN LATERAL (SELECT o.fk_meteo_context FROM uhai.meteo_observation o
                           WHERE o.fk_meteo_station = s.station_pkid
                             AND o.fk_meteo_variable = s.variable_pkid LIMIT 1) stored ON true
        WHERE s.contexts > 1 OR stored.fk_meteo_context <> s.context_pkid
    ), classified AS (
        SELECT c.row_pkid, c.sir_station_pkid, c.station_code, c.station_pkid, c.variable_pkid,
               c.context_pkid, c.observed_at, c.value,
               COALESCE(c.status, CASE
                   WHEN x.station_code IS NOT NULL THEN 'conflict'
                   -- Identical repetitions in the source: insert once, count the rest.
                   WHEN row_number() OVER (PARTITION BY c.station_code, c.variable_pkid, c.observed_at,
                                                        c.status IS NULL AND x.station_code IS NULL
                                           ORDER BY c.row_pkid) > 1 THEN 'duplicate'
                   ELSE 'inserted' END) AS status
        FROM candidate c
        LEFT JOIN series_conflict x ON x.station_code = c.station_code AND x.variable_pkid = c.variable_pkid
    ), new_station AS (
        -- Only stations that receive an observation are created: no orphans.
        INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, elevation, geom)
        SELECT network_id, st.station_code, st.display_name, st.elevation, st.geom
        FROM (SELECT DISTINCT ON (station_code) station_code, sir_station_pkid FROM classified
              WHERE status = 'inserted' AND station_pkid IS NULL ORDER BY station_code, sir_station_pkid) n
        JOIN station st ON st.pkid = n.sir_station_pkid
        ORDER BY st.station_code
        RETURNING pkid, code
    ), inserted AS (
        INSERT INTO uhai.meteo_observation
            (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value, registered_at)
        SELECT COALESCE(c.station_pkid, ns.pkid), c.variable_pkid, c.context_pkid, c.observed_at, c.value, NULL
        FROM classified c LEFT JOIN new_station ns ON ns.code = c.station_code
        WHERE c.status = 'inserted'
        ORDER BY 1, 2, 4
        RETURNING 1
    ), marked AS (
        UPDATE staging.sir_observation o SET loaded = o.loaded + 1
        FROM classified c
        WHERE NOT p_replay AND o.pkid = c.row_pkid AND c.status IN ('inserted', 'duplicate')
        RETURNING 1
    )
    SELECT r.rows_read, (SELECT count(*) FROM marked), r.rows_rejected,
           k.inserted, k.duplicate, k.invalid, k.conflict, r.unsupported,
           (SELECT count(*) FROM new_station), 0, 0
    INTO rows_read, rows_loaded, rows_rejected,
         measurements_inserted, measurements_duplicate, measurements_invalid, measurements_conflict,
         measurements_unsupported, stations_inserted, coordinates_updated, coordinate_conflicts
    FROM (SELECT count(*) AS rows_read,
                 count(*) FILTER (WHERE supported AND rejected) AS rows_rejected,
                 count(*) FILTER (WHERE NOT supported) AS unsupported
          FROM measurement WHERE selected) r,
         (SELECT count(*) FILTER (WHERE status = 'inserted') AS inserted,
                 count(*) FILTER (WHERE status = 'duplicate') AS duplicate,
                 count(*) FILTER (WHERE status = 'invalid') AS invalid,
                 count(*) FILTER (WHERE status = 'conflict') AS conflict
          FROM classified) k;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_sir(boolean) IS 'Promote SIR/MeteoHub measurements with a verified mapping (staging.sir_measurement_mapping) to long uhai observations. p_replay = true rereads every row and leaves loaded markers untouched.';

-- ITIS G. Galileo (Arezzo) weather station. Only outtemp (Celsius) and
-- outhumidity (percent) have a confirmed meaning: the data owner confirmed
-- that dataora is the instant of the measurement, so they are instantaneous;
-- the sensor height is undocumented (context INSTANT_UNKNOWN_LEVEL). Other
-- columns stay in staging until their meaning, unit and interval are documented.
CREATE OR REPLACE FUNCTION staging.import_itis(
    p_longitude float8, p_latitude float8, p_timezone text,
    p_humidity_unit text, p_is_observation_time boolean DEFAULT false,
    p_replay boolean DEFAULT false
)
RETURNS TABLE (rows_read bigint, rows_loaded bigint, rows_rejected bigint,
    measurements_inserted bigint, measurements_duplicate bigint, measurements_invalid bigint,
    measurements_conflict bigint, measurements_unsupported bigint,
    stations_inserted bigint, coordinates_updated bigint, coordinate_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
DECLARE
    network_id int4;
    station_row record;
    promoted record;
BEGIN
    IF p_longitude IS NULL OR p_latitude IS NULL
        OR NOT (p_longitude BETWEEN -180 AND 180 AND p_latitude BETWEEN -90 AND 90) THEN
        RAISE EXCEPTION 'Supply verified station longitude and latitude in EPSG:4326';
    END IF;
    IF p_timezone IS NULL OR NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = p_timezone) THEN
        RAISE EXCEPTION 'Supply a verified IANA timezone for dataora';
    END IF;
    IF p_humidity_unit IS DISTINCT FROM '%' OR p_is_observation_time IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Confirm outhumidity is relative humidity in percent and dataora is observation time';
    END IF;
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    LOCK TABLE staging.meteo_itis IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_station, uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    SELECT n.pkid INTO network_id
        FROM uhai.meteo_network n JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        WHERE src.code = 'ITIS' AND n.code = 'ITIS';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Provider ITIS / network ITIS not found; load database/init/03-data.sql';
    END IF;
    PERFORM staging.create_meteo_import_tables();

    -- ctid identifies a raw row only within this locked call; it is never
    -- used to order observations.
    DROP TABLE IF EXISTS pg_temp.itis_import_row;
    CREATE TEMP TABLE itis_import_row ON COMMIT DROP AS
    SELECT t.ctid AS row_ctid, (p_replay OR t.loaded = 0) AS selected,
           p.local_time, p.local_time AT TIME ZONE p_timezone AS event_time,
           t.outtemp, t.outhumidity,
           (SELECT count(*) FROM unnest(ARRAY[t.maxouttemp, t.minouttemp, t.intemp, t.pressure,
                t.inhumidity, t.precipitation, t.maxprecipitationrate, t.windspeed, t.maxwindspeed,
                t.winddirection, t.maxwinddirection, t.solarrad, t.maxsolarrad, t.uv, t.maxuv,
                t.extrarad, t.et]) AS f(v)
            WHERE NOT staging.is_absent_measurement(f.v)) AS unsupported_values
    FROM staging.meteo_itis t
    CROSS JOIN LATERAL (SELECT staging.parse_timestamp(t.dataora) AS local_time) p;

    ALTER TABLE pg_temp.itis_import_row ADD COLUMN rejected boolean;
    -- Nonexistent local times and repeated times around one-hour DST
    -- transitions need a source UTC offset: no offset is guessed.
    UPDATE pg_temp.itis_import_row SET rejected =
        local_time IS NULL
        OR event_time AT TIME ZONE p_timezone <> local_time
        OR (event_time - interval '1 hour') AT TIME ZONE p_timezone = local_time
        OR (event_time + interval '1 hour') AT TIME ZONE p_timezone = local_time
        OR (staging.is_absent_measurement(outtemp) AND staging.is_absent_measurement(outhumidity));

    SELECT * INTO station_row FROM uhai.meteo_station WHERE fk_meteo_network = network_id AND code = 'ITIS';
    IF FOUND THEN
        IF public.ST_X(station_row.geom) IS DISTINCT FROM p_longitude
            OR public.ST_Y(station_row.geom) IS DISTINCT FROM p_latitude THEN
            RAISE EXCEPTION 'ITIS station coordinates conflict with the supplied ones; resolve before import';
        END IF;
    ELSIF EXISTS (SELECT 1 FROM pg_temp.itis_import_row r
                  CROSS JOIN LATERAL (VALUES (r.outtemp), (r.outhumidity)) v(raw)
                  WHERE r.selected AND NOT r.rejected AND staging.parse_float8(v.raw) IS NOT NULL) THEN
        INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, geom)
            VALUES (network_id, 'ITIS', 'ITIS G. Galileo Arezzo',
                    public.ST_SetSRID(public.ST_MakePoint(p_longitude, p_latitude), 4326))
            RETURNING * INTO station_row;
        INSERT INTO pg_temp.meteo_import_new_station VALUES (station_row.pkid);
    END IF;

    INSERT INTO pg_temp.meteo_import_measurement
        (row_ref, selected, station_code, station_pkid, variable_code, context_code, observed_at, value, status)
    SELECT r.row_ctid::text, r.selected, 'ITIS', station_row.pkid, v.variable_code, 'INSTANT_UNKNOWN_LEVEL',
           r.event_time, staging.parse_float8(v.raw),
           CASE WHEN staging.parse_float8(v.raw) IS NULL THEN 'invalid' END
    FROM pg_temp.itis_import_row r
    CROSS JOIN LATERAL (VALUES ('AIR_TEMP', r.outtemp), ('REL_HUMIDITY', r.outhumidity)) v(variable_code, raw)
    WHERE NOT r.rejected AND NOT staging.is_absent_measurement(v.raw);

    promoted := staging.promote_meteo_measurements();
    stations_inserted := staging.finish_meteo_new_stations();
    coordinates_updated := 0;
    coordinate_conflicts := 0;

    SELECT count(*), count(*) FILTER (WHERE rejected), coalesce(sum(unsupported_values), 0)
        INTO rows_read, rows_rejected, measurements_unsupported
        FROM pg_temp.itis_import_row WHERE selected;
    rows_loaded := 0;
    IF NOT p_replay THEN
        UPDATE staging.meteo_itis t SET loaded = loaded + 1
            FROM staging.complete_meteo_import_rows() c WHERE t.ctid = c.row_ref::tid;
        GET DIAGNOSTICS rows_loaded = ROW_COUNT;
    END IF;
    measurements_inserted := promoted.measurements_inserted;
    measurements_duplicate := promoted.measurements_duplicate;
    measurements_invalid := promoted.measurements_invalid;
    measurements_conflict := promoted.measurements_conflict;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_itis(float8, float8, text, text, boolean, boolean) IS 'Promote ITIS outtemp (AIR_TEMP) and outhumidity (REL_HUMIDITY), context INSTANT_UNKNOWN_LEVEL (instantaneous, height not documented). Local dataora converted with the supplied IANA timezone; ambiguous/nonexistent times rejected. p_replay = true rereads every row and leaves loaded untouched.';

-- AirQino instantaneous readings (CNR / AQ). smart_id is the station code.
-- Sensors are installed about 4 m above ground (maintainer, 2026-10-13):
-- context INSTANT_4M.
--
-- Station position (creation and coordinate updates authorized by the
-- maintainer) is derived from the WHOLE staging table, never from the rows
-- of one call, so incremental imports and replays converge; ctid, physical
-- order and batch boundaries play no role:
-- * admissible reading: a non-rejected row with at least one valid
--   measurement and no measurement in conflict (source rows disagreeing on
--   the value, or a different stored value); invalid measurements alone do
--   not exclude a row, conflicting ones do;
-- * position: the coordinates of the most recent observed_at whose
--   admissible readings all agree. If the most recent admissible instant has
--   discordant coordinates, it is a geographic conflict (counted, reported
--   with a warning) and the most recent non-ambiguous instant is used;
-- * no resolvable position: an existing station keeps its geometry; a new
--   station is not created (no position is invented) and its valid
--   measurements stay pending as conflicts.
-- Late older readings never move a station: the most recent instant wins.
CREATE OR REPLACE FUNCTION staging.import_airqino2(p_replay boolean DEFAULT false)
RETURNS TABLE (rows_read bigint, rows_loaded bigint, rows_rejected bigint,
    measurements_inserted bigint, measurements_duplicate bigint, measurements_invalid bigint,
    measurements_conflict bigint, measurements_unsupported bigint,
    stations_inserted bigint, coordinates_updated bigint, coordinate_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
DECLARE
    network_id int4;
    context_id int4;
    promoted record;
    conflict record;
BEGIN
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    LOCK TABLE staging.meteo_airqino2 IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_station, uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    SELECT n.pkid INTO network_id
        FROM uhai.meteo_network n JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        WHERE src.code = 'CNR' AND n.code = 'AQ';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Provider CNR / network AQ not found; load database/init/03-data.sql';
    END IF;
    SELECT pkid INTO STRICT context_id FROM uhai.meteo_context WHERE code = 'INSTANT_4M';
    PERFORM staging.create_meteo_import_tables();

    -- timestamp_utc is explicitly UTC, independent of the session time zone.
    DROP TABLE IF EXISTS pg_temp.aq_import_row;
    CREATE TEMP TABLE aq_import_row ON COMMIT DROP AS
    SELECT t.ctid AS row_ctid, (p_replay OR t.loaded = 0) AS selected,
           nullif(btrim(t.smart_id), '') AS station_code,
           staging.parse_timestamp(regexp_replace(btrim(t.timestamp_utc), '(Z|\+00:00)$', '')) AT TIME ZONE 'UTC'
               AS event_time,
           staging.parse_float8(t.latitude) AS lat, staging.parse_float8(t.longitude) AS lon,
           t.temperature, t.humidity
    FROM staging.meteo_airqino2 t;
    ALTER TABLE pg_temp.aq_import_row ADD COLUMN rejected boolean;
    UPDATE pg_temp.aq_import_row SET rejected =
        station_code IS NULL OR length(station_code) > 100 OR event_time IS NULL
        OR lat IS NULL OR lon IS NULL OR NOT (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)
        OR (staging.is_absent_measurement(temperature) AND staging.is_absent_measurement(humidity));
    UPDATE pg_temp.aq_import_row SET rejected = rejected IS NOT FALSE;

    -- Every available measurement of the source (loaded or not), with the
    -- same validity and conflict rules staging.promote_meteo_measurements applies.
    DROP TABLE IF EXISTS pg_temp.aq_measurement;
    CREATE TEMP TABLE aq_measurement ON COMMIT DROP AS
    SELECT r.row_ctid, r.selected, r.station_code, r.event_time, r.lat, r.lon,
           v.variable_code, mv.pkid AS variable_pkid, p.value,
           (p.value IS NOT NULL AND (mv.valid_min IS NULL OR p.value >= mv.valid_min)
            AND (mv.valid_max IS NULL OR p.value <= mv.valid_max)) AS valid,
           false AS conflicting
    FROM pg_temp.aq_import_row r
    CROSS JOIN LATERAL (VALUES ('AIR_TEMP', r.temperature), ('REL_HUMIDITY', r.humidity)) v(variable_code, raw)
    CROSS JOIN LATERAL (SELECT staging.parse_float8(v.raw) AS value) p
    JOIN uhai.meteo_variable mv ON mv.code = v.variable_code
    WHERE NOT r.rejected AND NOT staging.is_absent_measurement(v.raw);
    UPDATE pg_temp.aq_measurement m SET conflicting = true
        FROM (SELECT station_code, variable_pkid, event_time FROM pg_temp.aq_measurement WHERE valid
              GROUP BY station_code, variable_pkid, event_time HAVING count(DISTINCT value) > 1) a
        WHERE m.valid AND m.station_code = a.station_code AND m.variable_pkid = a.variable_pkid
          AND m.event_time = a.event_time;
    UPDATE pg_temp.aq_measurement m SET conflicting = true
        FROM uhai.meteo_station st, uhai.meteo_observation o
        WHERE m.valid AND NOT m.conflicting
          AND st.fk_meteo_network = network_id AND st.code = m.station_code
          AND o.fk_meteo_station = st.pkid AND o.fk_meteo_variable = m.variable_pkid
          AND o.observed_at = m.event_time
          AND (o.value <> m.value OR o.fk_meteo_context <> context_id);

    -- One position per station code; lat/lon of an instant are used only
    -- when all its admissible readings agree (positions = 1).
    DROP TABLE IF EXISTS pg_temp.aq_position;
    CREATE TEMP TABLE aq_position ON COMMIT DROP AS
    WITH admissible AS (
        SELECT min(station_code) AS station_code, min(event_time) AS event_time,
               min(lat) AS lat, min(lon) AS lon
        FROM pg_temp.aq_measurement
        GROUP BY row_ctid
        HAVING bool_or(valid AND NOT conflicting) AND NOT bool_or(valid AND conflicting)
    ), per_instant AS (
        SELECT station_code, event_time, count(DISTINCT (lat, lon)) AS positions,
               min(lat) AS lat, min(lon) AS lon
        FROM admissible GROUP BY station_code, event_time
    ), latest AS (
        SELECT DISTINCT ON (station_code) station_code, event_time, positions
        FROM per_instant ORDER BY station_code, event_time DESC
    ), resolved AS (
        SELECT DISTINCT ON (station_code) station_code, event_time, lat, lon
        FROM per_instant WHERE positions = 1 ORDER BY station_code, event_time DESC
    )
    SELECT l.station_code, l.event_time AS latest_time, l.positions > 1 AS latest_conflict,
           r.event_time AS position_time, r.lat, r.lon
    FROM latest l LEFT JOIN resolved r USING (station_code);

    WITH created AS (
        INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, geom)
        SELECT network_id, p.station_code, p.station_code,
               public.ST_SetSRID(public.ST_MakePoint(p.lon, p.lat), 4326)
        FROM pg_temp.aq_position p
        WHERE p.position_time IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM uhai.meteo_station st
                          WHERE st.fk_meteo_network = network_id AND st.code = p.station_code)
          AND EXISTS (SELECT 1 FROM pg_temp.aq_measurement m
                      WHERE m.station_code = p.station_code AND m.selected AND m.valid AND NOT m.conflicting)
        ORDER BY p.station_code
        RETURNING pkid
    )
    INSERT INTO pg_temp.meteo_import_new_station SELECT pkid FROM created;

    -- A selected measurement of a station that could not be created (no
    -- resolvable position) stays pending: invalid, or a conflict.
    INSERT INTO pg_temp.meteo_import_measurement
        (row_ref, selected, station_code, station_pkid, variable_code, context_code, observed_at, value, status)
    SELECT m.row_ctid::text, m.selected, m.station_code, st.pkid, m.variable_code, 'INSTANT_4M',
           m.event_time, m.value,
           CASE WHEN m.value IS NULL THEN 'invalid'
                WHEN m.selected AND st.pkid IS NULL THEN CASE WHEN m.valid THEN 'conflict' ELSE 'invalid' END END
    FROM pg_temp.aq_measurement m
    LEFT JOIN uhai.meteo_station st ON st.fk_meteo_network = network_id AND st.code = m.station_code;

    promoted := staging.promote_meteo_measurements();
    stations_inserted := staging.finish_meteo_new_stations();

    UPDATE uhai.meteo_station st
        SET geom = public.ST_SetSRID(public.ST_MakePoint(p.lon, p.lat), 4326)
        FROM pg_temp.aq_position p
        WHERE st.fk_meteo_network = network_id AND st.code = p.station_code AND p.position_time IS NOT NULL
          AND (public.ST_X(st.geom) IS DISTINCT FROM p.lon OR public.ST_Y(st.geom) IS DISTINCT FROM p.lat);
    GET DIAGNOSTICS coordinates_updated = ROW_COUNT;

    SELECT count(*) INTO coordinate_conflicts FROM pg_temp.aq_position WHERE latest_conflict;
    FOR conflict IN SELECT * FROM pg_temp.aq_position WHERE latest_conflict ORDER BY station_code LOOP
        RAISE WARNING 'AirQino station %: discordant coordinates at %; %', conflict.station_code, conflict.latest_time,
            CASE WHEN conflict.position_time IS NULL
                 THEN 'no resolvable position: existing geometry kept, a new station is not created'
                 ELSE format('using the position observed at %s', conflict.position_time) END;
    END LOOP;

    SELECT count(*), count(*) FILTER (WHERE rejected), 0
        INTO rows_read, rows_rejected, measurements_unsupported
        FROM pg_temp.aq_import_row WHERE selected;
    rows_loaded := 0;
    IF NOT p_replay THEN
        UPDATE staging.meteo_airqino2 t SET loaded = loaded + 1
            FROM staging.complete_meteo_import_rows() c WHERE t.ctid = c.row_ref::tid;
        GET DIAGNOSTICS rows_loaded = ROW_COUNT;
    END IF;
    measurements_inserted := promoted.measurements_inserted;
    measurements_duplicate := promoted.measurements_duplicate;
    measurements_invalid := promoted.measurements_invalid;
    measurements_conflict := promoted.measurements_conflict;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_airqino2(boolean) IS 'Promote instantaneous AirQino temperature (AIR_TEMP) and relative humidity (REL_HUMIDITY), context INSTANT_4M (sensors about 4 m above ground), provider CNR / network AQ. Station position from the most recent non-ambiguous admissible reading of the whole staging table. p_replay = true rereads every row and leaves loaded untouched.';

-- SkyTel Arezzo instantaneous readings (SKYTEL / STA). station (a Weather
-- Underground PWS ID) is the station code; observedat is UTC, temperature
-- Celsius, humidity percent, all instantaneous (maintainer, 2026-10-11);
-- sensor height not documented (INSTANT_UNKNOWN_LEVEL). Station position
-- follows the same whole-table rule as staging.import_airqino2: the most
-- recent non-ambiguous admissible reading, so coordinates that differ only
-- in precision never conflict and replays converge.
-- One statement, no work tables (as staging.import_sir), with the rules of
-- the shared helpers used by staging.import_airqino2. ctid identifies a raw
-- row only within this locked call; it is never used to order observations.
CREATE OR REPLACE FUNCTION staging.import_skytel(p_replay boolean DEFAULT false)
RETURNS TABLE (rows_read bigint, rows_loaded bigint, rows_rejected bigint,
    measurements_inserted bigint, measurements_duplicate bigint, measurements_invalid bigint,
    measurements_conflict bigint, measurements_unsupported bigint,
    stations_inserted bigint, coordinates_updated bigint, coordinate_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
DECLARE
    network_id int4;
    context_id int4;
    conflict_messages text[];
    conflict_message text;
BEGIN
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    LOCK TABLE staging.meteo_skytel IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_station, uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    SELECT n.pkid INTO network_id
        FROM uhai.meteo_network n JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        WHERE src.code = 'SKYTEL' AND n.code = 'STA';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Provider SKYTEL / network STA not found; load database/init/03-data.sql';
    END IF;
    SELECT pkid INTO context_id FROM uhai.meteo_context WHERE code = 'INSTANT_UNKNOWN_LEVEL';
    IF context_id IS NULL OR (SELECT count(*) FROM uhai.meteo_variable
                              WHERE code IN ('AIR_TEMP', 'REL_HUMIDITY')) <> 2 THEN
        RAISE EXCEPTION 'Unknown operational variable or context code; load database/init/03-data.sql';
    END IF;

    WITH source_row AS (
        -- observedat is explicitly UTC, independent of the session time zone.
        SELECT t.ctid AS row_ctid, (p_replay OR t.loaded = 0) AS selected,
               nullif(btrim(t.station), '') AS station_code,
               staging.parse_timestamp(regexp_replace(btrim(t.observedat), '(Z|\+00:00)$', ''))
                   AT TIME ZONE 'UTC' AS observed_at,
               staging.parse_float8(t.lat) AS lat, staging.parse_float8(t.lon) AS lon,
               t.temperature, t.humidity
        FROM staging.meteo_skytel t
    ), checked_row AS (
        -- Temperature and humidity both exactly zero is a missing-value
        -- placeholder (maintainer decision, 2026-10-11): the row is rejected
        -- and stays pending. A single zero is a valid measurement, also when
        -- the other value is absent or unparsable.
        SELECT r.*,
               (r.station_code IS NULL OR length(r.station_code) > 100 OR r.observed_at IS NULL
                OR r.lat IS NULL OR r.lon IS NULL
                OR NOT (r.lat BETWEEN -90 AND 90 AND r.lon BETWEEN -180 AND 180)
                OR (staging.is_absent_measurement(r.temperature) AND staging.is_absent_measurement(r.humidity))
                OR (staging.parse_float8(r.temperature) = 0 AND staging.parse_float8(r.humidity) = 0) IS TRUE
               ) IS NOT FALSE AS rejected
        FROM source_row r
    ), measurement AS (
        -- Every available measurement of the source (pending or not): rows
        -- outside this run are used only for source conflicts and positions.
        SELECT r.row_ctid, r.selected, r.station_code, r.observed_at, r.lat, r.lon,
               v.pkid AS variable_pkid, p.value,
               (p.value > '-Infinity'::float8 AND p.value < 'Infinity'::float8
                AND (v.valid_min IS NULL OR p.value >= v.valid_min)
                AND (v.valid_max IS NULL OR p.value <= v.valid_max)) IS TRUE AS valid
        FROM checked_row r
        CROSS JOIN LATERAL (VALUES ('AIR_TEMP', r.temperature), ('REL_HUMIDITY', r.humidity)) m(variable_code, raw)
        JOIN uhai.meteo_variable v ON v.code = m.variable_code
        CROSS JOIN LATERAL (SELECT staging.parse_float8(m.raw) AS value) p
        WHERE NOT r.rejected AND NOT staging.is_absent_measurement(m.raw)
    ), source_conflict AS (
        -- Source rows (loaded or not) disagreeing on one identity: no row wins.
        SELECT station_code, variable_pkid, observed_at
        FROM measurement WHERE valid
        GROUP BY station_code, variable_pkid, observed_at
        HAVING count(DISTINCT value) > 1
    ), compared AS (
        -- conflicting: a valid value that disagrees with the source or with
        -- the stored observation (value or context); never overwritten.
        SELECT m.*, st.pkid AS station_pkid, o.fk_meteo_station IS NOT NULL AS stored,
               (m.valid AND (sc.station_code IS NOT NULL
                             OR o.value <> m.value OR o.fk_meteo_context <> context_id)) IS TRUE AS conflicting
        FROM measurement m
        LEFT JOIN source_conflict sc
          ON sc.station_code = m.station_code AND sc.variable_pkid = m.variable_pkid
         AND sc.observed_at = m.observed_at
        LEFT JOIN uhai.meteo_station st ON st.fk_meteo_network = network_id AND st.code = m.station_code
        LEFT JOIN uhai.meteo_observation o
          ON o.fk_meteo_station = st.pkid AND o.fk_meteo_variable = m.variable_pkid
         AND o.observed_at = m.observed_at
    ), admissible AS (
        -- One position per station code; lat/lon of an instant are used only
        -- when all its admissible readings agree (positions = 1).
        SELECT min(station_code) AS station_code, min(observed_at) AS observed_at,
               min(lat) AS lat, min(lon) AS lon
        FROM compared
        GROUP BY row_ctid
        HAVING bool_or(valid AND NOT conflicting) AND NOT bool_or(conflicting)
    ), per_instant AS (
        SELECT station_code, observed_at, count(DISTINCT (lat, lon)) AS positions,
               min(lat) AS lat, min(lon) AS lon
        FROM admissible GROUP BY station_code, observed_at
    ), latest AS (
        SELECT DISTINCT ON (station_code) station_code, observed_at, positions
        FROM per_instant ORDER BY station_code, observed_at DESC
    ), resolved AS (
        SELECT DISTINCT ON (station_code) station_code, observed_at, lat, lon
        FROM per_instant WHERE positions = 1 ORDER BY station_code, observed_at DESC
    ), station_position AS (
        SELECT l.station_code, l.observed_at AS latest_time, l.positions > 1 AS latest_conflict,
               r.observed_at AS position_time, r.lat, r.lon
        FROM latest l LEFT JOIN resolved r USING (station_code)
    ), candidate AS (
        -- A measurement of a station that does not exist and cannot be
        -- created (no resolvable position) stays pending as a conflict.
        SELECT c.*,
               CASE WHEN NOT c.valid THEN 'invalid'
                    WHEN c.conflicting THEN 'conflict'
                    WHEN c.stored THEN 'duplicate'
                    WHEN c.station_pkid IS NULL AND p.position_time IS NULL THEN 'conflict'
               END AS status
        FROM compared c
        LEFT JOIN station_position p ON p.station_code = c.station_code
        WHERE c.selected
    ), series_conflict AS (
        -- One context per station/variable series: the stored series (one row
        -- suffices, the rule holds for all of them) must use this context.
        SELECT s.station_pkid, s.variable_pkid
        FROM (SELECT DISTINCT station_pkid, variable_pkid FROM candidate
              WHERE status IS NULL AND station_pkid IS NOT NULL) s
        CROSS JOIN LATERAL (SELECT o.fk_meteo_context FROM uhai.meteo_observation o
                            WHERE o.fk_meteo_station = s.station_pkid
                              AND o.fk_meteo_variable = s.variable_pkid LIMIT 1) stored_series
        WHERE stored_series.fk_meteo_context <> context_id
    ), classified AS (
        SELECT c.row_ctid, c.station_code, c.station_pkid, c.variable_pkid, c.observed_at, c.value,
               COALESCE(c.status, CASE
                   WHEN x.station_pkid IS NOT NULL THEN 'conflict'
                   -- Identical repetitions in the source: insert once, count the rest.
                   WHEN row_number() OVER (PARTITION BY c.station_code, c.variable_pkid, c.observed_at,
                                                        c.status IS NULL AND x.station_pkid IS NULL
                                           ORDER BY c.row_ctid) > 1 THEN 'duplicate'
                   ELSE 'inserted' END) AS status
        FROM candidate c
        LEFT JOIN series_conflict x ON x.station_pkid = c.station_pkid AND x.variable_pkid = c.variable_pkid
    ), new_station AS (
        -- Only stations that receive an observation are created: no orphans.
        -- Readable labels supplied by the maintainer (2026-10-11); any other
        -- station is labelled with its code. Existing labels are never changed.
        INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, geom)
        SELECT network_id, p.station_code, coalesce(l.display_name, p.station_code),
               public.ST_SetSRID(public.ST_MakePoint(p.lon, p.lat), 4326)
        FROM station_position p
        LEFT JOIN (VALUES
            ('IARAREZZ2', 'SkyTel - Via Fiorentina 218/A, Arezzo'),
            ('ITOSCANA327', 'Località Stroppiello')
        ) l(station_code, display_name) ON l.station_code = p.station_code
        WHERE p.station_code IN (SELECT station_code FROM classified
                                 WHERE status = 'inserted' AND station_pkid IS NULL)
        ORDER BY p.station_code
        RETURNING pkid, code
    ), inserted AS (
        INSERT INTO uhai.meteo_observation
            (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value, registered_at)
        SELECT COALESCE(c.station_pkid, ns.pkid), c.variable_pkid, context_id, c.observed_at, c.value, NULL
        FROM classified c LEFT JOIN new_station ns ON ns.code = c.station_code
        WHERE c.status = 'inserted'
        ORDER BY 1, 2, 4
        RETURNING 1
    ), moved AS (
        -- Existing stations follow their resolved position; stations created
        -- above already have it.
        UPDATE uhai.meteo_station st
            SET geom = public.ST_SetSRID(public.ST_MakePoint(p.lon, p.lat), 4326)
            FROM station_position p
            WHERE st.fk_meteo_network = network_id AND st.code = p.station_code
              AND p.position_time IS NOT NULL
              AND (public.ST_X(st.geom) IS DISTINCT FROM p.lon OR public.ST_Y(st.geom) IS DISTINCT FROM p.lat)
            RETURNING 1
    ), marked AS (
        -- A row is loaded only when every available measurement in it was
        -- inserted or identical; any invalid or conflicting one keeps it pending.
        UPDATE staging.meteo_skytel t SET loaded = t.loaded + 1
            FROM (SELECT row_ctid FROM classified GROUP BY row_ctid
                  HAVING bool_and(status IN ('inserted', 'duplicate'))) c
            WHERE NOT p_replay AND t.ctid = c.row_ctid
            RETURNING 1
    )
    SELECT r.rows_read, (SELECT count(*) FROM marked), r.rows_rejected,
           k.inserted, k.duplicate, k.invalid, k.conflict, 0,
           (SELECT count(*) FROM new_station), (SELECT count(*) FROM moved),
           q.conflicts, q.messages
    INTO rows_read, rows_loaded, rows_rejected,
         measurements_inserted, measurements_duplicate, measurements_invalid, measurements_conflict,
         measurements_unsupported, stations_inserted, coordinates_updated, coordinate_conflicts,
         conflict_messages
    FROM (SELECT count(*) AS rows_read, count(*) FILTER (WHERE rejected) AS rows_rejected
          FROM checked_row WHERE selected) r,
         (SELECT count(*) FILTER (WHERE status = 'inserted') AS inserted,
                 count(*) FILTER (WHERE status = 'duplicate') AS duplicate,
                 count(*) FILTER (WHERE status = 'invalid') AS invalid,
                 count(*) FILTER (WHERE status = 'conflict') AS conflict
          FROM classified) k,
         (SELECT count(*) AS conflicts,
                 array_agg(format('SkyTel station %s: discordant coordinates at %s; %s',
                                  station_code, latest_time,
                                  CASE WHEN position_time IS NULL
                                       THEN 'no resolvable position: existing geometry kept, a new station is not created'
                                       ELSE format('using the position observed at %s', position_time) END)
                           ORDER BY station_code) AS messages
          FROM station_position WHERE latest_conflict) q;
    FOREACH conflict_message IN ARRAY coalesce(conflict_messages, '{}') LOOP
        RAISE WARNING '%', conflict_message;
    END LOOP;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_skytel(boolean) IS 'Promote instantaneous SkyTel temperature (AIR_TEMP) and relative humidity (REL_HUMIDITY), context INSTANT_UNKNOWN_LEVEL, provider SKYTEL / network STA. Rows with temperature and humidity both 0 are missing-value placeholders and are rejected. Station position from the most recent non-ambiguous admissible reading of the whole staging table. p_replay = true rereads every row and leaves loaded untouched.';


-- Satellite geometry is constructed once per source-grid pixel.
CREATE OR REPLACE FUNCTION uhai.check_satellite_pixel()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    grid record;
    expected public.geometry;
BEGIN
    SELECT * INTO STRICT grid FROM uhai.satellite_grid WHERE pkid = NEW.fk_satellite_grid;
    IF NEW.row < 0 OR (grid.height IS NOT NULL AND NEW.row >= grid.height) OR NEW.col < 0 OR (grid.width IS NOT NULL AND NEW.col >= grid.width) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Pixel is outside the full source grid';
    END IF;
    expected := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(
        grid.origin_x + (NEW.col + 0.5) * grid.resolution_x,
        grid.origin_y - (NEW.row + 0.5) * grid.resolution_y), grid.srid), 32632);
    IF NEW.geom IS NOT NULL AND (public.ST_IsEmpty(NEW.geom) OR
        NOT public.ST_DWithin(NEW.geom, expected, 0.001)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Pixel centre disagrees with the source grid';
    END IF;
    NEW.geom := expected;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_satellite_pixel_geometry
    BEFORE INSERT OR UPDATE ON uhai.satellite_pixel
    FOR EACH ROW EXECUTE FUNCTION uhai.check_satellite_pixel();

-- Referenced grid definitions cannot move already persisted pixel centres.
CREATE OR REPLACE FUNCTION uhai.protect_satellite_grid()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF ROW(NEW.srid, NEW.resolution_x, NEW.resolution_y, NEW.origin_x, NEW.origin_y,
           NEW.rotation_x, NEW.rotation_y, NEW.definition_sha256)
       IS DISTINCT FROM
       ROW(OLD.srid, OLD.resolution_x, OLD.resolution_y, OLD.origin_x, OLD.origin_y,
           OLD.rotation_x, OLD.rotation_y, OLD.definition_sha256)
       AND (EXISTS (SELECT 1 FROM uhai.satellite_pixel WHERE fk_satellite_grid = OLD.pkid)
            OR EXISTS (SELECT 1 FROM uhai.satellite_extraction WHERE fk_satellite_grid = OLD.pkid)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Referenced grid definition is immutable; create a new grid';
    END IF;
    IF (OLD.width IS NOT NULL AND NEW.width IS DISTINCT FROM OLD.width) OR
       (OLD.height IS NOT NULL AND NEW.height IS DISTINCT FROM OLD.height) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Known source-grid dimensions are immutable';
    END IF;
    IF (NEW.width IS DISTINCT FROM OLD.width OR NEW.height IS DISTINCT FROM OLD.height) AND
       EXISTS (SELECT 1 FROM uhai.satellite_pixel WHERE fk_satellite_grid = OLD.pkid AND
          (col >= NEW.width OR row >= NEW.height)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Source dimensions exclude existing pixels';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_satellite_grid_definition
    BEFORE UPDATE ON uhai.satellite_grid
    FOR EACH ROW EXECUTE FUNCTION uhai.protect_satellite_grid();

CREATE OR REPLACE VIEW uhai.sentinel2_observation_completed AS
SELECT o.* FROM uhai.sentinel2_observation o
JOIN uhai.satellite_extraction e ON e.pkid = o.fk_satellite_extraction
WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.sentinel2_observation_accepted AS
SELECT o.* FROM uhai.sentinel2_observation o
JOIN uhai.satellite_extraction e ON e.pkid = o.fk_satellite_extraction
WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';
COMMENT ON VIEW uhai.sentinel2_observation_accepted IS 'Completed, scientifically accepted deliveries only. Not an ML-ready dataset: select versions explicitly and apply feature-specific quality, spatial and temporal policies.';


CREATE OR REPLACE FUNCTION uhai.check_thermal_observation_source()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE source record;
BEGIN
 SELECT p.mission,p.sensor,e.fk_satellite_grid INTO STRICT source
 FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
 JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform WHERE e.pkid=NEW.fk_satellite_extraction;
 IF (TG_TABLE_NAME='landsat_observation' AND (source.mission <> 'LANDSAT' OR source.sensor <> 'OLI_TIRS' OR source.fk_satellite_grid IS NULL)) OR
    (TG_TABLE_NAME='sentinel3_observation' AND (source.mission <> 'SENTINEL_3' OR source.sensor <> 'SLSTR' OR source.fk_satellite_grid IS NOT NULL)) THEN
  RAISE EXCEPTION USING ERRCODE='check_violation', MESSAGE='Thermal observation source or sampling geometry does not match table';
 END IF;
 RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_landsat_observation_source BEFORE INSERT OR UPDATE OF fk_satellite_extraction ON uhai.landsat_observation FOR EACH ROW EXECUTE FUNCTION uhai.check_thermal_observation_source();
CREATE OR REPLACE TRIGGER trg_sentinel3_observation_source BEFORE INSERT OR UPDATE OF fk_satellite_extraction ON uhai.sentinel3_observation FOR EACH ROW EXECUTE FUNCTION uhai.check_thermal_observation_source();
CREATE OR REPLACE VIEW uhai.landsat_observation_completed AS SELECT o.* FROM uhai.landsat_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.landsat_observation_accepted AS SELECT o.* FROM uhai.landsat_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';
CREATE OR REPLACE VIEW uhai.sentinel3_observation_completed AS SELECT o.* FROM uhai.sentinel3_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.sentinel3_observation_accepted AS SELECT o.* FROM uhai.sentinel3_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';

-- BEGIN MODEL DATASET POLICY v1 (2026-11-08)
-- Quality selection is distinct from global scientific acceptance.
CREATE OR REPLACE VIEW uhai.model_extraction_v1 AS
SELECT e.*,a.observed_at,a.product_id,a.source_collection,p.mission,
       g.srid,g.resolution_x,g.resolution_y,g.origin_x,g.origin_y
FROM uhai.satellite_extraction e
JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform
LEFT JOIN uhai.satellite_grid g ON g.pkid=e.fk_satellite_grid
WHERE e.import_status='completed' AND e.validation_status<>'rejected'
  AND e.provider='SIGEO' AND e.importer_version='1.1.0'
  -- Ambiguous corrected deliveries fail closed; resolve versions explicitly.
  AND NOT EXISTS (SELECT 1 FROM uhai.satellite_extraction other
      WHERE other.fk_satellite_acquisition=e.fk_satellite_acquisition
        AND other.fk_satellite_grid IS NOT DISTINCT FROM e.fk_satellite_grid
        AND other.import_status='completed' AND other.validation_status<>'rejected'
        AND other.pkid<>e.pkid);
COMMENT ON VIEW uhai.model_extraction_v1 IS 'Policy v1: completed unambiguous SIGEO 1.1.0 deliveries, including pending/flagged status explicitly. User confirmed delivery checksums and Arezzo municipal boundary on 2026-11-08. Not a change to scientific acceptance; SHA values remain locally computed provenance.';

CREATE OR REPLACE VIEW uhai.landsat_quality_v1 AS
SELECT o.* FROM uhai.landsat_observation o
JOIN uhai.model_extraction_v1 e ON e.pkid=o.fk_satellite_extraction
WHERE e.mission='LANDSAT' AND e.resolution_x=30 AND e.resolution_y=30
 AND o.surface_temperature IS NOT NULL AND o.uncertainty<=3
 AND o.qa_fill=0 AND o.qa_dilated_cloud=0 AND o.qa_cirrus=0
 AND o.qa_cloud=0 AND o.qa_cloud_shadow=0 AND o.qa_snow=0 AND o.qa_water=0;
CREATE OR REPLACE VIEW uhai.sentinel2_quality_v1 AS
SELECT o.* FROM uhai.sentinel2_observation o
JOIN uhai.model_extraction_v1 e ON e.pkid=o.fk_satellite_extraction
WHERE e.mission='SENTINEL_2' AND e.srid=32632
 AND e.resolution_x=20 AND e.resolution_y=20
 AND o.qa_clear AND o.scl IN (4,5)
 AND o.b03_valid AND o.b04_valid AND o.b08_valid AND o.b11_valid AND o.b12_valid;
CREATE OR REPLACE VIEW uhai.sentinel3_quality_v1 AS
SELECT o.* FROM uhai.sentinel3_observation o
JOIN uhai.model_extraction_v1 e ON e.pkid=o.fk_satellite_extraction
WHERE e.mission='SENTINEL_3' AND o.surface_temperature IS NOT NULL AND o.uncertainty<=3
 AND o.flag_land AND o.flag_day AND NOT o.flag_ocean AND NOT o.flag_inland_water
 AND NOT o.flag_unfilled AND NOT o.flag_cosmetic AND NOT o.flag_duplicate
 AND NOT o.flag_twilight AND NOT o.flag_snow AND NOT o.flag_summary_cloud
 AND NOT o.flag_summary_pointing;
COMMENT ON VIEW uhai.landsat_quality_v1 IS 'Land LST in Celsius, uncertainty <=3 K, excludes fill/cloud/cirrus/shadow/snow/water. No unreviewed temperature clipping. 30 m sampling is not native thermal resolution.';
COMMENT ON VIEW uhai.sentinel2_quality_v1 IS '20 m calibrated reflectances, all five bands valid, SCL vegetation/bare land and qa_clear. Explicit policy permits flagged resampling deliveries; no independent resampling certification. NDVI/NDMI recomputed after spatial aggregation.';
COMMENT ON VIEW uhai.sentinel3_quality_v1 IS 'Daytime land SLSTR LST, uncertainty <=3 K; excludes cloud, pointing, cosmetic, duplicate, unfilled, twilight, snow and water. Native centres, not square 1 km footprints.';

CREATE OR REPLACE FUNCTION uhai.model_dataset_v1(
 p_landsat_extraction bigint,p_sentinel2_extraction bigint,
 p_cell_size integer DEFAULT 120,p_cell_row integer DEFAULT NULL,p_cell_col integer DEFAULT NULL)
RETURNS TABLE(policy_version text,landsat_extraction_id bigint,sentinel2_extraction_id bigint,
 observed_at timestamptz,cell_row integer,cell_col integer,cell_size integer,
 geom public.geometry,surface_temperature double precision,target_valid_count bigint,
 target_coverage double precision,target_uncertainty double precision,
 b03 double precision,b04 double precision,b08 double precision,b11 double precision,b12 double precision,
 ndvi double precision,ndmi double precision,vegetation_fraction double precision,
 sentinel2_coverage double precision,sentinel2_age double precision,
 meteorology jsonb,sentinel3 jsonb)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ls record; s2 record;
BEGIN
 IF p_cell_size IS NULL OR p_cell_size<30 OR p_cell_size>600 OR p_cell_size%30<>0 THEN
  RAISE EXCEPTION 'Cell size must be a multiple of 30 between 30 and 600 metres';
 END IF;
 IF p_cell_row<0 OR p_cell_col<0 THEN
  RAISE EXCEPTION 'Cell row and column must be nonnegative';
 END IF;
 SELECT * INTO ls FROM uhai.model_extraction_v1 e
 WHERE e.pkid=p_landsat_extraction AND e.mission='LANDSAT' AND e.resolution_x=30 AND e.resolution_y=30;
 IF NOT FOUND THEN RAISE EXCEPTION 'Landsat extraction is unavailable or ambiguous under policy v1'; END IF;
 SELECT * INTO s2 FROM uhai.model_extraction_v1 e
 WHERE e.pkid=p_sentinel2_extraction AND e.mission='SENTINEL_2' AND e.srid=32632 AND e.resolution_x=20 AND e.resolution_y=20;
 IF NOT FOUND THEN RAISE EXCEPTION 'Sentinel-2 extraction is unavailable or ambiguous under policy v1'; END IF;
 IF s2.observed_at>ls.observed_at OR ls.observed_at-s2.observed_at>interval '72 hours' THEN
  RAISE EXCEPTION 'Sentinel-2 must precede Landsat by at most 72 hours';
 END IF;
 RETURN QUERY
 WITH target AS (
  SELECT (p.row/(p_cell_size/30))::integer r,(p.col/(p_cell_size/30))::integer c,
    avg(o.surface_temperature) temperature,count(*) n,max(o.uncertainty) uncertainty
  FROM uhai.landsat_quality_v1 o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
  WHERE o.fk_satellite_extraction=p_landsat_extraction
   AND (p_cell_row IS NULL OR p.row/(p_cell_size/30)=p_cell_row)
   AND (p_cell_col IS NULL OR p.col/(p_cell_size/30)=p_cell_col)
  GROUP BY 1,2 HAVING count(*)>=ceil(.75*(p_cell_size/30)*(p_cell_size/30))
 ), cells AS (
  SELECT t.*,public.ST_Transform(public.ST_MakeEnvelope(
    ls.origin_x+t.c*p_cell_size,ls.origin_y-(t.r+1)*p_cell_size,
    ls.origin_x+(t.c+1)*p_cell_size,ls.origin_y-t.r*p_cell_size,ls.srid),32632) footprint
  FROM target t
 ), weather AS MATERIALIZED (
  SELECT st.pkid station_id,st.code station_code,src.code provider,n.code network,
    c.code context,c.level_height,st.elevation,st.geom station_geom,
    t.pkid temperature_id,t.observed_at temperature_at,t.value air_temperature,
    h.pkid humidity_id,h.observed_at humidity_at,h.value relative_humidity
  FROM uhai.meteo_station st JOIN uhai.meteo_network n ON n.pkid=st.fk_meteo_network
  JOIN uhai.meteo_source src ON src.pkid=n.fk_meteo_source
  JOIN uhai.meteo_context c ON
   (src.code='CNR' AND n.code='AQ' AND c.code='INSTANT_4M') OR
   (src.code='ITIS' AND n.code='ITIS' AND c.code='INSTANT_UNKNOWN_LEVEL') OR
   (src.code='SKYTEL' AND n.code='STA' AND c.code='INSTANT_UNKNOWN_LEVEL') OR
   (src.code='MH' AND n.code='SIR' AND c.code='INSTANT_2M')
  JOIN LATERAL (
   SELECT o.* FROM uhai.meteo_observation o JOIN uhai.meteo_variable v ON v.pkid=o.fk_meteo_variable
   WHERE o.fk_meteo_station=st.pkid AND o.fk_meteo_context=c.pkid AND v.code='AIR_TEMP'
    AND o.observed_at BETWEEN ls.observed_at-interval '30 minutes' AND ls.observed_at
   ORDER BY o.observed_at DESC LIMIT 1) t ON true
  LEFT JOIN LATERAL (
   SELECT o.* FROM uhai.meteo_observation o JOIN uhai.meteo_variable v ON v.pkid=o.fk_meteo_variable
   WHERE o.fk_meteo_station=st.pkid AND o.fk_meteo_context=c.pkid AND v.code='REL_HUMIDITY'
    AND o.observed_at=t.observed_at
   LIMIT 1) h ON true
  WHERE public.ST_DWithin(st.geom::public.geography,
    public.ST_SetSRID(public.ST_MakePoint(11.88068,43.46276),4326)::public.geography,50000)
 ), slstr AS MATERIALIZED (
  SELECT o.*,e.observed_at acquisition_at
  FROM uhai.model_extraction_v1 e JOIN uhai.sentinel3_quality_v1 o ON o.fk_satellite_extraction=e.pkid
  WHERE e.observed_at BETWEEN ls.observed_at-interval '60 minutes' AND ls.observed_at
    AND o.row_reference_at BETWEEN ls.observed_at-interval '60 minutes' AND ls.observed_at-interval '60 seconds'
 )
 SELECT 'v1'::text,p_landsat_extraction,p_sentinel2_extraction,ls.observed_at,
  t.r,t.c,p_cell_size,public.ST_Centroid(t.footprint),t.temperature,t.n,
  t.n::double precision/((p_cell_size/30)*(p_cell_size/30)),t.uncertainty,
  f.b03,f.b04,f.b08,f.b11,f.b12,
  (f.b08-f.b04)/nullif(f.b08+f.b04,0),(f.b08-f.b11)/nullif(f.b08+f.b11,0),
  f.vegetation_fraction,f.coverage,extract(epoch FROM ls.observed_at-s2.observed_at)::double precision,
  coalesce(w.readings,'[]'::jsonb),z.reading
 FROM cells t
 JOIN LATERAL (
  SELECT sum(o.b03*a.area)/sum(a.area) b03,sum(o.b04*a.area)/sum(a.area) b04,
   sum(o.b08*a.area)/sum(a.area) b08,sum(o.b11*a.area)/sum(a.area) b11,
   sum(o.b12*a.area)/sum(a.area) b12,
   sum(CASE WHEN o.scl=4 THEN a.area ELSE 0 END)/sum(a.area) vegetation_fraction,
   sum(a.area)/public.ST_Area(t.footprint) coverage
  FROM uhai.satellite_pixel sp
  JOIN uhai.sentinel2_quality_v1 o ON o.fk_satellite_pixel=sp.pkid AND o.fk_satellite_extraction=p_sentinel2_extraction
  CROSS JOIN LATERAL (SELECT public.ST_Area(public.ST_Intersection(t.footprint,
    public.ST_MakeEnvelope(s2.origin_x+sp.col*20,s2.origin_y-(sp.row+1)*20,
     s2.origin_x+(sp.col+1)*20,s2.origin_y-sp.row*20,32632))) area) a
  WHERE sp.fk_satellite_grid=s2.fk_satellite_grid
   AND sp.col BETWEEN floor((public.ST_XMin(t.footprint)-s2.origin_x)/20)::integer
                  AND floor((public.ST_XMax(t.footprint)-s2.origin_x)/20)::integer
   AND sp.row BETWEEN floor((s2.origin_y-public.ST_YMax(t.footprint))/20)::integer
                  AND floor((s2.origin_y-public.ST_YMin(t.footprint))/20)::integer
   AND a.area>0
 ) f ON f.coverage>=.8
 LEFT JOIN LATERAL (
  SELECT jsonb_agg(to_jsonb(q)-'station_geom' ORDER BY q.provider,q.network) readings
  FROM (
   SELECT DISTINCT ON (w.provider,w.network) w.*,
    public.ST_Distance(w.station_geom::public.geography,
      public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography) distance,
    extract(epoch FROM ls.observed_at-w.temperature_at) age
   FROM weather w
   WHERE public.ST_DWithin(w.station_geom::public.geography,
    public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography,
    CASE WHEN w.provider='MH' THEN 30000 ELSE 5000 END)
   ORDER BY w.provider,w.network,public.ST_Distance(w.station_geom::public.geography,
    public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography),w.station_id
  ) q
 ) w ON true
 LEFT JOIN LATERAL (
  SELECT jsonb_build_object('observation_id',s.pkid,'extraction_id',s.fk_satellite_extraction,
   'surface_temperature',s.surface_temperature,'uncertainty',s.uncertainty,
   'acquisition_at',s.acquisition_at,'row_reference_at',s.row_reference_at,
   'distance',public.ST_Distance(s.geom::public.geography,
     public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography),
   'age',extract(epoch FROM ls.observed_at-s.row_reference_at)) reading
  FROM slstr s WHERE public.ST_DWithin(s.geom::public.geography,
   public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography,1500)
  ORDER BY s.acquisition_at DESC,public.ST_Distance(s.geom::public.geography,
    public.ST_Transform(public.ST_Centroid(t.footprint),4326)::public.geography),s.pkid LIMIT 1
 ) z ON true;
END;
$$;
COMMENT ON FUNCTION uhai.model_dataset_v1(bigint,bigint,integer,integer,integer) IS 'Retrospective LST dataset policy v1. Explicit extraction pair; preceding S2 <=72 h. Native Landsat grid cells (default provisional 120 m), >=75% valid target count, exact area weighted S2 >=80% full-cell coverage. Target uncertainty is maximum, not standard error. EPSG:32632 output centre; temperature Celsius, uncertainty K, distance metres, ages seconds. Latest preceding temperature <=30 min per station; humidity only at identical instant. Nearest available station per network <=5 km urban or <=30 km SIR. Weather/SLSTR optional, NULL means unavailable, no imputation. SLSTR row time approximate with 60 s guard. No real-time availability claim, no split/training, no global acceptance mutation. Row/col optional for bounded extraction; choose size using development dates, never final test.';
-- END MODEL DATASET POLICY v1

COMMIT;
