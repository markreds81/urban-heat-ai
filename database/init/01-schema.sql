-- Current development schema. Run against an empty database selected by psql.
-- No application data are seeded and no import function is invoked.
\set ON_ERROR_STOP on
BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
SELECT format('ALTER DATABASE %I SET timezone TO %L', current_database(), 'UTC') \gexec

-- Fresh database: original MeteoHub/SIR values and complete measurement context.
-- No catalog entries or observations are preloaded.
CREATE SCHEMA staging;
CREATE SEQUENCE staging.sir_unit_seq AS int4;
CREATE TABLE staging.sir_unit (
    pkid int4 PRIMARY KEY DEFAULT nextval('staging.sir_unit_seq'),
    code varchar(50) NOT NULL UNIQUE,
    name varchar(255) NOT NULL,
    wmo_uri text UNIQUE
);
ALTER SEQUENCE staging.sir_unit_seq OWNED BY staging.sir_unit.pkid;

CREATE SEQUENCE staging.sir_station_seq AS int4;
CREATE TABLE staging.sir_station (
    pkid int4 PRIMARY KEY DEFAULT nextval('staging.sir_station_seq'),
    source varchar(50) NOT NULL,
    network varchar(50) NOT NULL,
    external_id varchar(100),
    display_name varchar(255) NOT NULL,
    elevation double precision,
    geom public.geometry(Point,4326) NOT NULL
);
ALTER SEQUENCE staging.sir_station_seq OWNED BY staging.sir_station.pkid;
CREATE INDEX idx_sir_station_geom ON staging.sir_station USING gist(geom);
CREATE INDEX idx_sir_station_network ON staging.sir_station(source,network);

CREATE SEQUENCE staging.sir_variable_seq AS int4;
CREATE TABLE staging.sir_variable (
    pkid int4 PRIMARY KEY DEFAULT nextval('staging.sir_variable_seq'),
    code varchar(20) NOT NULL UNIQUE,
    name varchar(255),
    fk_sir_unit int4 REFERENCES staging.sir_unit(pkid),
    wmo_fxy varchar(6) GENERATED ALWAYS AS (
        CASE WHEN code ~ '^B[0-9]{5}$' THEN '0' || substring(code FROM 2) END
    ) STORED
);
ALTER SEQUENCE staging.sir_variable_seq OWNED BY staging.sir_variable.pkid;
CREATE INDEX idx_sir_variable_unit ON staging.sir_variable(fk_sir_unit);

CREATE SEQUENCE staging.sir_observation_seq AS int8;
CREATE TABLE staging.sir_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('staging.sir_observation_seq'),
    fk_sir_station int4 NOT NULL REFERENCES staging.sir_station(pkid),
    fk_sir_variable int4 NOT NULL REFERENCES staging.sir_variable(pkid),
    observed_at timestamptz NOT NULL,
    value double precision NOT NULL,
    level_type int4,
    level_value double precision,
    level_type2 int4,
    level_value2 double precision,
    timerange int4[] CHECK(timerange IS NULL OR cardinality(timerange)=3),
    reliable boolean,
    loaded int4 NOT NULL DEFAULT 0
);
ALTER SEQUENCE staging.sir_observation_seq OWNED BY staging.sir_observation.pkid;
CREATE INDEX idx_sir_observation_station_time ON staging.sir_observation(fk_sir_station,observed_at);
CREATE INDEX idx_sir_observation_variable_time ON staging.sir_observation(fk_sir_variable,observed_at);
CREATE UNIQUE INDEX uq_sir_observation ON staging.sir_observation
    (fk_sir_station,fk_sir_variable,observed_at,level_type,level_value,level_type2,level_value2,timerange)
    NULLS NOT DISTINCT;
COMMENT ON COLUMN staging.sir_observation.loaded IS 'Successful processing count; only zero is selected for operational import';
COMMENT ON TABLE staging.sir_observation IS 'Original decoded SIR/MeteoHub values in catalog units. No Celsius conversion in staging.';
COMMENT ON COLUMN staging.sir_station.elevation IS 'Station elevation in metres';

-- Fresh operational model; no data are promoted from staging automatically.
CREATE SCHEMA uhai;
CREATE SEQUENCE uhai.meteo_source_seq AS int4;
CREATE TABLE uhai.meteo_source (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_source_seq'),
    code varchar(50) NOT NULL UNIQUE CONSTRAINT ck_meteo_source_code_uppercase CHECK (code = upper(code)),
    display_name varchar(255) NOT NULL
);
ALTER SEQUENCE uhai.meteo_source_seq OWNED BY uhai.meteo_source.pkid;

CREATE SEQUENCE uhai.meteo_network_seq AS int4;
CREATE TABLE uhai.meteo_network (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_network_seq'),
    fk_meteo_source int4 NOT NULL REFERENCES uhai.meteo_source(pkid),
    code varchar(50) NOT NULL,
    display_name varchar(255) NOT NULL,
    CONSTRAINT uq_meteo_network_source UNIQUE(fk_meteo_source,code)
);
ALTER SEQUENCE uhai.meteo_network_seq OWNED BY uhai.meteo_network.pkid;
COMMENT ON COLUMN uhai.meteo_network.fk_meteo_source IS 'Current data provider for this network; historical delivery provenance belongs to import records';

CREATE SEQUENCE uhai.meteo_station_seq AS int4;
CREATE TABLE uhai.meteo_station (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_station_seq'),
    fk_meteo_network int4 NOT NULL REFERENCES uhai.meteo_network(pkid),
    code varchar(100) NOT NULL,
    display_name varchar(255) NOT NULL,
    elevation double precision,
    geom public.geometry(Point,4326) NOT NULL,
    CONSTRAINT uq_meteo_station_network_code UNIQUE(fk_meteo_network,code)
);
ALTER SEQUENCE uhai.meteo_station_seq OWNED BY uhai.meteo_station.pkid;
CREATE INDEX idx_meteo_station_geom ON uhai.meteo_station USING gist(geom);
CREATE INDEX idx_meteo_station_network ON uhai.meteo_station(fk_meteo_network);
COMMENT ON COLUMN uhai.meteo_station.elevation IS 'Station elevation in metres';
COMMENT ON COLUMN uhai.meteo_station.code IS 'Station identifier within its network; distinct from the human-readable display_name';

-- Raw source tables, loaded manually and never modified by the imports except
-- for their loaded markers. Values stay text exactly as delivered.

-- Superseded AirQino extract: the maintainer identified it as aggregated
-- (bucket_start_timestamp) and removed its operational observations on
-- 2026-10-09. It is kept only as original data; no importer reads it.
CREATE TABLE staging.meteo_airqino (
    station varchar,
    bucket_start_timestamp varchar,
    timezone varchar,
    extt varchar,
    rh varchar,
    latitude varchar,
    longitude varchar,
    loaded int4 NOT NULL DEFAULT 0
);
COMMENT ON TABLE staging.meteo_airqino IS 'Superseded aggregated AirQino extract, preserved as original data. Decommissioned: never promote it to uhai (use staging.meteo_airqino2).';
COMMENT ON COLUMN staging.meteo_airqino.loaded IS 'Historical marker of the decommissioned wide import; no current importer reads or writes it.';

CREATE TABLE staging.meteo_itis (
    dataora varchar,
    data varchar,
    ora varchar,
    numwindsamples varchar,
    outtemp varchar,
    maxouttemp varchar,
    minouttemp varchar,
    intemp varchar,
    pressure varchar,
    outhumidity varchar,
    inhumidity varchar,
    precipitation varchar,
    maxprecipitationrate varchar,
    windspeed varchar,
    maxwindspeed varchar,
    winddirection varchar,
    maxwinddirection varchar,
    solarrad varchar,
    maxsolarrad varchar,
    uv varchar,
    maxuv varchar,
    extrarad varchar,
    forecast varchar,
    et varchar,
    controllo varchar,
    spastamento_oo varchar,
    loaded int4 NOT NULL DEFAULT 0
);
COMMENT ON COLUMN staging.meteo_itis.loaded IS 'Incremented when every available supported measurement of the row was imported or recognized as identical';

CREATE TABLE staging.meteo_airqino2 (
    smart_id text,
    timestamp_utc text,
    latitude text,
    longitude text,
    temperature text,
    humidity text,
    loaded int4 NOT NULL DEFAULT 0
);
COMMENT ON TABLE staging.meteo_airqino2 IS 'Instantaneous AirQino readings: Celsius, relative humidity percent, UTC timestamps (confirmed by the maintainer)';
COMMENT ON COLUMN staging.meteo_airqino2.loaded IS 'Incremented when every available supported measurement of the row was imported or recognized as identical';

-- >>> meteo observation model
-- Long operational observations: one row per station, variable and instant.
-- The transition runner for existing databases executes this block verbatim
-- (scripts/transition_meteo_long.py); keep it free of psql meta-commands and
-- of objects defined outside it.

CREATE SEQUENCE uhai.meteo_variable_seq AS int4;
CREATE TABLE uhai.meteo_variable (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_variable_seq'),
    code varchar(50) NOT NULL UNIQUE CONSTRAINT ck_meteo_variable_code_uppercase CHECK (code = upper(code)),
    display_name varchar(100) NOT NULL,
    unit varchar(20) NOT NULL,
    description text,
    valid_min double precision,
    valid_max double precision,
    is_circular boolean NOT NULL DEFAULT false,
    CONSTRAINT ck_meteo_variable_valid_range CHECK (valid_min IS NULL OR valid_max IS NULL OR valid_min <= valid_max)
);
ALTER SEQUENCE uhai.meteo_variable_seq OWNED BY uhai.meteo_variable.pkid;
COMMENT ON TABLE uhai.meteo_variable IS 'Operational physical quantities, independent of provider names. Populated only by staging.ensure_meteo_catalog(); original units and BUFR descriptors stay in staging.sir_*';
COMMENT ON COLUMN uhai.meteo_variable.display_name IS 'Human-readable label of the variable';
COMMENT ON COLUMN uhai.meteo_variable.unit IS 'Unit of every uhai.meteo_observation.value for this variable; imports normalize declared source units to it';
COMMENT ON COLUMN uhai.meteo_variable.valid_min IS 'Inclusive physical plausibility bound enforced on insert (not a quality-control threshold); NULL = unbounded';
COMMENT ON COLUMN uhai.meteo_variable.valid_max IS 'Inclusive physical plausibility bound enforced on insert (not a quality-control threshold); NULL = unbounded';
COMMENT ON COLUMN uhai.meteo_variable.is_circular IS 'Angular quantity (e.g. wind direction): never average, interpolate or colour it on a linear scale';

-- Temporal processing and vertical level of a measurement. A 15-minute
-- accumulation is not an instantaneous value even when units coincide.
CREATE SEQUENCE uhai.meteo_context_seq AS int4;
CREATE TABLE uhai.meteo_context (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_context_seq'),
    code varchar(50) NOT NULL UNIQUE CONSTRAINT ck_meteo_context_code_uppercase CHECK (code = upper(code)),
    processing varchar(20) NOT NULL
        CONSTRAINT ck_meteo_context_processing CHECK (processing IN ('instant','sum','mean','min','max','unknown')),
    period_seconds int4 CONSTRAINT ck_meteo_context_period_positive CHECK (period_seconds > 0),
    level_type varchar(30) NOT NULL
        CONSTRAINT ck_meteo_context_level_type CHECK (level_type IN ('height_above_ground','ground_surface','unknown')),
    level_height double precision CONSTRAINT ck_meteo_context_level_height CHECK (level_height >= 0),
    description text NOT NULL,
    CONSTRAINT ck_meteo_context_period CHECK ((processing IN ('sum','mean','min','max')) = (period_seconds IS NOT NULL)),
    CONSTRAINT ck_meteo_context_level CHECK ((level_type = 'height_above_ground') = (level_height IS NOT NULL)),
    CONSTRAINT uq_meteo_context_definition UNIQUE NULLS NOT DISTINCT (processing, period_seconds, level_type, level_height)
);
ALTER SEQUENCE uhai.meteo_context_seq OWNED BY uhai.meteo_context.pkid;
COMMENT ON TABLE uhai.meteo_context IS 'Temporal processing and measurement level of observations. Populated only by staging.ensure_meteo_catalog()';
COMMENT ON COLUMN uhai.meteo_context.processing IS 'instant, or the statistic over period_seconds (sum/mean/min/max); unknown when the source does not document it';
COMMENT ON COLUMN uhai.meteo_context.period_seconds IS 'Duration of the statistical processing interval in seconds; the interval ends at observed_at. NULL for instant/unknown';
COMMENT ON COLUMN uhai.meteo_context.level_height IS 'Height above ground in metres when level_type = height_above_ground';

CREATE SEQUENCE uhai.meteo_observation_seq AS int8;
CREATE TABLE uhai.meteo_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.meteo_observation_seq'),
    fk_meteo_station int4 NOT NULL REFERENCES uhai.meteo_station(pkid),
    fk_meteo_variable int4 NOT NULL REFERENCES uhai.meteo_variable(pkid),
    fk_meteo_context int4 NOT NULL REFERENCES uhai.meteo_context(pkid),
    observed_at timestamptz NOT NULL,
    value double precision NOT NULL,
    registered_at timestamptz,
    CONSTRAINT uq_meteo_observation UNIQUE (fk_meteo_station, fk_meteo_variable, observed_at),
    CONSTRAINT ck_meteo_observation_value_finite CHECK (value > '-Infinity'::float8 AND value < 'Infinity'::float8)
);
ALTER SEQUENCE uhai.meteo_observation_seq OWNED BY uhai.meteo_observation.pkid;
-- Station/variable/time series use uq_meteo_observation; availability and the
-- map layer filter one variable over a time window across stations.
CREATE INDEX idx_meteo_observation_variable_time ON uhai.meteo_observation (fk_meteo_variable, observed_at);
COMMENT ON TABLE uhai.meteo_observation IS 'One available measurement per station, variable and instant; missing values have no row. Context (temporal processing, level) is fixed per station/variable by the imports.';
COMMENT ON COLUMN uhai.meteo_observation.value IS 'Measured value in uhai.meteo_variable.unit; finite, within the variable''s plausibility bounds';
COMMENT ON COLUMN uhai.meteo_observation.observed_at IS 'Time the station observed the event; for interval statistics, the end of the interval';
COMMENT ON COLUMN uhai.meteo_observation.registered_at IS 'Time the source system registered the event, supplied by that source. NULL when unavailable; never the UHAI ingestion time';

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
CREATE TRIGGER trg_meteo_observation_value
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

-- Reviewed operational catalog. Changing a definition is a deliberate act:
-- staging.ensure_meteo_catalog() refuses to relabel stored entries.
CREATE OR REPLACE FUNCTION staging.meteo_variable_definitions()
RETURNS TABLE (ordinal int, code text, display_name text, unit text, description text,
    valid_min float8, valid_max float8, is_circular boolean)
LANGUAGE sql IMMUTABLE AS $$
    VALUES
    (1, 'AIR_TEMP', 'Air temperature', '°C',
        'Air temperature in degrees Celsius. Height and temporal processing are given by the observation context.',
        -273.15::float8, NULL::float8, false),
    (2, 'REL_HUMIDITY', 'Relative humidity', '%',
        'Relative humidity of air in percent (0-100).',
        0::float8, 100::float8, false),
    (3, 'ATM_PRESSURE', 'Atmospheric pressure', 'hPa',
        'Atmospheric pressure at the station (not reduced to mean sea level), in hectopascals.',
        0::float8, NULL::float8, false),
    (4, 'WIND_SPEED', 'Wind speed', 'm/s',
        'Horizontal wind speed in metres per second.',
        0::float8, NULL::float8, false),
    (5, 'WIND_DIRECTION', 'Wind direction', '°',
        'Direction from which the wind blows, in degrees clockwise from true north (WMO unit "degree true"). Circular quantity.',
        0::float8, 360::float8, true),
    (6, 'PRECIPITATION', 'Precipitation', 'mm',
        'Total precipitation amount as liquid water equivalent (1 kg m-2 = 1 mm) accumulated over the context period ending at observed_at. Not an intensity.',
        0::float8, NULL::float8, false)
$$;

CREATE OR REPLACE FUNCTION staging.meteo_context_definitions()
RETURNS TABLE (ordinal int, code text, processing text, period_seconds int4,
    level_type text, level_height float8, description text)
LANGUAGE sql IMMUTABLE AS $$
    VALUES
    (1, 'INSTANT_2M', 'instant', NULL::int4, 'height_above_ground', 2::float8,
        'Instantaneous value at 2 m above ground (DB-All.e level 103/2000 mm, time range 254)'),
    (2, 'INSTANT_10M', 'instant', NULL::int4, 'height_above_ground', 10::float8,
        'Instantaneous value at 10 m above ground (DB-All.e level 103/10000 mm, time range 254)'),
    (3, 'INSTANT_SURFACE', 'instant', NULL::int4, 'ground_surface', NULL::float8,
        'Instantaneous value at the ground or water surface (DB-All.e level 1, time range 254)'),
    (4, 'SUM_900S_SURFACE', 'sum', 900, 'ground_surface', NULL::float8,
        'Accumulation over the 900 s ending at observed_at, ground or water surface (DB-All.e level 1, time range [1,0,900])'),
    (5, 'INSTANT_UNKNOWN_LEVEL', 'instant', NULL::int4, 'unknown', NULL::float8,
        'Instantaneous value; sensor height not documented by the source'),
    (6, 'UNSPECIFIED', 'unknown', NULL::int4, 'unknown', NULL::float8,
        'Temporal processing (instantaneous or interval statistic) and sensor height not documented by the source')
$$;

-- Inserts missing catalog entries (idempotent) and fails if an existing entry
-- differs from the reviewed definition. Never invoked by initialization.
CREATE OR REPLACE FUNCTION staging.ensure_meteo_catalog()
RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    mismatch text;
BEGIN
    LOCK TABLE uhai.meteo_variable, uhai.meteo_context IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_variable (code, display_name, unit, description, valid_min, valid_max, is_circular)
        SELECT d.code, d.display_name, d.unit, d.description, d.valid_min, d.valid_max, d.is_circular
        FROM staging.meteo_variable_definitions() d ORDER BY d.ordinal
        ON CONFLICT (code) DO NOTHING;
    SELECT string_agg(v.code, ', ' ORDER BY v.code) INTO mismatch
        FROM staging.meteo_variable_definitions() d JOIN uhai.meteo_variable v ON v.code = d.code
        WHERE (v.display_name::text, v.unit::text, v.description, v.valid_min, v.valid_max, v.is_circular)
            IS DISTINCT FROM (d.display_name, d.unit, d.description, d.valid_min, d.valid_max, d.is_circular);
    IF mismatch IS NOT NULL THEN
        RAISE EXCEPTION 'uhai.meteo_variable entries differ from the reviewed catalog: %; resolve explicitly, never relabel', mismatch;
    END IF;

    INSERT INTO uhai.meteo_context (code, processing, period_seconds, level_type, level_height, description)
        SELECT d.code, d.processing, d.period_seconds, d.level_type, d.level_height, d.description
        FROM staging.meteo_context_definitions() d ORDER BY d.ordinal
        ON CONFLICT (code) DO NOTHING;
    SELECT string_agg(c.code, ', ' ORDER BY c.code) INTO mismatch
        FROM staging.meteo_context_definitions() d JOIN uhai.meteo_context c ON c.code = d.code
        WHERE (c.processing::text, c.period_seconds, c.level_type::text, c.level_height, c.description)
            IS DISTINCT FROM (d.processing, d.period_seconds, d.level_type, d.level_height, d.description);
    IF mismatch IS NOT NULL THEN
        RAISE EXCEPTION 'uhai.meteo_context entries differ from the reviewed catalog: %; resolve explicitly, never relabel', mismatch;
    END IF;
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
        RAISE EXCEPTION 'Unknown operational variable or context code; run staging.ensure_meteo_catalog()';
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
--   discordant coordinates (AirQino only; see staging.import_airqino2).
CREATE OR REPLACE FUNCTION staging.import_sir(p_replay boolean DEFAULT false)
RETURNS TABLE (rows_read bigint, rows_loaded bigint, rows_rejected bigint,
    measurements_inserted bigint, measurements_duplicate bigint, measurements_invalid bigint,
    measurements_conflict bigint, measurements_unsupported bigint,
    stations_inserted bigint, coordinates_updated bigint, coordinate_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp
    SET client_min_messages = warning AS $$
DECLARE
    provider_id int4;
    network_id int4;
    promoted record;
BEGIN
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    PERFORM staging.ensure_meteo_catalog();
    LOCK TABLE staging.sir_observation IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE staging.sir_station, staging.sir_variable, staging.sir_unit IN SHARE MODE;
    LOCK TABLE uhai.meteo_source, uhai.meteo_network, uhai.meteo_station,
        uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source (code, display_name) VALUES ('MH', 'MeteoHub')
        ON CONFLICT (code) DO NOTHING;
    SELECT pkid INTO STRICT provider_id FROM uhai.meteo_source WHERE code = 'MH';
    INSERT INTO uhai.meteo_network (fk_meteo_source, code, display_name)
        VALUES (provider_id, 'SIR', 'SIR Toscana') ON CONFLICT (fk_meteo_source, code) DO NOTHING;
    SELECT pkid INTO STRICT network_id FROM uhai.meteo_network
        WHERE fk_meteo_source = provider_id AND code = 'SIR';
    PERFORM staging.create_meteo_import_tables();

    DROP TABLE IF EXISTS pg_temp.sir_import_row;
    CREATE TEMP TABLE sir_import_row ON COMMIT DROP AS
    SELECT o.pkid AS row_pkid, (p_replay OR o.loaded = 0) AS selected,
           o.observed_at, o.value, s.display_name, s.elevation, s.geom,
           -- Synthetic code: MD5 of the EPSG:4326 point EWKB in fixed XDR byte
           -- order (no official identifier exists in the extract).
           'SIR-' || md5(encode(public.ST_AsEWKB(s.geom, 'XDR'), 'hex')) AS station_code,
           map.variable_code, map.context_code, map.divisor, map.offset_value,
           (s.source = 'meteohub' AND s.network = 'sir-toscana' AND map.variable_code IS NOT NULL) AS supported,
           u.code IS NOT DISTINCT FROM map.unit_code AS unit_ok,
           (NOT isfinite(o.observed_at) OR public.ST_IsEmpty(s.geom)
            OR NOT (public.ST_X(s.geom) BETWEEN -180 AND 180)
            OR NOT (public.ST_Y(s.geom) BETWEEN -90 AND 90)) AS rejected
    FROM staging.sir_observation o
    JOIN staging.sir_station s ON s.pkid = o.fk_sir_station
    JOIN staging.sir_variable v ON v.pkid = o.fk_sir_variable
    LEFT JOIN staging.sir_unit u ON u.pkid = v.fk_sir_unit
    LEFT JOIN staging.sir_measurement_mapping() map
      ON map.sir_code = v.code
     AND o.level_type IS NOT DISTINCT FROM map.level_type
     AND o.level_value IS NOT DISTINCT FROM map.level_value
     AND o.level_type2 IS NULL AND o.level_value2 IS NULL
     AND o.timerange IS NOT DISTINCT FROM map.timerange;

    -- Collocated staging stations with different metadata, or an existing
    -- operational station with other metadata: resolve manually.
    UPDATE pg_temp.sir_import_row r SET rejected = true
    WHERE r.supported AND NOT r.rejected AND (
        r.station_code IN (SELECT station_code FROM pg_temp.sir_import_row WHERE supported
                           GROUP BY station_code
                           HAVING count(DISTINCT format('%s|%s', display_name, elevation)) > 1)
        OR EXISTS (SELECT 1 FROM uhai.meteo_station st
                   WHERE st.fk_meteo_network = network_id AND st.code = r.station_code
                     AND (public.ST_AsEWKB(st.geom, 'XDR') IS DISTINCT FROM public.ST_AsEWKB(r.geom, 'XDR')
                          OR st.elevation IS DISTINCT FROM r.elevation
                          OR st.display_name IS DISTINCT FROM r.display_name)));

    WITH needed AS (
        SELECT DISTINCT ON (r.station_code) r.station_code, r.display_name, r.elevation, r.geom
        FROM pg_temp.sir_import_row r
        WHERE r.selected AND r.supported AND NOT r.rejected AND r.unit_ok
          AND NOT EXISTS (SELECT 1 FROM uhai.meteo_station st
                          WHERE st.fk_meteo_network = network_id AND st.code = r.station_code)
        ORDER BY r.station_code
    ), created AS (
        INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, elevation, geom)
        SELECT network_id, station_code, display_name, elevation, geom FROM needed ORDER BY station_code
        RETURNING pkid
    )
    INSERT INTO pg_temp.meteo_import_new_station SELECT pkid FROM created;

    INSERT INTO pg_temp.meteo_import_measurement
        (row_ref, selected, station_code, station_pkid, variable_code, context_code, observed_at, value, status)
    SELECT r.row_pkid::text, r.selected, r.station_code, st.pkid, r.variable_code, r.context_code, r.observed_at,
           CASE WHEN r.unit_ok THEN r.value / r.divisor + r.offset_value END,
           CASE WHEN NOT r.unit_ok THEN 'invalid' END
    FROM pg_temp.sir_import_row r
    LEFT JOIN uhai.meteo_station st ON st.fk_meteo_network = network_id AND st.code = r.station_code
    WHERE r.supported AND NOT r.rejected;

    promoted := staging.promote_meteo_measurements();
    stations_inserted := staging.finish_meteo_new_stations();
    coordinates_updated := 0;
    coordinate_conflicts := 0;

    SELECT count(*), count(*) FILTER (WHERE supported AND rejected), count(*) FILTER (WHERE NOT supported)
        INTO rows_read, rows_rejected, measurements_unsupported
        FROM pg_temp.sir_import_row WHERE selected;
    rows_loaded := 0;
    IF NOT p_replay THEN
        UPDATE staging.sir_observation o SET loaded = loaded + 1
            FROM staging.complete_meteo_import_rows() c WHERE o.pkid = c.row_ref::int8;
        GET DIAGNOSTICS rows_loaded = ROW_COUNT;
    END IF;
    measurements_inserted := promoted.measurements_inserted;
    measurements_duplicate := promoted.measurements_duplicate;
    measurements_invalid := promoted.measurements_invalid;
    measurements_conflict := promoted.measurements_conflict;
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
    provider_id int4;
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
    PERFORM staging.ensure_meteo_catalog();
    LOCK TABLE staging.meteo_itis IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_source, uhai.meteo_network, uhai.meteo_station,
        uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source (code, display_name) VALUES ('ITIS', 'ITIS G. Galileo Arezzo')
        ON CONFLICT (code) DO NOTHING;
    SELECT pkid INTO STRICT provider_id FROM uhai.meteo_source WHERE code = 'ITIS';
    INSERT INTO uhai.meteo_network (fk_meteo_source, code, display_name)
        VALUES (provider_id, 'ITIS', 'ITIS Arezzo') ON CONFLICT (fk_meteo_source, code) DO NOTHING;
    SELECT pkid INTO STRICT network_id FROM uhai.meteo_network
        WHERE fk_meteo_source = provider_id AND code = 'ITIS';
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
    provider_id int4;
    network_id int4;
    context_id int4;
    promoted record;
    conflict record;
BEGIN
    IF p_replay IS NULL THEN
        RAISE EXCEPTION 'p_replay must be true or false';
    END IF;
    PERFORM staging.ensure_meteo_catalog();
    LOCK TABLE staging.meteo_airqino2 IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_source, uhai.meteo_network, uhai.meteo_station,
        uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source (code, display_name) VALUES ('CNR', 'CNR')
        ON CONFLICT (code) DO NOTHING;
    SELECT pkid INTO STRICT provider_id FROM uhai.meteo_source WHERE code = 'CNR';
    INSERT INTO uhai.meteo_network (fk_meteo_source, code, display_name)
        VALUES (provider_id, 'AQ', 'AirQino') ON CONFLICT (fk_meteo_source, code) DO NOTHING;
    SELECT pkid INTO STRICT network_id FROM uhai.meteo_network
        WHERE fk_meteo_source = provider_id AND code = 'AQ';
    SELECT pkid INTO STRICT context_id FROM uhai.meteo_context WHERE code = 'INSTANT_UNKNOWN_LEVEL';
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
    SELECT m.row_ctid::text, m.selected, m.station_code, st.pkid, m.variable_code, 'INSTANT_UNKNOWN_LEVEL',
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
COMMENT ON FUNCTION staging.import_airqino2(boolean) IS 'Promote instantaneous AirQino temperature (AIR_TEMP) and relative humidity (REL_HUMIDITY), context INSTANT_UNKNOWN_LEVEL, provider CNR / network AQ. Station position from the most recent non-ambiguous admissible reading of the whole staging table. p_replay = true rereads every row and leaves loaded untouched.';
-- <<< meteo observation model

COMMIT;
