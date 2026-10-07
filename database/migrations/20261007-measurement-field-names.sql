-- Rename columns in already initialized databases; values and units are unchanged.
-- Fresh databases already use these names. Safe to reapply.
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
DECLARE item record;
BEGIN
    FOR item IN SELECT * FROM (VALUES
        ('uhai', 'meteo_observation', 'temperature_c', 'temperature'),
        ('uhai', 'meteo_observation', 'humidity_pct', 'humidity'),
        ('uhai', 'meteo_station', 'elevation_m', 'elevation'),
        ('staging', 'sir_station', 'elevation_m', 'elevation')
    ) AS renames(schema_name, table_name, old_name, new_name)
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema=item.schema_name AND table_name=item.table_name
                     AND column_name=item.old_name) THEN
            EXECUTE format('ALTER TABLE %I.%I RENAME COLUMN %I TO %I',
                item.schema_name, item.table_name, item.old_name, item.new_name);
        END IF;
    END LOOP;
END $$;
COMMENT ON COLUMN uhai.meteo_observation.temperature IS 'Air temperature in degrees Celsius; convert during import from an explicitly declared source unit';
COMMENT ON COLUMN uhai.meteo_observation.humidity IS 'Relative humidity in percent, 0..100. NULL means unavailable';
COMMENT ON COLUMN uhai.meteo_station.elevation IS 'Station elevation in metres';
COMMENT ON COLUMN staging.sir_station.elevation IS 'Station elevation in metres';
COMMIT;
