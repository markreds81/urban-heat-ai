-- UHAI development schema, part 1 of 3: schemas, tables, sequences, indexes
-- and comments. Run against an empty database selected by psql; functions are
-- in 02-functions.sql and the fixed catalogs in 03-data.sql.
\set ON_ERROR_STOP on
BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
SELECT format('ALTER DATABASE %I SET timezone TO %L', current_database(), 'UTC') \gexec

-- Original MeteoHub/SIR values and complete measurement context.
-- No staging data or observations are preloaded.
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

-- Operational model; no data are promoted from staging automatically.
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

CREATE TABLE staging.meteo_skytel (
    station text,
    observedat text,
    humidity text,
    temperature text,
    lat text,
    lon text,
    loaded int4 NOT NULL DEFAULT 0
);
COMMENT ON TABLE staging.meteo_skytel IS 'SkyTel Arezzo instantaneous readings (Weather Underground PWS station IDs): Celsius, relative humidity percent, UTC timestamps (confirmed by the maintainer)';
COMMENT ON COLUMN staging.meteo_skytel.loaded IS 'Incremented when every available supported measurement of the row was imported or recognized as identical';

-- Long operational observations: one row per station, variable and instant.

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
COMMENT ON TABLE uhai.meteo_variable IS 'Operational physical quantities, independent of provider names. Fixed catalog loaded by 03-data.sql; original units and BUFR descriptors stay in staging.sir_*';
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
COMMENT ON TABLE uhai.meteo_context IS 'Temporal processing and measurement level of observations. Fixed catalog loaded by 03-data.sql';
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

COMMIT;
