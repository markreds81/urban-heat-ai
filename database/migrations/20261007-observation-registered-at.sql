-- Source-system registration time, not UHAI ingestion time.
-- Existing observations remain NULL; no timestamp is invented.
BEGIN;
SET LOCAL lock_timeout = '10s';
ALTER TABLE uhai.meteo_observation
    ADD COLUMN IF NOT EXISTS registered_at timestamptz;
COMMENT ON COLUMN uhai.meteo_observation.observed_at IS 'Time the station observed the event';
COMMENT ON COLUMN uhai.meteo_observation.registered_at IS 'Time the source system registered the event, supplied by that source. NULL when unavailable; never the UHAI ingestion time';
COMMIT;
