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


-- Satellite persistence: original deliveries remain outside the database.
CREATE SEQUENCE uhai.satellite_platform_seq AS int4;
CREATE TABLE uhai.satellite_platform (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.satellite_platform_seq'),
    code varchar(30) NOT NULL UNIQUE CHECK (code = upper(code)),
    display_name text NOT NULL,
    mission varchar(30) NOT NULL,
    sensor varchar(30) NOT NULL
);
ALTER SEQUENCE uhai.satellite_platform_seq OWNED BY uhai.satellite_platform.pkid;

CREATE SEQUENCE uhai.satellite_acquisition_seq AS int8;
CREATE TABLE uhai.satellite_acquisition (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.satellite_acquisition_seq'),
    fk_satellite_platform int4 NOT NULL REFERENCES uhai.satellite_platform(pkid),
    source_collection text NOT NULL,
    product_id text NOT NULL,
    provider_item_id text NOT NULL,
    provider_observation_id text,
    observed_at timestamptz NOT NULL CHECK (isfinite(observed_at)),
    processing_level varchar(20) NOT NULL,
    processing_baseline text,
    tile_code varchar(30),
    relative_orbit int4 CHECK (relative_orbit > 0),
    source_metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(source_metadata) = 'object'),
    CONSTRAINT uq_satellite_acquisition_product UNIQUE (source_collection, product_id)
);
ALTER SEQUENCE uhai.satellite_acquisition_seq OWNED BY uhai.satellite_acquisition.pkid;
CREATE INDEX idx_satellite_acquisition_platform_time ON uhai.satellite_acquisition(fk_satellite_platform, observed_at);
CREATE INDEX idx_satellite_acquisition_time ON uhai.satellite_acquisition(observed_at);

CREATE SEQUENCE uhai.satellite_grid_seq AS int4;
CREATE TABLE uhai.satellite_grid (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.satellite_grid_seq'),
    code text NOT NULL UNIQUE,
    srid int4 NOT NULL REFERENCES public.spatial_ref_sys(srid),
    resolution_x float8 NOT NULL CHECK (resolution_x > 0 AND resolution_x < 'Infinity'::float8),
    resolution_y float8 NOT NULL CHECK (resolution_y > 0 AND resolution_y < 'Infinity'::float8),
    origin_x float8 NOT NULL CHECK (origin_x > '-Infinity'::float8 AND origin_x < 'Infinity'::float8),
    origin_y float8 NOT NULL CHECK (origin_y > '-Infinity'::float8 AND origin_y < 'Infinity'::float8),
    rotation_x float8 NOT NULL DEFAULT 0 CHECK (rotation_x = 0),
    rotation_y float8 NOT NULL DEFAULT 0 CHECK (rotation_y = 0),
    width int4 CHECK (width > 0),
    height int4 CHECK (height > 0),
    definition_sha256 text NOT NULL UNIQUE CHECK (definition_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT uq_satellite_grid_definition UNIQUE (srid, resolution_x, resolution_y, origin_x, origin_y, rotation_x, rotation_y)
);
ALTER SEQUENCE uhai.satellite_grid_seq OWNED BY uhai.satellite_grid.pkid;
COMMENT ON TABLE uhai.satellite_grid IS 'Full source grid, not the municipality crop. Currently north-up, unrotated projected grids with metre units only; importer must verify CRS units.';
COMMENT ON COLUMN uhai.satellite_grid.width IS 'Full source-grid width in pixels; NULL when not supplied. Never use crop width here.';
COMMENT ON COLUMN uhai.satellite_grid.height IS 'Full source-grid height in pixels; NULL when not supplied. Never use crop height here.';
COMMENT ON COLUMN uhai.satellite_grid.resolution_y IS 'Positive pixel height in metres; affine Y step is negative for the supported north-up grids.';
COMMENT ON COLUMN uhai.satellite_grid.origin_x IS 'Source-grid upper-left corner X in native CRS metres, before the half-pixel centre offset.';
COMMENT ON COLUMN uhai.satellite_grid.origin_y IS 'Source-grid upper-left corner Y in native CRS metres, before the half-pixel centre offset.';

CREATE SEQUENCE uhai.satellite_pixel_seq AS int8;
CREATE TABLE uhai.satellite_pixel (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.satellite_pixel_seq'),
    fk_satellite_grid int4 NOT NULL REFERENCES uhai.satellite_grid(pkid),
    row int4 NOT NULL CHECK (row >= 0),
    col int4 NOT NULL CHECK (col >= 0),
    geom public.geometry(Point,32632) NOT NULL,
    CONSTRAINT uq_satellite_pixel_position UNIQUE (fk_satellite_grid, row, col),
    CONSTRAINT uq_satellite_pixel_grid UNIQUE (pkid, fk_satellite_grid)
);
ALTER SEQUENCE uhai.satellite_pixel_seq OWNED BY uhai.satellite_pixel.pkid;
CREATE INDEX idx_satellite_pixel_geom ON uhai.satellite_pixel USING gist(geom);
COMMENT ON COLUMN uhai.satellite_pixel.row IS 'Zero-based row in the full source grid, not the extraction window.';
COMMENT ON COLUMN uhai.satellite_pixel.col IS 'Zero-based column in the full source grid, not the extraction window.';
COMMENT ON COLUMN uhai.satellite_pixel.geom IS 'Pixel centre explicitly transformed to EPSG:32632. Populated and checked from the source grid by trigger; no separate lon/lat copy.';

CREATE SEQUENCE uhai.satellite_extraction_seq AS int8;
CREATE TABLE uhai.satellite_extraction (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.satellite_extraction_seq'),
    fk_satellite_acquisition int8 NOT NULL REFERENCES uhai.satellite_acquisition(pkid),
    fk_satellite_grid int4 REFERENCES uhai.satellite_grid(pkid),
    provider text NOT NULL,
    request_sha256 text CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
    file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
    file_name text NOT NULL,
    file_bytes int8 NOT NULL CHECK (file_bytes >= 0),
    expected_rows int8 NOT NULL CHECK (expected_rows >= 0),
    metadata jsonb NOT NULL CHECK (jsonb_typeof(metadata) = 'object'),
    validation_status varchar(20) NOT NULL DEFAULT 'pending' CHECK (validation_status IN ('pending','accepted','flagged','rejected')),
    validation_notes text,
    import_status varchar(20) NOT NULL DEFAULT 'pending' CHECK (import_status IN ('pending','running','completed','failed')),
    imported_rows int8 NOT NULL DEFAULT 0 CHECK (imported_rows >= 0),
    started_at timestamptz,
    completed_at timestamptz,
    importer_version text,
    CONSTRAINT uq_satellite_extraction_delivery UNIQUE NULLS NOT DISTINCT (provider, file_sha256, fk_satellite_acquisition, fk_satellite_grid),
    CONSTRAINT uq_satellite_extraction_grid UNIQUE (pkid, fk_satellite_grid),
    CONSTRAINT ck_satellite_extraction_completion CHECK (
        (import_status = 'completed') = (completed_at IS NOT NULL)),
    CONSTRAINT ck_satellite_extraction_counts CHECK (imported_rows <= expected_rows AND
        (import_status <> 'completed' OR imported_rows = expected_rows)),
    CONSTRAINT ck_satellite_extraction_times CHECK (
        (started_at IS NULL OR isfinite(started_at)) AND
        (completed_at IS NULL OR (isfinite(completed_at) AND started_at IS NOT NULL AND completed_at >= started_at)) AND
        (import_status = 'pending' OR (started_at IS NOT NULL AND importer_version IS NOT NULL)))
);
ALTER SEQUENCE uhai.satellite_extraction_seq OWNED BY uhai.satellite_extraction.pkid;
CREATE INDEX idx_satellite_extraction_acquisition ON uhai.satellite_extraction(fk_satellite_acquisition);
CREATE INDEX idx_satellite_extraction_grid ON uhai.satellite_extraction(fk_satellite_grid);
COMMENT ON TABLE uhai.satellite_extraction IS 'One acquisition and sampling geometry in a delivered file. Multi-acquisition files share hash and original JSON; NULL grid denotes a geolocated swath. Import completion and acceptance are separate.';
COMMENT ON COLUMN uhai.satellite_extraction.metadata IS 'Original JSON including calibration, units, crop transform/offsets, resampling, boundary rule and quality policy. Preserve it unchanged.';

CREATE SEQUENCE uhai.sentinel2_observation_seq AS int8;
CREATE TABLE uhai.sentinel2_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.sentinel2_observation_seq'),
    fk_satellite_extraction int8 NOT NULL,
    fk_satellite_pixel int8 NOT NULL,
    fk_satellite_grid int4 NOT NULL,
    b03_dn int4 CHECK (b03_dn >= 0),
    b03 real CHECK (b03 > '-Infinity'::real AND b03 < 'Infinity'::real),
    b03_valid boolean NOT NULL,
    b04_dn int4 CHECK (b04_dn >= 0),
    b04 real CHECK (b04 > '-Infinity'::real AND b04 < 'Infinity'::real),
    b04_valid boolean NOT NULL,
    b08_dn int4 CHECK (b08_dn >= 0),
    b08 real CHECK (b08 > '-Infinity'::real AND b08 < 'Infinity'::real),
    b08_valid boolean NOT NULL,
    b11_dn int4 CHECK (b11_dn >= 0),
    b11 real CHECK (b11 > '-Infinity'::real AND b11 < 'Infinity'::real),
    b11_valid boolean,
    b12_dn int4 CHECK (b12_dn >= 0),
    b12 real CHECK (b12 > '-Infinity'::real AND b12 < 'Infinity'::real),
    b12_valid boolean,
    scl int2 CHECK (scl BETWEEN 0 AND 11),
    qa_clear boolean NOT NULL,
    ndvi real CHECK (ndvi > '-Infinity'::real AND ndvi < 'Infinity'::real),
    ndmi real CHECK (ndmi > '-Infinity'::real AND ndmi < 'Infinity'::real),
    ndbi real CHECK (ndbi > '-Infinity'::real AND ndbi < 'Infinity'::real),
    CONSTRAINT uq_sentinel2_observation UNIQUE (fk_satellite_extraction, fk_satellite_pixel),
    CONSTRAINT fk_sentinel2_observation_extraction_grid FOREIGN KEY (fk_satellite_extraction, fk_satellite_grid)
        REFERENCES uhai.satellite_extraction(pkid, fk_satellite_grid),
    CONSTRAINT fk_sentinel2_observation_pixel_grid FOREIGN KEY (fk_satellite_pixel, fk_satellite_grid)
        REFERENCES uhai.satellite_pixel(pkid, fk_satellite_grid),
    CONSTRAINT ck_sentinel2_observation_clear CHECK (qa_clear OR (ndvi IS NULL AND ndmi IS NULL AND ndbi IS NULL)),
    CONSTRAINT ck_sentinel2_observation_ndvi CHECK (ndvi IS NULL OR (b08_valid IS TRUE AND b04_valid IS TRUE)),
    CONSTRAINT ck_sentinel2_observation_ndmi CHECK (ndmi IS NULL OR (b08_valid IS TRUE AND b11_valid IS TRUE)),
    CONSTRAINT ck_sentinel2_observation_ndbi CHECK (ndbi IS NULL OR (b08_valid IS TRUE AND b11_valid IS TRUE)),
    CONSTRAINT ck_sentinel2_observation_b03_valid CHECK (
        (b03_valid IS TRUE AND b03_dn IS NOT NULL AND b03 IS NOT NULL) OR
        (b03_valid IS FALSE AND b03 IS NULL) OR
        (b03_valid IS NULL AND b03_dn IS NULL AND b03 IS NULL)),
    CONSTRAINT ck_sentinel2_observation_b04_valid CHECK (
        (b04_valid IS TRUE AND b04_dn IS NOT NULL AND b04 IS NOT NULL) OR
        (b04_valid IS FALSE AND b04 IS NULL) OR
        (b04_valid IS NULL AND b04_dn IS NULL AND b04 IS NULL)),
    CONSTRAINT ck_sentinel2_observation_b08_valid CHECK (
        (b08_valid IS TRUE AND b08_dn IS NOT NULL AND b08 IS NOT NULL) OR
        (b08_valid IS FALSE AND b08 IS NULL) OR
        (b08_valid IS NULL AND b08_dn IS NULL AND b08 IS NULL)),
    CONSTRAINT ck_sentinel2_observation_b11_valid CHECK (
        (b11_valid IS TRUE AND b11_dn IS NOT NULL AND b11 IS NOT NULL) OR
        (b11_valid IS FALSE AND b11 IS NULL) OR
        (b11_valid IS NULL AND b11_dn IS NULL AND b11 IS NULL)),
    CONSTRAINT ck_sentinel2_observation_b12_valid CHECK (
        (b12_valid IS TRUE AND b12_dn IS NOT NULL AND b12 IS NOT NULL) OR
        (b12_valid IS FALSE AND b12 IS NULL) OR
        (b12_valid IS NULL AND b12_dn IS NULL AND b12 IS NULL))
);
ALTER SEQUENCE uhai.sentinel2_observation_seq OWNED BY uhai.sentinel2_observation.pkid;
CREATE INDEX idx_sentinel2_observation_pixel ON uhai.sentinel2_observation(fk_satellite_pixel);
COMMENT ON TABLE uhai.sentinel2_observation IS 'One pixel per extraction, with delivered DN, calibrated BOA reflectance, validity, SCL and indices. Missing values are NULL, never zero-filled. No meteorological station is assigned here.';
COMMENT ON COLUMN uhai.sentinel2_observation.fk_satellite_grid IS 'Shared grid discriminator: composite foreign keys prevent linking a pixel to an extraction on another grid.';
COMMENT ON COLUMN uhai.sentinel2_observation.qa_clear IS 'Provider quality mask, not independent scientific certification. Exact policy is retained in extraction metadata.';
COMMENT ON COLUMN uhai.sentinel2_observation.b03 IS 'Delivered calibrated BOA reflectance, dimensionless; do not calibrate a second time.';
COMMENT ON COLUMN uhai.sentinel2_observation.b04 IS 'Delivered calibrated BOA reflectance, dimensionless; do not calibrate a second time.';
COMMENT ON COLUMN uhai.sentinel2_observation.b08 IS 'Delivered calibrated BOA reflectance, dimensionless; do not calibrate a second time.';
COMMENT ON COLUMN uhai.sentinel2_observation.b11 IS 'Delivered calibrated BOA reflectance, dimensionless; do not calibrate a second time.';
COMMENT ON COLUMN uhai.sentinel2_observation.b12 IS 'Delivered calibrated BOA reflectance, dimensionless; do not calibrate a second time.';


-- Thermal observations: delivered temperatures and raw codes; no ML processing.
CREATE SEQUENCE uhai.landsat_observation_seq AS int8;
CREATE TABLE uhai.landsat_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.landsat_observation_seq'),
    fk_satellite_extraction int8 NOT NULL,
    fk_satellite_pixel int8 NOT NULL,
    fk_satellite_grid int4 NOT NULL,
    st_b10_dn int4 CHECK (st_b10_dn BETWEEN 0 AND 65535 OR st_b10_dn = -9999),
    st_qa_dn int4 CHECK (st_qa_dn BETWEEN 0 AND 65535 OR st_qa_dn = -9999),
    surface_temperature float8 CHECK (surface_temperature > '-Infinity'::float8 AND surface_temperature < 'Infinity'::float8),
    uncertainty float8 CHECK (uncertainty >= 0 AND uncertainty < 'Infinity'::float8),
    qa_pixel int4 NOT NULL CHECK (qa_pixel BETWEEN 0 AND 65535),
    qa_fill int2 GENERATED ALWAYS AS ((qa_pixel >> 0) & 1) STORED,
    qa_dilated_cloud int2 GENERATED ALWAYS AS ((qa_pixel >> 1) & 1) STORED,
    qa_cirrus int2 GENERATED ALWAYS AS ((qa_pixel >> 2) & 1) STORED,
    qa_cloud int2 GENERATED ALWAYS AS ((qa_pixel >> 3) & 1) STORED,
    qa_cloud_shadow int2 GENERATED ALWAYS AS ((qa_pixel >> 4) & 1) STORED,
    qa_snow int2 GENERATED ALWAYS AS ((qa_pixel >> 5) & 1) STORED,
    qa_clear int2 GENERATED ALWAYS AS ((qa_pixel >> 6) & 1) STORED,
    qa_water int2 GENERATED ALWAYS AS ((qa_pixel >> 7) & 1) STORED,
    qa_cloud_confidence int2 GENERATED ALWAYS AS ((qa_pixel >> 8) & 3) STORED,
    qa_cloud_shadow_confidence int2 GENERATED ALWAYS AS ((qa_pixel >> 10) & 3) STORED,
    qa_snow_confidence int2 GENERATED ALWAYS AS ((qa_pixel >> 12) & 3) STORED,
    qa_cirrus_confidence int2 GENERATED ALWAYS AS ((qa_pixel >> 14) & 3) STORED,
    CONSTRAINT uq_landsat_observation UNIQUE(fk_satellite_extraction,fk_satellite_pixel),
    CONSTRAINT fk_landsat_extraction_grid FOREIGN KEY(fk_satellite_extraction,fk_satellite_grid) REFERENCES uhai.satellite_extraction(pkid,fk_satellite_grid),
    CONSTRAINT fk_landsat_pixel_grid FOREIGN KEY(fk_satellite_pixel,fk_satellite_grid) REFERENCES uhai.satellite_pixel(pkid,fk_satellite_grid),
    CONSTRAINT ck_landsat_temperature_nodata CHECK ((st_b10_dn IS NULL OR st_b10_dn IN (0,-9999)) = (surface_temperature IS NULL)),
    CONSTRAINT ck_landsat_uncertainty_nodata CHECK ((st_qa_dn IS NULL OR st_qa_dn = -9999) = (uncertainty IS NULL))
);
ALTER SEQUENCE uhai.landsat_observation_seq OWNED BY uhai.landsat_observation.pkid;
CREATE INDEX idx_landsat_observation_pixel ON uhai.landsat_observation(fk_satellite_pixel);
COMMENT ON COLUMN uhai.landsat_observation.surface_temperature IS 'Delivered LST in degrees Celsius, float8. Kelvin column validated by importer; never air temperature or a derived SUHI.';
COMMENT ON COLUMN uhai.landsat_observation.uncertainty IS 'Delivered ST_QA uncertainty in kelvin, float8; zero is a valid uncertainty, not nodata.';
COMMENT ON TABLE uhai.landsat_observation IS 'Delivered 30 m grid; thermal sensor resolution is 100 m, recorded in extraction JSON. No cloud filtering or spatial upsampling is performed by UHAI.';

CREATE SEQUENCE uhai.sentinel3_observation_seq AS int8;
CREATE TABLE uhai.sentinel3_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.sentinel3_observation_seq'),
    fk_satellite_extraction int8 NOT NULL REFERENCES uhai.satellite_extraction(pkid),
    row int4 NOT NULL CHECK (row >= 0),
    col int4 NOT NULL CHECK (col >= 0),
    row_reference_at timestamptz NOT NULL CHECK (isfinite(row_reference_at)),
    geom public.geometry(Point,4326) NOT NULL CHECK (NOT public.ST_IsEmpty(geom) AND public.ST_X(geom) BETWEEN -180 AND 180 AND public.ST_Y(geom) BETWEEN -90 AND 90),
    lst_dn int4 CHECK (lst_dn BETWEEN -32768 AND 32767),
    lst_uncertainty_dn int4 CHECK (lst_uncertainty_dn BETWEEN -32768 AND 32767),
    surface_temperature float8 CHECK (surface_temperature > '-Infinity'::float8 AND surface_temperature < 'Infinity'::float8),
    uncertainty float8 CHECK (uncertainty >= 0 AND uncertainty < 'Infinity'::float8),
    confidence_in int4 NOT NULL CHECK (confidence_in BETWEEN 0 AND 65535),
    flag_coastline boolean GENERATED ALWAYS AS ((confidence_in & 1) <> 0) STORED,
    flag_ocean boolean GENERATED ALWAYS AS ((confidence_in & 2) <> 0) STORED,
    flag_tidal boolean GENERATED ALWAYS AS ((confidence_in & 4) <> 0) STORED,
    flag_land boolean GENERATED ALWAYS AS ((confidence_in & 8) <> 0) STORED,
    flag_inland_water boolean GENERATED ALWAYS AS ((confidence_in & 16) <> 0) STORED,
    flag_unfilled boolean GENERATED ALWAYS AS ((confidence_in & 32) <> 0) STORED,
    flag_cosmetic boolean GENERATED ALWAYS AS ((confidence_in & 256) <> 0) STORED,
    flag_duplicate boolean GENERATED ALWAYS AS ((confidence_in & 512) <> 0) STORED,
    flag_day boolean GENERATED ALWAYS AS ((confidence_in & 1024) <> 0) STORED,
    flag_twilight boolean GENERATED ALWAYS AS ((confidence_in & 2048) <> 0) STORED,
    flag_sun_glint boolean GENERATED ALWAYS AS ((confidence_in & 4096) <> 0) STORED,
    flag_snow boolean GENERATED ALWAYS AS ((confidence_in & 8192) <> 0) STORED,
    flag_summary_cloud boolean GENERATED ALWAYS AS ((confidence_in & 16384) <> 0) STORED,
    flag_summary_pointing boolean GENERATED ALWAYS AS ((confidence_in & 32768) <> 0) STORED,
    CONSTRAINT uq_sentinel3_observation UNIQUE(fk_satellite_extraction,row,col),
    CONSTRAINT ck_sentinel3_temperature_nodata CHECK ((lst_dn IS NULL OR lst_dn = -32768) = (surface_temperature IS NULL)),
    CONSTRAINT ck_sentinel3_uncertainty_nodata CHECK ((lst_uncertainty_dn IS NULL OR lst_uncertainty_dn = -32768) = (uncertainty IS NULL))
);
ALTER SEQUENCE uhai.sentinel3_observation_seq OWNED BY uhai.sentinel3_observation.pkid;
CREATE INDEX idx_sentinel3_observation_geom ON uhai.sentinel3_observation USING gist(geom);
CREATE INDEX idx_sentinel3_observation_row_time ON uhai.sentinel3_observation(row_reference_at);
COMMENT ON TABLE uhai.sentinel3_observation IS 'Native granule row/col and delivered field-of-view centre; no regular 1 km grid or unique coordinate constraint. Cosmetic copies, duplicate flags, unfilled and cloudy rows remain distinct.';
COMMENT ON COLUMN uhai.sentinel3_observation.row_reference_at IS 'Producer sub-satellite row reference, not exact pixel sensing time. Do not clamp to granule bounds or equate it to acquisition midpoint.';
COMMENT ON COLUMN uhai.sentinel3_observation.surface_temperature IS 'Delivered LST in degrees Celsius, float8. Derived Kelvin representation is validated but not redundantly stored.';
COMMENT ON COLUMN uhai.sentinel3_observation.uncertainty IS 'Delivered LST uncertainty in kelvin, float8.';

-- BEGIN QGIS TERRITORIAL REFERENCES
CREATE SEQUENCE uhai.territorial_layer_seq AS int4;
CREATE TABLE uhai.territorial_layer (
 pkid int4 PRIMARY KEY DEFAULT nextval('uhai.territorial_layer_seq'),
 code text NOT NULL CHECK(code=upper(code)),
 display_name text NOT NULL,
 source_kind text NOT NULL CHECK(source_kind IN ('raster_mask','vector_polygon')),
 source_path text NOT NULL,
 source_sha256 text NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'),
 project_sha256 text NOT NULL CHECK(project_sha256 ~ '^[0-9a-f]{64}$'),
 srid int4 NOT NULL REFERENCES public.spatial_ref_sys(srid) CHECK(srid=3003),
 metadata jsonb NOT NULL CHECK(jsonb_typeof(metadata)='object'),
 imported_at timestamptz NOT NULL DEFAULT current_timestamp,
 CONSTRAINT uq_territorial_layer_version UNIQUE(code,source_sha256)
);
ALTER SEQUENCE uhai.territorial_layer_seq OWNED BY uhai.territorial_layer.pkid;
CREATE SEQUENCE uhai.territorial_feature_seq AS int8;
CREATE TABLE uhai.territorial_feature (
 pkid int8 PRIMARY KEY DEFAULT nextval('uhai.territorial_feature_seq'),
 fk_territorial_layer int4 NOT NULL REFERENCES uhai.territorial_layer(pkid),
 source_feature_id text NOT NULL,
 class_value int2,
 is_nodata boolean NOT NULL DEFAULT false,
 properties jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(properties)='object'),
 geom public.geometry(MultiPolygon,3003) NOT NULL CHECK(NOT public.ST_IsEmpty(geom) AND public.ST_IsValid(geom)),
 CONSTRAINT uq_territorial_feature_source UNIQUE(fk_territorial_layer,source_feature_id),
 CONSTRAINT ck_territorial_feature_nodata CHECK(NOT is_nodata OR class_value IS NULL)
);
ALTER SEQUENCE uhai.territorial_feature_seq OWNED BY uhai.territorial_feature.pkid;
CREATE INDEX idx_territorial_feature_geom ON uhai.territorial_feature USING gist(geom);
COMMENT ON TABLE uhai.territorial_layer IS 'Versioned original QGIS territorial references. Metadata preserves native grid, source paths/hashes, nodata and documented versus inferred criteria; no temperature target or model output.';
COMMENT ON TABLE uhai.territorial_feature IS 'Exact native-CRS polygons. Raster masks are polygonized without simplification, retaining classes 0/1 and nodata separately; categorical pixel counts can be reconstructed from source grid and polygon area.';
COMMENT ON COLUMN uhai.territorial_feature.class_value IS 'Original categorical value for raster masks; NULL for nodata and noncategorical vector features. Never infer zero from missing.';
COMMENT ON COLUMN uhai.territorial_feature.geom IS 'EPSG:3003 source geometry; explicitly transform when joining satellite EPSG:32632 or swath EPSG:4326. No implicit assignment of a different CRS.';
-- END QGIS TERRITORIAL REFERENCES

COMMIT;
