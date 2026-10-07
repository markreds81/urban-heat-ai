-- Fresh operational model; no data are promoted from staging automatically.
BEGIN;
CREATE SCHEMA uhai;
CREATE SEQUENCE uhai.meteo_station_seq AS int4;
CREATE TABLE uhai.meteo_station (
    pkid int4 PRIMARY KEY DEFAULT nextval('uhai.meteo_station_seq'),
    source varchar(50) NOT NULL,
    network varchar(50) NOT NULL DEFAULT '',
    external_id varchar(100) NOT NULL,
    display_name varchar(255) NOT NULL,
    elevation double precision,
    geom public.geometry(Point,4326) NOT NULL,
    CONSTRAINT uq_meteo_station_source UNIQUE(source,network,external_id)
);
ALTER SEQUENCE uhai.meteo_station_seq OWNED BY uhai.meteo_station.pkid;
CREATE INDEX idx_meteo_station_geom ON uhai.meteo_station USING gist(geom);
CREATE INDEX idx_meteo_station_network ON uhai.meteo_station(source,network);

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
COMMIT;
