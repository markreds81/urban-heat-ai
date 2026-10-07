-- Preserve the complete MeteoHub vertical level and time range.
-- Existing observations remain unknown (NULL); no context is invented.
BEGIN;
ALTER TABLE uhai.meteo_observation
    ADD COLUMN level_type2 int4,
    ADD COLUMN level_value2 double precision,
    ADD COLUMN timerange int4[] CHECK (timerange IS NULL OR cardinality(timerange) = 3);
DROP INDEX uhai.uq_meteo_observation;
CREATE UNIQUE INDEX uq_meteo_observation ON uhai.meteo_observation
    (fk_meteo_station, fk_meteo_variable, observed_at, level_type, level_value,
     level_type2, level_value2, timerange) NULLS NOT DISTINCT;
COMMENT ON COLUMN uhai.meteo_observation.timerange IS
    'Original MeteoHub [time range indicator, P1, P2]; no conversion';
COMMIT;
