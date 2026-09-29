-- UHAI meteorological model agreed in "Progetto Urban Heat AI".
BEGIN;
CREATE SCHEMA uhai;

CREATE SEQUENCE uhai.meteo_station_seq AS int4 START WITH 1 INCREMENT BY 1;
CREATE TABLE uhai.meteo_station (
    pkid int4 NOT NULL DEFAULT nextval('uhai.meteo_station_seq') PRIMARY KEY,
    source varchar(50) NOT NULL,
    network varchar(50) NOT NULL,
    external_id varchar(100),
    display_name varchar(255) NOT NULL,
    elevation_m double precision,
    -- WGS84 longitude/latitude, EPSG:4326.
    geom public.geometry(Point, 4326) NOT NULL
);
ALTER SEQUENCE uhai.meteo_station_seq OWNED BY uhai.meteo_station.pkid;
CREATE INDEX idx_meteo_station_geom ON uhai.meteo_station USING gist (geom);
CREATE INDEX idx_meteo_station_network ON uhai.meteo_station (source, network);

CREATE SEQUENCE uhai.meteo_variable_seq AS int4 START WITH 1 INCREMENT BY 1;
CREATE TABLE uhai.meteo_variable (
    pkid int4 NOT NULL DEFAULT nextval('uhai.meteo_variable_seq') PRIMARY KEY,
    code varchar(20) NOT NULL UNIQUE,
    name varchar(255),
    unit varchar(50)
);
ALTER SEQUENCE uhai.meteo_variable_seq OWNED BY uhai.meteo_variable.pkid;

CREATE SEQUENCE uhai.meteo_observation_seq AS int8 START WITH 1 INCREMENT BY 1;
CREATE TABLE uhai.meteo_observation (
    pkid int8 NOT NULL DEFAULT nextval('uhai.meteo_observation_seq') PRIMARY KEY,
    fk_meteo_station int4 NOT NULL REFERENCES uhai.meteo_station(pkid),
    fk_meteo_variable int4 NOT NULL REFERENCES uhai.meteo_variable(pkid),
    observed_at timestamptz NOT NULL,
    value double precision NOT NULL,
    level_type int4,
    level_value double precision,
    reliable boolean
);
ALTER SEQUENCE uhai.meteo_observation_seq OWNED BY uhai.meteo_observation.pkid;
CREATE INDEX idx_meteo_observation_station_time
    ON uhai.meteo_observation (fk_meteo_station, observed_at);
CREATE INDEX idx_meteo_observation_variable_time
    ON uhai.meteo_observation (fk_meteo_variable, observed_at);
CREATE UNIQUE INDEX uq_meteo_observation
    ON uhai.meteo_observation (
        fk_meteo_station, fk_meteo_variable, observed_at, level_type, level_value
    ) NULLS NOT DISTINCT;
COMMIT;
