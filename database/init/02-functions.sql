-- UHAI development schema, part 2 of 3: functions and triggers.
-- Requires 01-schema.sql. Validation triggers and read views; no data are loaded here.
\set ON_ERROR_STOP on
BEGIN;

CREATE OR REPLACE FUNCTION uhai.check_meteo_observation_value()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    variable record;
BEGIN
    SELECT code, valid_min, valid_max INTO STRICT variable
        FROM uhai.meteo_variable WHERE pkid = NEW.fk_meteo_variable;
    IF NEW.value < variable.valid_min OR NEW.value > variable.valid_max THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation',
            MESSAGE = format('Value %s is outside the plausibility bounds of %s', NEW.value, variable.code);
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_meteo_observation_value
    BEFORE INSERT OR UPDATE OF fk_meteo_variable, value ON uhai.meteo_observation
    FOR EACH ROW EXECUTE FUNCTION uhai.check_meteo_observation_value();

-- Satellite geometry is constructed once per source-grid pixel.
CREATE OR REPLACE FUNCTION uhai.check_satellite_pixel()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    grid record;
    expected public.geometry;
BEGIN
    SELECT * INTO STRICT grid FROM uhai.satellite_grid WHERE pkid = NEW.fk_satellite_grid;
    IF NEW.row < 0 OR (grid.height IS NOT NULL AND NEW.row >= grid.height) OR NEW.col < 0 OR (grid.width IS NOT NULL AND NEW.col >= grid.width) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Pixel is outside the full source grid';
    END IF;
    expected := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(
        grid.origin_x + (NEW.col + 0.5) * grid.resolution_x,
        grid.origin_y - (NEW.row + 0.5) * grid.resolution_y), grid.srid), 32632);
    IF NEW.geom IS NOT NULL AND (public.ST_IsEmpty(NEW.geom) OR
        NOT public.ST_DWithin(NEW.geom, expected, 0.001)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Pixel centre disagrees with the source grid';
    END IF;
    NEW.geom := expected;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_satellite_pixel_geometry
    BEFORE INSERT OR UPDATE ON uhai.satellite_pixel
    FOR EACH ROW EXECUTE FUNCTION uhai.check_satellite_pixel();

-- Referenced grid definitions cannot move already persisted pixel centres.
CREATE OR REPLACE FUNCTION uhai.protect_satellite_grid()
RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF ROW(NEW.srid, NEW.resolution_x, NEW.resolution_y, NEW.origin_x, NEW.origin_y,
           NEW.rotation_x, NEW.rotation_y, NEW.definition_sha256)
       IS DISTINCT FROM
       ROW(OLD.srid, OLD.resolution_x, OLD.resolution_y, OLD.origin_x, OLD.origin_y,
           OLD.rotation_x, OLD.rotation_y, OLD.definition_sha256)
       AND (EXISTS (SELECT 1 FROM uhai.satellite_pixel WHERE fk_satellite_grid = OLD.pkid)
            OR EXISTS (SELECT 1 FROM uhai.satellite_extraction WHERE fk_satellite_grid = OLD.pkid)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Referenced grid definition is immutable; create a new grid';
    END IF;
    IF (OLD.width IS NOT NULL AND NEW.width IS DISTINCT FROM OLD.width) OR
       (OLD.height IS NOT NULL AND NEW.height IS DISTINCT FROM OLD.height) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Known source-grid dimensions are immutable';
    END IF;
    IF (NEW.width IS DISTINCT FROM OLD.width OR NEW.height IS DISTINCT FROM OLD.height) AND
       EXISTS (SELECT 1 FROM uhai.satellite_pixel WHERE fk_satellite_grid = OLD.pkid AND
          (col >= NEW.width OR row >= NEW.height)) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'Source dimensions exclude existing pixels';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_satellite_grid_definition
    BEFORE UPDATE ON uhai.satellite_grid
    FOR EACH ROW EXECUTE FUNCTION uhai.protect_satellite_grid();

CREATE OR REPLACE VIEW uhai.sentinel2_observation_completed AS
SELECT o.* FROM uhai.sentinel2_observation o
JOIN uhai.satellite_extraction e ON e.pkid = o.fk_satellite_extraction
WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.sentinel2_observation_accepted AS
SELECT o.* FROM uhai.sentinel2_observation o
JOIN uhai.satellite_extraction e ON e.pkid = o.fk_satellite_extraction
WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';
COMMENT ON VIEW uhai.sentinel2_observation_accepted IS 'Completed, scientifically accepted deliveries only. Not an ML-ready dataset: select versions explicitly and apply feature-specific quality, spatial and temporal policies.';


CREATE OR REPLACE FUNCTION uhai.check_thermal_observation_source()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE source record;
BEGIN
 SELECT p.mission,p.sensor,e.fk_satellite_grid INTO STRICT source
 FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
 JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform WHERE e.pkid=NEW.fk_satellite_extraction;
 IF (TG_TABLE_NAME='landsat_observation' AND (source.mission <> 'LANDSAT' OR source.sensor <> 'OLI_TIRS' OR source.fk_satellite_grid IS NULL)) OR
    (TG_TABLE_NAME='sentinel3_observation' AND (source.mission <> 'SENTINEL_3' OR source.sensor <> 'SLSTR' OR source.fk_satellite_grid IS NOT NULL)) THEN
  RAISE EXCEPTION USING ERRCODE='check_violation', MESSAGE='Thermal observation source or sampling geometry does not match table';
 END IF;
 RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER trg_landsat_observation_source BEFORE INSERT OR UPDATE OF fk_satellite_extraction ON uhai.landsat_observation FOR EACH ROW EXECUTE FUNCTION uhai.check_thermal_observation_source();
CREATE OR REPLACE TRIGGER trg_sentinel3_observation_source BEFORE INSERT OR UPDATE OF fk_satellite_extraction ON uhai.sentinel3_observation FOR EACH ROW EXECUTE FUNCTION uhai.check_thermal_observation_source();
CREATE OR REPLACE VIEW uhai.landsat_observation_completed AS SELECT o.* FROM uhai.landsat_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.landsat_observation_accepted AS SELECT o.* FROM uhai.landsat_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';
CREATE OR REPLACE VIEW uhai.sentinel3_observation_completed AS SELECT o.* FROM uhai.sentinel3_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed';
CREATE OR REPLACE VIEW uhai.sentinel3_observation_accepted AS SELECT o.* FROM uhai.sentinel3_observation o JOIN uhai.satellite_extraction e ON e.pkid=o.fk_satellite_extraction WHERE e.import_status = 'completed' AND e.validation_status = 'accepted';



-- BEGIN MUNICIPAL RURAL REFERENCE
CREATE OR REPLACE VIEW uhai.suhi_rural_reference AS
WITH versions AS (
 SELECT l.*,count(*) OVER(PARTITION BY code) AS version_count
 FROM uhai.territorial_layer l
 WHERE code IN ('AREZZO_RURAL_MASK_QGIS','AREZZO_MUNICIPAL_BOUNDARY_QGIS')
), rural AS (
 SELECT f.* FROM uhai.territorial_feature f JOIN versions l ON l.pkid=f.fk_territorial_layer
 WHERE l.code='AREZZO_RURAL_MASK_QGIS' AND l.version_count=1
 AND f.class_value=1 AND NOT f.is_nodata
), boundary AS (
 SELECT l.pkid AS layer_id,public.ST_UnaryUnion(public.ST_Collect(f.geom)) AS geom
 FROM uhai.territorial_feature f JOIN versions l ON l.pkid=f.fk_territorial_layer
 WHERE l.code='AREZZO_MUNICIPAL_BOUNDARY_QGIS' AND l.version_count=1
 GROUP BY l.pkid
)
SELECT r.pkid AS fk_territorial_feature,r.fk_territorial_layer,
 b.layer_id AS boundary_layer_id,r.source_feature_id,
 clipped.geom::public.geometry(MultiPolygon,3003) AS geom
FROM rural r CROSS JOIN boundary b
CROSS JOIN LATERAL (
 SELECT public.ST_Multi(public.ST_CollectionExtract(public.ST_Intersection(r.geom,b.geom),3)) AS geom
) clipped
WHERE NOT public.ST_IsEmpty(clipped.geom);
COMMENT ON VIEW uhai.suhi_rural_reference IS 'Operational rural reference: original QGIS rural mask intersected with Arezzo municipal boundary, EPSG:3003. User clarified municipal-only scope on 2026-11-08; exterior source cells are excluded from analysis, no exterior satellite request. Original layers remain unchanged. Exact polygon intersection, not whole-cell centre selection. Multiple source versions yield no selection until version policy is resolved explicitly. No temperature aggregation or SUHI calculation.';
-- END MUNICIPAL RURAL REFERENCE

COMMIT;
