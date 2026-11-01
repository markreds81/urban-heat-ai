-- UHAI development schema, part 3 of 3: fixed reference data.
-- Requires 01-schema.sql. Reviewed providers, networks, variables and
-- contexts; foreign keys are resolved by code, never by numeric pkid.
-- Changing a stored definition is a deliberate act: never relabel existing
-- entries that observations already reference.
\set ON_ERROR_STOP on
BEGIN;

-- Data providers and their networks, required by the source imports
-- (staging.import_sir, staging.import_skytel, staging.import_itis,
-- staging.import_airqino2).
INSERT INTO uhai.meteo_source (code, display_name) VALUES
    ('MH', 'MeteoHub'),
    ('SKYTEL', 'SkyTel Arezzo'),
    ('ITIS', 'ITIS G. Galileo Arezzo'),
    ('CNR', 'CNR');

INSERT INTO uhai.meteo_network (fk_meteo_source, code, display_name)
SELECT src.pkid, n.code, n.display_name
FROM (VALUES
    (1, 'MH', 'SIR', 'SIR Toscana'),
    (2, 'SKYTEL', 'STA', 'SkyTel Arezzo'),
    (3, 'ITIS', 'ITIS', 'ITIS Arezzo'),
    (4, 'CNR', 'AQ', 'AirQino')
) AS n(ordinal, source_code, code, display_name)
JOIN uhai.meteo_source src ON src.code = n.source_code
ORDER BY n.ordinal;

-- Operational physical quantities, independent of provider names. Each value
-- is stored in the variable's unit; valid_min/valid_max are inclusive
-- physical plausibility bounds (NULL = unbounded) enforced on insert.
INSERT INTO uhai.meteo_variable (code, display_name, unit, description, valid_min, valid_max, is_circular) VALUES
    ('AIR_TEMP', 'Air temperature', '°C',
        'Air temperature in degrees Celsius. Height and temporal processing are given by the observation context.',
        -273.15, NULL, false),
    ('REL_HUMIDITY', 'Relative humidity', '%',
        'Relative humidity of air in percent (0-100).',
        0, 100, false),
    ('ATM_PRESSURE', 'Atmospheric pressure', 'hPa',
        'Atmospheric pressure at the station (not reduced to mean sea level), in hectopascals.',
        0, NULL, false),
    ('WIND_SPEED', 'Wind speed', 'm/s',
        'Horizontal wind speed in metres per second.',
        0, NULL, false),
    ('WIND_DIRECTION', 'Wind direction', '°',
        'Direction from which the wind blows, in degrees clockwise from true north (WMO unit "degree true"). Circular quantity.',
        0, 360, true),
    ('PRECIPITATION', 'Precipitation', 'mm',
        'Total precipitation amount as liquid water equivalent (1 kg m-2 = 1 mm) accumulated over the context period ending at observed_at. Not an intensity.',
        0, NULL, false);

-- Temporal processing and vertical level (level_height in metres) of a
-- measurement. A 15-minute accumulation is not an instantaneous value even
-- when units coincide.
INSERT INTO uhai.meteo_context (code, processing, period_seconds, level_type, level_height, description) VALUES
    ('INSTANT_2M', 'instant', NULL, 'height_above_ground', 2,
        'Instantaneous value at 2 m above ground (DB-All.e level 103/2000 mm, time range 254)'),
    ('INSTANT_10M', 'instant', NULL, 'height_above_ground', 10,
        'Instantaneous value at 10 m above ground (DB-All.e level 103/10000 mm, time range 254)'),
    ('INSTANT_SURFACE', 'instant', NULL, 'ground_surface', NULL,
        'Instantaneous value at the ground or water surface (DB-All.e level 1, time range 254)'),
    ('SUM_900S_SURFACE', 'sum', 900, 'ground_surface', NULL,
        'Accumulation over the 900 s ending at observed_at, ground or water surface (DB-All.e level 1, time range [1,0,900])'),
    ('INSTANT_UNKNOWN_LEVEL', 'instant', NULL, 'unknown', NULL,
        'Instantaneous value; sensor height not documented by the source'),
    ('UNSPECIFIED', 'unknown', NULL, 'unknown', NULL,
        'Temporal processing (instantaneous or interval statistic) and sensor height not documented by the source'),
    ('INSTANT_4M', 'instant', NULL, 'height_above_ground', 4,
        'Instantaneous value at about 4 m above ground (approximate installation height stated by the network operator)');


-- Available Sentinel-2 MSI platforms; no acquisitions or pixels are seeded.
INSERT INTO uhai.satellite_platform (code, display_name, mission, sensor) VALUES
    ('S2A', 'Sentinel-2A', 'SENTINEL_2', 'MSI'),
    ('S2B', 'Sentinel-2B', 'SENTINEL_2', 'MSI'),
    ('S2C', 'Sentinel-2C', 'SENTINEL_2', 'MSI');


INSERT INTO uhai.satellite_platform(code,display_name,mission,sensor) VALUES
 ('LANDSAT_8','Landsat 8','LANDSAT','OLI_TIRS'),
 ('LANDSAT_9','Landsat 9','LANDSAT','OLI_TIRS'),
 ('S3A','Sentinel-3A','SENTINEL_3','SLSTR'),
 ('S3B','Sentinel-3B','SENTINEL_3','SLSTR');

COMMIT;
