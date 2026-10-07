-- Run once after 30-meteo-context.sql. Does not alter observations or variable IDs.
BEGIN;
CREATE SEQUENCE uhai.meteo_unit_seq AS int4 START WITH 1 INCREMENT BY 1;
CREATE TABLE uhai.meteo_unit (
    pkid int4 NOT NULL DEFAULT nextval('uhai.meteo_unit_seq') PRIMARY KEY,
    code varchar(50) NOT NULL UNIQUE,
    name varchar(255) NOT NULL,
    wmo_uri text UNIQUE
);
ALTER SEQUENCE uhai.meteo_unit_seq OWNED BY uhai.meteo_unit.pkid;
ALTER TABLE uhai.meteo_variable
    ADD COLUMN fk_meteo_unit int4 REFERENCES uhai.meteo_unit(pkid),
    ADD COLUMN wmo_fxy varchar(6) GENERATED ALWAYS AS (
        CASE WHEN code ~ '^B[0-9]{5}$' THEN '0' || substring(code FROM 2) END
    ) STORED;
CREATE INDEX idx_meteo_variable_unit ON uhai.meteo_variable(fk_meteo_unit);
-- Preserve any pre-existing unit strings exactly, including custom/local units.
-- Names are initially the original strings until explicitly verified against WMO.
INSERT INTO uhai.meteo_unit (code, name)
    SELECT DISTINCT unit, unit FROM uhai.meteo_variable WHERE unit IS NOT NULL;
UPDATE uhai.meteo_variable v SET fk_meteo_unit = u.pkid
    FROM uhai.meteo_unit u WHERE u.code = v.unit;
ALTER TABLE uhai.meteo_variable DROP COLUMN unit;
COMMENT ON COLUMN uhai.meteo_variable.wmo_fxy IS
    'Derived FXY for Bxxxxx codes; a syntactic identifier, not proof of WMO catalog support';
COMMENT ON COLUMN uhai.meteo_variable.fk_meteo_unit IS
    'Unit of the original values; NULL allowed for unmapped legacy variables only';
COMMIT;
