-- Fresh database: original MeteoHub/SIR values and complete measurement context.
-- No catalog entries or observations are preloaded.
BEGIN;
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
    reliable boolean
);
ALTER SEQUENCE staging.sir_observation_seq OWNED BY staging.sir_observation.pkid;
CREATE INDEX idx_sir_observation_station_time ON staging.sir_observation(fk_sir_station,observed_at);
CREATE INDEX idx_sir_observation_variable_time ON staging.sir_observation(fk_sir_variable,observed_at);
CREATE UNIQUE INDEX uq_sir_observation ON staging.sir_observation
    (fk_sir_station,fk_sir_variable,observed_at,level_type,level_value,level_type2,level_value2,timerange)
    NULLS NOT DISTINCT;
COMMENT ON TABLE staging.sir_observation IS 'Original decoded SIR/MeteoHub values in catalog units. No Celsius conversion in staging.';
COMMENT ON COLUMN staging.sir_station.elevation IS 'Station elevation in metres';
COMMIT;
