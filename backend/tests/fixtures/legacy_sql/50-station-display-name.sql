-- Safe for both legacy databases and fresh installations.
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'uhai' AND table_name = 'meteo_station' AND column_name = 'name') THEN
        ALTER TABLE uhai.meteo_station RENAME COLUMN name TO display_name;
    END IF;
END $$;
COMMIT;
