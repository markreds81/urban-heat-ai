\set ON_ERROR_STOP on
BEGIN READ ONLY;
DO $$
DECLARE mask record; observed record; key text;
BEGIN
 FOR mask IN SELECT * FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS' LOOP
  FOR key IN SELECT unnest(ARRAY['0','1','nodata']) LOOP
   SELECT sum(public.ST_Area(geom))/100 AS pixels INTO observed
    FROM uhai.territorial_feature WHERE fk_territorial_layer=mask.pkid
    AND CASE WHEN is_nodata THEN 'nodata' ELSE class_value::text END=key;
   IF abs(observed.pixels-(mask.metadata->'counts'->>key)::double precision)>.00001 THEN
    RAISE EXCEPTION 'Source-grid class coverage mismatch for %',key;
   END IF;
  END LOOP;
  IF EXISTS(SELECT 1 FROM uhai.territorial_feature WHERE fk_territorial_layer=mask.pkid
   AND (public.ST_SRID(geom)<>3003 OR NOT public.ST_IsValid(geom))) THEN
   RAISE EXCEPTION 'Invalid source CRS or geometry';
  END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS')
  AND (SELECT count(*) FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS')=1
  AND (SELECT count(*) FROM uhai.territorial_layer WHERE code='AREZZO_MUNICIPAL_BOUNDARY_QGIS')=1 THEN
  IF NOT EXISTS(SELECT 1 FROM uhai.suhi_rural_reference) THEN
   RAISE EXCEPTION 'Municipal rural reference is empty';
  END IF;
  IF EXISTS(SELECT 1 FROM uhai.suhi_rural_reference r
   JOIN uhai.territorial_feature b ON b.fk_territorial_layer=r.boundary_layer_id
   WHERE public.ST_Area(public.ST_Difference(r.geom,b.geom))>0.000001) THEN
   RAISE EXCEPTION 'Rural reference extends outside the municipality';
  END IF;
 END IF;
END $$;
ROLLBACK;
