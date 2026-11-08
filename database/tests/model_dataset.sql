\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout='30s';
DO $$
DECLARE caught boolean; ls bigint; s2 bigint; r record; expected double precision;
BEGIN
 caught:=false;
 BEGIN PERFORM * FROM uhai.model_dataset_v1(-1,-1,31);
 EXCEPTION WHEN raise_exception THEN
  IF SQLERRM NOT LIKE 'Cell size must%' THEN RAISE; END IF;
  caught:=true;
 END;
 IF NOT caught THEN RAISE EXCEPTION 'Invalid cell size was admitted'; END IF;
 caught:=false;
 BEGIN PERFORM * FROM uhai.model_dataset_v1(-1,-1,120);
 EXCEPTION WHEN raise_exception THEN
  IF SQLERRM NOT LIKE 'Landsat extraction is unavailable%' THEN RAISE; END IF;
  caught:=true;
 END;
 IF NOT caught THEN RAISE EXCEPTION 'Missing extraction was admitted'; END IF;
 -- Optional real-delivery regression; identities resolved by product, not PK.
 SELECT pkid INTO ls FROM uhai.model_extraction_v1
 WHERE product_id='LC08_L2SP_192030_20260807_02_T1';
 SELECT pkid INTO s2 FROM uhai.model_extraction_v1
 WHERE product_id='S2C_MSIL2A_20260805T101021_R022_T32TQP_20260805T152019'
 AND resolution_x=20;
 IF ls IS NOT NULL AND s2 IS NOT NULL THEN
  SELECT * INTO STRICT r FROM uhai.model_dataset_v1(ls,s2,120,810,1500);
  SELECT avg(o.surface_temperature) INTO expected
  FROM uhai.landsat_observation o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
  WHERE o.fk_satellite_extraction=ls AND p.row BETWEEN 3240 AND 3243
   AND p.col BETWEEN 6000 AND 6003;
  IF abs(r.surface_temperature-expected)>1e-10 OR r.target_valid_count<>16
    OR r.target_coverage<>1 OR abs(r.sentinel2_coverage-1)>1e-8
    OR public.ST_SRID(r.geom)<>32632 OR r.sentinel2_age<0
    OR r.sentinel2_age>259200 THEN
   RAISE EXCEPTION 'Real-cell target/coverage/provenance regression';
  END IF;
  IF EXISTS(SELECT 1 FROM jsonb_array_elements(r.meteorology) w
   WHERE (w->>'age')::numeric NOT BETWEEN 0 AND 1800
    OR (w->>'distance')::numeric>CASE WHEN w->>'provider'='MH' THEN 30000 ELSE 5000 END
    OR (w->>'humidity_at' IS NOT NULL AND w->>'humidity_at'<>w->>'temperature_at')) THEN
   RAISE EXCEPTION 'Weather age, distance or pairing regression';
  END IF;
  IF r.sentinel3 IS NOT NULL AND ((r.sentinel3->>'age')::numeric NOT BETWEEN 60 AND 3600
    OR (r.sentinel3->>'distance')::numeric>1500) THEN
   RAISE EXCEPTION 'SLSTR temporal/spatial guard regression';
  END IF;
  caught:=false;
  BEGIN PERFORM * FROM uhai.model_dataset_v1(ls,-1);
  EXCEPTION WHEN raise_exception THEN
   IF SQLERRM NOT LIKE 'Sentinel-2 extraction is unavailable%' THEN RAISE; END IF;
   caught:=true;
  END;
  IF NOT caught THEN RAISE EXCEPTION 'Missing S2 extraction was admitted'; END IF;
 END IF;
 IF EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
  WHERE n.nspname='uhai' AND c.relname IN ('model_extraction_v1','landsat_quality_v1',
   'sentinel2_quality_v1','sentinel3_quality_v1') AND c.relkind<>'v') THEN
  RAISE EXCEPTION 'Quality objects must be ordinary non-materialized views';
 END IF;
END $$;
ROLLBACK;
