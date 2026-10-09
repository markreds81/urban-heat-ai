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

CREATE SEQUENCE uhai.meteo_observation_seq AS int8;
CREATE TABLE uhai.meteo_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.meteo_observation_seq'),
    fk_meteo_station int4 NOT NULL REFERENCES uhai.meteo_station(pkid),
    observed_at timestamptz NOT NULL,
    registered_at timestamptz,
    temperature double precision,
    humidity double precision,
    CONSTRAINT uq_meteo_observation UNIQUE(fk_meteo_station,observed_at),
    CONSTRAINT ck_meteo_has_value CHECK(temperature IS NOT NULL OR humidity IS NOT NULL),
    CONSTRAINT ck_meteo_temperature CHECK(temperature >= -273.15 AND temperature < 'Infinity'::float8),
    CONSTRAINT ck_meteo_humidity CHECK(humidity BETWEEN 0 AND 100)
);
ALTER SEQUENCE uhai.meteo_observation_seq OWNED BY uhai.meteo_observation.pkid;
CREATE INDEX idx_meteo_observation_time ON uhai.meteo_observation(observed_at);
COMMENT ON COLUMN uhai.meteo_observation.temperature IS 'Air temperature in degrees Celsius; convert during import from an explicitly declared source unit';
COMMENT ON COLUMN uhai.meteo_observation.humidity IS 'Relative humidity in percent, 0..100. NULL means unavailable';
COMMENT ON TABLE uhai.meteo_observation IS 'One instantaneous record per source station and UTC instant. Do not merge aggregates or incompatible contexts.';
COMMENT ON COLUMN uhai.meteo_station.elevation IS 'Station elevation in metres';
COMMENT ON COLUMN uhai.meteo_observation.observed_at IS 'Time the station observed the event';
COMMENT ON COLUMN uhai.meteo_observation.registered_at IS 'Time the source system registered the event, supplied by that source. NULL when unavailable; never the UHAI ingestion time';
COMMENT ON COLUMN uhai.meteo_station.code IS 'Station identifier within its network; distinct from the human-readable display_name';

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
COMMENT ON COLUMN staging.meteo_airqino.loaded IS 'Successful processing count; import selects only zero. Invalid rows remain zero.';

-- Install the function only. This file never invokes it.
-- Source table: the manually loaded raw table is staging.meteo_airqino.
-- Raw measurements are preserved; only loaded is updated after successful processing.
CREATE OR REPLACE FUNCTION staging.import_airqino(
    p_temperature_unit text,
    p_humidity_unit text,
    p_bucket_start_is_observation_time boolean DEFAULT false
)
RETURNS TABLE (
    rows_read bigint,
    stations_inserted bigint,
    observations_inserted bigint,
    duplicates_skipped bigint
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    raw record;
    stamp_parts text[];
    offset_parts text[];
    station_code text;
    station_pkid int4;
    provider_pkid int4;
    network_pkid int4;
    observation_pkid int8;
    source_month int;
    offset_minutes int;
    measured_at timestamptz;
    local_stamp timestamp;
    temperature_value float8;
    humidity_value float8;
    latitude_value float8;
    longitude_value float8;
    stored_temperature float8;
    stored_humidity float8;
    stored_name text;
    stored_longitude float8;
    stored_latitude float8;
    affected bigint;
    previous_stations bigint;
    previous_observations bigint;
    previous_duplicates bigint;
BEGIN
    -- The source extract alone does not establish units or bucket semantics.
    -- Require explicit caller choices instead of inferring them from values.
    IF p_temperature_unit IS NULL OR p_temperature_unit NOT IN ('C', 'K') THEN
        RAISE EXCEPTION 'Specify the verified source temperature unit: C or K';
    END IF;
    IF p_humidity_unit IS DISTINCT FROM '%' THEN
        RAISE EXCEPTION 'This importer requires verified relative humidity in percent (%%)';
    END IF;
    IF p_bucket_start_is_observation_time IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Confirm bucket_start_timestamp may be mapped to observed_at; aggregated buckets require a different operational model';
    END IF;

    rows_read := 0;
    stations_inserted := 0;
    observations_inserted := 0;
    duplicates_skipped := 0;

    -- Stable source snapshot and serialized operational writes for idempotence.
    LOCK TABLE staging.meteo_airqino IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_source, uhai.meteo_network, uhai.meteo_station,
        uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source(code,display_name) VALUES ('CNR','CNR')
        ON CONFLICT(code) DO NOTHING;
    SELECT pkid INTO STRICT provider_pkid FROM uhai.meteo_source WHERE code='CNR';
    INSERT INTO uhai.meteo_network(fk_meteo_source,code,display_name)
        VALUES (provider_pkid,'AQ','AirQino') ON CONFLICT(fk_meteo_source,code) DO NOTHING;
    SELECT pkid INTO STRICT network_pkid FROM uhai.meteo_network
        WHERE fk_meteo_source=provider_pkid AND code='AQ';
    FOR raw IN
        SELECT ctid AS row_id, station, bucket_start_timestamp, timezone, extt, rh, latitude, longitude
        FROM staging.meteo_airqino WHERE loaded = 0 ORDER BY ctid
    LOOP
        rows_read := rows_read + 1;
        previous_stations := stations_inserted;
        previous_observations := observations_inserted;
        previous_duplicates := duplicates_skipped;
        -- A per-row subtransaction rolls back partial inserts on invalid input.
        BEGIN
            IF nullif(btrim(raw.timezone), '') IS NULL OR EXISTS (
                SELECT 1 FROM unnest(ARRAY[raw.extt, raw.rh, raw.latitude, raw.longitude]) AS v(value)
                WHERE lower(btrim(value)) = 'nan'
            ) THEN
                CONTINUE;
            END IF;
            station_code := nullif(btrim(raw.station), '');
            IF station_code IS NULL OR length(station_code) > 100 THEN
                RAISE EXCEPTION 'Missing station code or code longer than 100 characters';
            END IF;

            -- Explicit English month parsing: independent of DateStyle/lc_time.
            stamp_parts := regexp_match(btrim(raw.bucket_start_timestamp),
                '^([0-9]{2})-([A-Za-z]{3})-([0-9]{4}) ([0-9]{2}):([0-9]{2}):([0-9]{2})$');
            offset_parts := regexp_match(btrim(raw.timezone), '^([+-])([0-9]{2}):([0-9]{2})$');
            IF stamp_parts IS NULL OR offset_parts IS NULL THEN
                RAISE EXCEPTION 'Expected DD-Mon-YYYY HH:MM:SS and an explicit offset +/-HH:MM';
            END IF;
            source_month := array_position(
                ARRAY['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'],
                lower(stamp_parts[2]));
            IF source_month IS NULL OR stamp_parts[4]::int > 23
                OR stamp_parts[5]::int > 59 OR stamp_parts[6]::int > 59 THEN
                RAISE EXCEPTION 'Invalid month or time';
            END IF;
            IF offset_parts[2]::int > 14 OR offset_parts[3]::int > 59
                OR (offset_parts[2]::int = 14 AND offset_parts[3]::int <> 0) THEN
                RAISE EXCEPTION 'Invalid UTC offset';
            END IF;
            local_stamp := make_timestamp(stamp_parts[3]::int, source_month, stamp_parts[1]::int,
                stamp_parts[4]::int, stamp_parts[5]::int, stamp_parts[6]::float8);
            offset_minutes := (offset_parts[2]::int * 60 + offset_parts[3]::int)
                * CASE offset_parts[1] WHEN '-' THEN -1 ELSE 1 END;
            measured_at := (local_stamp - make_interval(mins => offset_minutes)) AT TIME ZONE 'UTC';

            latitude_value := nullif(btrim(raw.latitude), '')::float8;
            longitude_value := nullif(btrim(raw.longitude), '')::float8;
            IF latitude_value IS NULL OR longitude_value IS NULL
                OR NOT (latitude_value BETWEEN -90 AND 90)
                OR NOT (longitude_value BETWEEN -180 AND 180) THEN
                RAISE EXCEPTION 'Coordinates must be finite EPSG:4326 longitude/latitude';
            END IF;
            temperature_value := nullif(btrim(raw.extt), '')::float8;
            humidity_value := nullif(btrim(raw.rh), '')::float8;
            IF p_temperature_unit = 'K' THEN
                temperature_value := temperature_value - 273.15;
            END IF;
            IF temperature_value IS NULL AND humidity_value IS NULL THEN
                RAISE EXCEPTION 'Both temperature and humidity are missing';
            END IF;
            IF temperature_value IS NOT NULL AND NOT
                (temperature_value >= -273.15 AND temperature_value < 'Infinity'::float8) THEN
                RAISE EXCEPTION 'Invalid/nonfinite temperature';
            END IF;
            IF humidity_value IS NOT NULL AND NOT (humidity_value BETWEEN 0 AND 100) THEN
                RAISE EXCEPTION 'Relative humidity must be between 0 and 100 percent';
            END IF;

            SELECT s.pkid, s.display_name, public.ST_X(s.geom), public.ST_Y(s.geom)
            INTO station_pkid, stored_name, stored_longitude, stored_latitude
            FROM uhai.meteo_station s
            WHERE s.fk_meteo_network = network_pkid AND s.code = station_code;
            IF NOT FOUND THEN
                INSERT INTO uhai.meteo_station
                    (fk_meteo_network, code, display_name, geom)
                VALUES (network_pkid, station_code, station_code,
                    public.ST_SetSRID(public.ST_MakePoint(longitude_value, latitude_value), 4326))
                RETURNING pkid INTO station_pkid;
                stations_inserted := stations_inserted + 1;
            ELSIF stored_longitude IS DISTINCT FROM longitude_value
                OR stored_latitude IS DISTINCT FROM latitude_value THEN
                RAISE EXCEPTION 'Station coordinates conflict with the existing station; resolve before import';
            END IF;

            SELECT o.pkid, o.temperature, o.humidity
            INTO observation_pkid, stored_temperature, stored_humidity
            FROM uhai.meteo_observation o
            WHERE o.fk_meteo_station = station_pkid AND o.observed_at = measured_at;
            IF FOUND THEN
                IF stored_temperature IS DISTINCT FROM temperature_value
                    OR stored_humidity IS DISTINCT FROM humidity_value THEN
                    RAISE EXCEPTION 'Conflicting observation at %; no values overwritten', measured_at;
                END IF;
                duplicates_skipped := duplicates_skipped + 1;
            ELSE
                INSERT INTO uhai.meteo_observation
                    (fk_meteo_station, observed_at, registered_at, temperature, humidity)
                VALUES (station_pkid, measured_at, NULL, temperature_value, humidity_value);
                GET DIAGNOSTICS affected = ROW_COUNT;
                observations_inserted := observations_inserted + affected;
            END IF;
            UPDATE staging.meteo_airqino SET loaded = loaded + 1 WHERE ctid = raw.row_id;
        EXCEPTION WHEN data_exception OR raise_exception THEN
            -- PL/pgSQL variables do not roll back with the per-row writes.
            stations_inserted := previous_stations;
            observations_inserted := previous_observations;
            duplicates_skipped := previous_duplicates;
            RAISE WARNING 'Skipped AirQuino input row %, station %: %', rows_read, raw.station, SQLERRM;
        END;
    END LOOP;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_airqino(text,text,boolean) IS
    'Explicit manual AirQuino promotion from staging.meteo_airqino. Provider CNR/network AQ (AirQino); verified units and observation-time semantics required. Never invoked by initialization.';

-- Only instantaneous air temperature / relative humidity at 2 m are supported.
CREATE OR REPLACE FUNCTION staging.import_sir()
RETURNS TABLE(rows_read bigint, rows_loaded bigint, rows_skipped bigint,
              stations_inserted bigint, observations_inserted bigint,
              observations_updated bigint, duplicates_skipped bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    raw record;
    provider_id int4;
    network_id int4;
    station_id int4;
    station_code text;
    existing_station record;
    existing_observation record;
    converted float8;
    new_station boolean;
    action text;
BEGIN
    rows_read := 0; rows_loaded := 0; rows_skipped := 0;
    stations_inserted := 0; observations_inserted := 0;
    observations_updated := 0; duplicates_skipped := 0;
    LOCK TABLE staging.sir_observation IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE staging.sir_station, staging.sir_variable, staging.sir_unit IN SHARE MODE;
    LOCK TABLE uhai.meteo_source, uhai.meteo_network, uhai.meteo_station,
        uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source(code,display_name) VALUES ('MH','MeteoHub')
        ON CONFLICT(code) DO NOTHING;
    SELECT pkid INTO STRICT provider_id FROM uhai.meteo_source WHERE code='MH';
    INSERT INTO uhai.meteo_network(fk_meteo_source,code,display_name)
        VALUES(provider_id,'SIR','SIR Toscana') ON CONFLICT(fk_meteo_source,code) DO NOTHING;
    SELECT pkid INTO STRICT network_id FROM uhai.meteo_network
        WHERE fk_meteo_source=provider_id AND code='SIR';
    FOR raw IN
        SELECT o.*, v.code AS variable_code, u.code AS unit_code,
               s.source, s.network, s.geom, s.display_name, s.elevation
        FROM staging.sir_observation o
        JOIN staging.sir_station s ON s.pkid=o.fk_sir_station
        JOIN staging.sir_variable v ON v.pkid=o.fk_sir_variable
        LEFT JOIN staging.sir_unit u ON u.pkid=v.fk_sir_unit
        WHERE o.loaded=0 ORDER BY o.pkid
    LOOP
        rows_read := rows_read + 1;
        BEGIN
            IF raw.source <> 'meteohub' OR raw.network <> 'sir-toscana'
                OR raw.variable_code NOT IN ('B12101','B13003')
                OR raw.level_type IS DISTINCT FROM 103
                OR raw.level_value IS DISTINCT FROM 2000::float8
                OR raw.level_type2 IS NOT NULL OR raw.level_value2 IS NOT NULL
                OR raw.timerange IS DISTINCT FROM ARRAY[254,0,0] THEN
                rows_skipped := rows_skipped + 1;
                CONTINUE;
            END IF;
            IF (raw.variable_code='B12101' AND raw.unit_code IS DISTINCT FROM 'K')
                OR (raw.variable_code='B13003' AND raw.unit_code IS DISTINCT FROM '%') THEN
                RAISE EXCEPTION 'Unexpected or missing unit for %', raw.variable_code;
            END IF;
            converted := CASE WHEN raw.variable_code='B12101' THEN raw.value-273.15 ELSE raw.value END;
            IF NOT isfinite(raw.observed_at)
                OR NOT (public.ST_X(raw.geom) BETWEEN -180 AND 180)
                OR NOT (public.ST_Y(raw.geom) BETWEEN -90 AND 90)
                OR public.ST_IsEmpty(raw.geom)
                OR (raw.variable_code='B12101' AND NOT (converted >= -273.15 AND converted < 'Infinity'::float8))
                OR (raw.variable_code='B13003' AND NOT (converted BETWEEN 0 AND 100)) THEN
                RAISE EXCEPTION 'Invalid timestamp, coordinates or measurement';
            END IF;
            -- Fixed byte order makes the code independent of machine architecture.
            station_code := 'SIR-' || md5(encode(public.ST_AsEWKB(raw.geom,'XDR'),'hex'));
            SELECT * INTO existing_station FROM uhai.meteo_station
                WHERE fk_meteo_network=network_id AND code=station_code;
            new_station := NOT FOUND;
            IF new_station THEN
                INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,elevation,geom)
                    VALUES(network_id,station_code,raw.display_name,raw.elevation,raw.geom)
                    RETURNING pkid INTO station_id;
            ELSE
                station_id := existing_station.pkid;
                IF public.ST_AsEWKB(existing_station.geom,'XDR') IS DISTINCT FROM public.ST_AsEWKB(raw.geom,'XDR')
                    OR existing_station.elevation IS DISTINCT FROM raw.elevation
                    OR existing_station.display_name IS DISTINCT FROM raw.display_name THEN
                    RAISE EXCEPTION 'Conflicting station metadata for %',station_code;
                END IF;
            END IF;
            SELECT * INTO existing_observation FROM uhai.meteo_observation
                WHERE fk_meteo_station=station_id AND observed_at=raw.observed_at;
            IF NOT FOUND THEN
                INSERT INTO uhai.meteo_observation(fk_meteo_station,observed_at,temperature,humidity)
                    VALUES(station_id,raw.observed_at,
                        CASE WHEN raw.variable_code='B12101' THEN converted END,
                        CASE WHEN raw.variable_code='B13003' THEN converted END);
                action := 'insert';
            ELSIF (raw.variable_code='B12101' AND existing_observation.temperature IS NULL)
                OR (raw.variable_code='B13003' AND existing_observation.humidity IS NULL) THEN
                UPDATE uhai.meteo_observation SET
                    temperature=CASE WHEN raw.variable_code='B12101' THEN converted ELSE temperature END,
                    humidity=CASE WHEN raw.variable_code='B13003' THEN converted ELSE humidity END
                    WHERE pkid=existing_observation.pkid;
                action := 'update';
            ELSIF (raw.variable_code='B12101' AND existing_observation.temperature IS NOT DISTINCT FROM converted)
                OR (raw.variable_code='B13003' AND existing_observation.humidity IS NOT DISTINCT FROM converted) THEN
                action := 'duplicate';
            ELSE
                RAISE EXCEPTION 'Conflicting observation at % for %',raw.observed_at,station_code;
            END IF;
            UPDATE staging.sir_observation SET loaded=loaded+1 WHERE pkid=raw.pkid;
            -- Counters advance only after all writes in this row succeed.
            rows_loaded := rows_loaded + 1;
            IF new_station THEN stations_inserted := stations_inserted + 1; END IF;
            IF action='insert' THEN observations_inserted := observations_inserted + 1;
            ELSIF action='update' THEN observations_updated := observations_updated + 1;
            ELSE duplicates_skipped := duplicates_skipped + 1; END IF;
        EXCEPTION WHEN data_exception OR raise_exception THEN
            rows_skipped := rows_skipped + 1;
            RAISE WARNING 'Skipped SIR observation %: %',raw.pkid,SQLERRM;
        END;
    END LOOP;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_sir() IS 'Promote pending SIR temperature (K to Celsius) and RH (%) at 2 m, timerange [254,0,0]. Merge only missing fields; preserve conflicts and unsupported contexts at loaded=0. No reliability filter.';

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
    loaded int4 DEFAULT 0
);

CREATE OR REPLACE FUNCTION staging.import_itis(
    p_longitude float8, p_latitude float8, p_timezone text,
    p_humidity_unit text, p_is_observation_time boolean DEFAULT false
)
RETURNS TABLE(rows_read bigint, rows_loaded bigint, rows_skipped bigint,
    stations_inserted bigint, observations_inserted bigint,
    observations_updated bigint, duplicates_skipped bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
    raw record;
    provider_id int4;
    network_id int4;
    station_id int4;
    station_row record;
    observation_row record;
    local_time timestamp;
    event_time timestamptz;
    temp float8;
    humid float8;
    new_station boolean;
    action text;
BEGIN
    IF p_longitude IS NULL OR p_latitude IS NULL
        OR NOT (p_longitude BETWEEN -180 AND 180 AND p_latitude BETWEEN -90 AND 90) THEN
        RAISE EXCEPTION 'Supply verified station longitude and latitude in EPSG:4326';
    END IF;
    IF p_timezone IS NULL OR NOT EXISTS(SELECT 1 FROM pg_timezone_names WHERE name=p_timezone) THEN
        RAISE EXCEPTION 'Supply a verified IANA timezone for dataora';
    END IF;
    IF p_humidity_unit IS DISTINCT FROM '%' OR p_is_observation_time IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Confirm outhumidity is relative humidity in percent and dataora is observation time';
    END IF;
    rows_read:=0; rows_loaded:=0; rows_skipped:=0; stations_inserted:=0;
    observations_inserted:=0; observations_updated:=0; duplicates_skipped:=0;
    LOCK TABLE staging.meteo_itis IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_source,uhai.meteo_network,uhai.meteo_station,uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    INSERT INTO uhai.meteo_source(code,display_name) VALUES('ITIS','ITIS G. Galileo Arezzo') ON CONFLICT(code) DO NOTHING;
    SELECT pkid INTO STRICT provider_id FROM uhai.meteo_source WHERE code='ITIS';
    INSERT INTO uhai.meteo_network(fk_meteo_source,code,display_name) VALUES(provider_id,'ITIS','ITIS Arezzo') ON CONFLICT(fk_meteo_source,code) DO NOTHING;
    SELECT pkid INTO STRICT network_id FROM uhai.meteo_network WHERE fk_meteo_source=provider_id AND code='ITIS';
    FOR raw IN SELECT ctid AS row_id,dataora,outtemp,outhumidity FROM staging.meteo_itis WHERE loaded=0 ORDER BY ctid LOOP
        rows_read:=rows_read+1;
        BEGIN
            IF raw.dataora IS NULL OR btrim(raw.dataora) !~ '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$' THEN
                RAISE EXCEPTION 'Invalid dataora';
            END IF;
            local_time:=btrim(raw.dataora)::timestamp;
            event_time:=local_time AT TIME ZONE p_timezone;
            -- Reject nonexistent times and repeated times around one-hour DST transitions.
            IF event_time AT TIME ZONE p_timezone <> local_time
                OR (event_time-interval '1 hour') AT TIME ZONE p_timezone=local_time
                OR (event_time+interval '1 hour') AT TIME ZONE p_timezone=local_time THEN
                RAISE EXCEPTION 'Ambiguous or nonexistent local time; source UTC offset required';
            END IF;
            IF lower(btrim(raw.outtemp))='nan' OR lower(btrim(raw.outhumidity))='nan' THEN
                rows_skipped:=rows_skipped+1; CONTINUE;
            END IF;
            temp:=CASE WHEN raw.outtemp IS NULL OR lower(btrim(raw.outtemp)) IN ('','null') THEN NULL ELSE btrim(raw.outtemp)::float8 END;
            humid:=CASE WHEN raw.outhumidity IS NULL OR lower(btrim(raw.outhumidity)) IN ('','null') THEN NULL ELSE btrim(raw.outhumidity)::float8 END;
            IF (temp IS NULL AND humid IS NULL)
                OR (temp IS NOT NULL AND NOT(temp>=-273.15 AND temp<'Infinity'::float8))
                OR (humid IS NOT NULL AND NOT(humid BETWEEN 0 AND 100)) THEN
                RAISE EXCEPTION 'Invalid temperature or relative humidity';
            END IF;
            SELECT * INTO station_row FROM uhai.meteo_station WHERE fk_meteo_network=network_id AND code='ITIS';
            new_station:=NOT FOUND;
            IF new_station THEN
                INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom)
                    VALUES(network_id,'ITIS','ITIS G. Galileo Arezzo',public.ST_SetSRID(public.ST_MakePoint(p_longitude,p_latitude),4326)) RETURNING pkid INTO station_id;
            ELSE
                station_id:=station_row.pkid;
                IF public.ST_X(station_row.geom) IS DISTINCT FROM p_longitude OR public.ST_Y(station_row.geom) IS DISTINCT FROM p_latitude THEN
                    RAISE EXCEPTION 'Station coordinates conflict';
                END IF;
            END IF;
            SELECT * INTO observation_row FROM uhai.meteo_observation WHERE fk_meteo_station=station_id AND observed_at=event_time;
            IF NOT FOUND THEN
                INSERT INTO uhai.meteo_observation(fk_meteo_station,observed_at,temperature,humidity) VALUES(station_id,event_time,temp,humid);
                action:='insert';
            ELSE
                IF (temp IS NOT NULL AND observation_row.temperature IS NOT NULL AND temp IS DISTINCT FROM observation_row.temperature)
                    OR (humid IS NOT NULL AND observation_row.humidity IS NOT NULL AND humid IS DISTINCT FROM observation_row.humidity) THEN
                    RAISE EXCEPTION 'Conflicting observation; existing values preserved';
                END IF;
                IF (temp IS NOT NULL AND observation_row.temperature IS NULL) OR (humid IS NOT NULL AND observation_row.humidity IS NULL) THEN
                    UPDATE uhai.meteo_observation SET temperature=coalesce(temperature,temp),humidity=coalesce(humidity,humid) WHERE pkid=observation_row.pkid;
                    action:='update';
                ELSE action:='duplicate'; END IF;
            END IF;
            UPDATE staging.meteo_itis SET loaded=loaded+1 WHERE ctid=raw.row_id;
            rows_loaded:=rows_loaded+1;
            IF new_station THEN stations_inserted:=stations_inserted+1; END IF;
            IF action='insert' THEN observations_inserted:=observations_inserted+1;
            ELSIF action='update' THEN observations_updated:=observations_updated+1;
            ELSE duplicates_skipped:=duplicates_skipped+1; END IF;
        EXCEPTION WHEN data_exception OR raise_exception THEN
            rows_skipped:=rows_skipped+1;
            RAISE WARNING 'Skipped ITIS row % at %: %',rows_read,raw.dataora,SQLERRM;
        END;
    END LOOP;
    RETURN NEXT;
END;
$$;

CREATE TABLE staging.meteo_airqino2 (smart_id text, timestamp_utc text, latitude text, longitude text, temperature text, humidity text, loaded int4 NOT NULL DEFAULT 0);
CREATE OR REPLACE FUNCTION staging.import_airqino2()
RETURNS TABLE(rows_read bigint, rows_loaded bigint, observations_inserted bigint,
    duplicates_skipped bigint, stations_inserted bigint, coordinates_updated bigint,
    invalid_rows bigint, observation_conflicts bigint)
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
    raw record;
    station_row record;
    obs record;
    event_time timestamptz;
    local_time timestamp;
    lat float8; lon float8; temp float8; humid float8;
    action text;
    moved boolean;
    new_station boolean;
    station_code text;
    network_id int4;
BEGIN
    rows_read:=0; rows_loaded:=0; observations_inserted:=0; duplicates_skipped:=0;
    stations_inserted:=0; coordinates_updated:=0; invalid_rows:=0; observation_conflicts:=0;
    LOCK TABLE staging.meteo_airqino2 IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE uhai.meteo_source,uhai.meteo_network,uhai.meteo_station,uhai.meteo_observation IN SHARE ROW EXCLUSIVE MODE;
    SELECT n.pkid INTO STRICT network_id FROM uhai.meteo_network n JOIN uhai.meteo_source p ON p.pkid=n.fk_meteo_source WHERE p.code='CNR' AND n.code='AQ';
    FOR raw IN SELECT ctid AS row_id,* FROM staging.meteo_airqino2 WHERE loaded=0 ORDER BY ctid LOOP
        rows_read:=rows_read+1;
        BEGIN
            station_code:=nullif(btrim(raw.smart_id),'');
            IF station_code IS NULL OR length(station_code)>100 THEN
                RAISE EXCEPTION 'Invalid station code';
            END IF;
            -- timestamp_utc is explicitly UTC, independent of session timezone.
            IF raw.timestamp_utc IS NULL OR btrim(raw.timestamp_utc) !~ '^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|\+00:00)?$' THEN
                RAISE EXCEPTION 'Invalid UTC timestamp';
            END IF;
            local_time:=regexp_replace(btrim(raw.timestamp_utc),'(Z|\+00:00)$','')::timestamp;
            event_time:=local_time AT TIME ZONE 'UTC';
                lat:=nullif(btrim(raw.latitude),'')::float8;
                lon:=nullif(btrim(raw.longitude),'')::float8;
                IF lat IS NULL OR lon IS NULL OR NOT(lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180) THEN
                    RAISE EXCEPTION 'Invalid coordinates';
                END IF;
            IF lower(btrim(raw.temperature))='nan' OR lower(btrim(raw.humidity))='nan' THEN
                RAISE EXCEPTION 'NaN measurement';
            END IF;
            temp:=CASE WHEN raw.temperature IS NULL OR lower(btrim(raw.temperature)) IN ('','null') THEN NULL ELSE btrim(raw.temperature)::float8 END;
            humid:=CASE WHEN raw.humidity IS NULL OR lower(btrim(raw.humidity)) IN ('','null') THEN NULL ELSE btrim(raw.humidity)::float8 END;
            IF (temp IS NULL AND humid IS NULL) OR (temp IS NOT NULL AND NOT(temp>=-273.15 AND temp<'Infinity'::float8))
                OR (humid IS NOT NULL AND NOT(humid BETWEEN 0 AND 100)) THEN
                RAISE EXCEPTION 'Invalid measurement';
            END IF;
            SELECT * INTO station_row FROM uhai.meteo_station
                WHERE fk_meteo_network=network_id AND code=station_code;
            new_station:=NOT FOUND;
            IF new_station THEN
                INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom)
                    VALUES(network_id,station_code,station_code,public.ST_SetSRID(public.ST_MakePoint(lon,lat),4326))
                    RETURNING * INTO station_row;
            END IF;
            SELECT * INTO obs FROM uhai.meteo_observation WHERE fk_meteo_station=station_row.pkid AND observed_at=event_time;
            IF FOUND THEN
                IF obs.temperature IS DISTINCT FROM temp OR obs.humidity IS DISTINCT FROM humid THEN
                    observation_conflicts:=observation_conflicts+1; CONTINUE;
                END IF;
                action:='duplicate';
            ELSE
                INSERT INTO uhai.meteo_observation(fk_meteo_station,observed_at,temperature,humidity)
                    VALUES(station_row.pkid,event_time,temp,humid);
                action:='insert';
            END IF;
            moved:=lat IS DISTINCT FROM public.ST_Y(station_row.geom) OR lon IS DISTINCT FROM public.ST_X(station_row.geom);
            IF moved THEN
                UPDATE uhai.meteo_station SET geom=public.ST_SetSRID(public.ST_MakePoint(lon,lat),4326) WHERE pkid=station_row.pkid;
            END IF;
            UPDATE staging.meteo_airqino2 SET loaded=loaded+1 WHERE ctid=raw.row_id;
            rows_loaded:=rows_loaded+1;
            IF new_station THEN stations_inserted:=stations_inserted+1; END IF;
            IF moved THEN coordinates_updated:=coordinates_updated+1; END IF;
            IF action='insert' THEN observations_inserted:=observations_inserted+1;
            ELSE duplicates_skipped:=duplicates_skipped+1; END IF;
        EXCEPTION WHEN data_exception OR raise_exception THEN
            invalid_rows:=invalid_rows+1;
        END;
    END LOOP;
    RETURN NEXT;
END;
$$;
COMMENT ON FUNCTION staging.import_airqino2() IS 'Instantaneous CNR/AQ measurements in Celsius and percent, UTC. Missing stations are created from smart_id and coordinates; successful rows update coordinates and loaded atomically. Conflicting observations remain pending.';

COMMIT;
