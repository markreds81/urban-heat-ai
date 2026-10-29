\set ON_ERROR_STOP on
BEGIN;
-- Rollback-only contract test. Negative IDs avoid advancing operational sequences.
INSERT INTO uhai.satellite_platform(pkid,code,display_name,mission,sensor)
VALUES(-91001,'TEST_S2','Test only','SENTINEL_2','MSI');
INSERT INTO uhai.satellite_acquisition(pkid,fk_satellite_platform,source_collection,product_id,provider_item_id,observed_at,processing_level)
VALUES(-91001,-91001,'test','test','test','2026-08-02T10:00:31Z','L2A');
INSERT INTO uhai.satellite_grid(pkid,code,srid,resolution_x,resolution_y,origin_x,origin_y,width,height,definition_sha256)
VALUES(-91001,'test10',32632,10,10,699960,4900020,10980,10980,repeat('a',64)),
      (-91002,'test20',32632,20,20,699960,4900020,5490,5490,repeat('b',64));
INSERT INTO uhai.satellite_pixel(pkid,fk_satellite_grid,row,col)
VALUES(-91001,-91001,7605,2506),(-91002,-91002,3802,1253);
INSERT INTO uhai.satellite_extraction(pkid,fk_satellite_acquisition,fk_satellite_grid,provider,file_sha256,file_name,file_bytes,expected_rows,metadata)
VALUES(-91001,-91001,-91001,'test',repeat('c',64),'test.csv.gz',1,1,'{}');
INSERT INTO uhai.sentinel2_observation(pkid,fk_satellite_extraction,fk_satellite_pixel,fk_satellite_grid,
 b03_dn,b03,b03_valid,b04_dn,b04,b04_valid,b08_dn,b08,b08_valid,scl,qa_clear,ndvi)
VALUES(-91001,-91001,-91001,-91001,1000,0,true,2000,.1,true,3000,.2,true,4,true,.33333333);
DO $$
BEGIN
 IF NOT EXISTS (SELECT 1 FROM uhai.satellite_pixel WHERE pkid=-91001 AND
    public.ST_X(geom)=725025 AND public.ST_Y(geom)=4823965) THEN
   RAISE EXCEPTION 'Incorrect centre geometry'; END IF;
 IF EXISTS (SELECT 1 FROM uhai.sentinel2_observation_completed WHERE pkid=-91001) THEN
   RAISE EXCEPTION 'Pending extraction leaked'; END IF;
 BEGIN
  INSERT INTO uhai.satellite_pixel(pkid,fk_satellite_grid,row,col) VALUES(-91003,-91001,7605,2506);
  RAISE EXCEPTION 'Duplicate pixel accepted';
 EXCEPTION WHEN unique_violation THEN NULL; END;
 BEGIN
  INSERT INTO uhai.satellite_pixel(pkid,fk_satellite_grid,row,col) VALUES(-91003,-91001,10980,0);
  RAISE EXCEPTION 'Out of bounds accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.satellite_pixel SET geom=public.ST_SetSRID(public.ST_MakePoint(0,0),32632) WHERE pkid=-91001;
  RAISE EXCEPTION 'Wrong geometry accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.satellite_grid SET origin_x=origin_x+10 WHERE pkid=-91001;
  RAISE EXCEPTION 'Referenced grid moved';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.sentinel2_observation SET fk_satellite_pixel=-91002 WHERE pkid=-91001;
  RAISE EXCEPTION 'Cross-grid pixel accepted';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.sentinel2_observation SET b03='NaN'::real WHERE pkid=-91001;
  RAISE EXCEPTION 'NaN accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.sentinel2_observation SET b03_valid=false WHERE pkid=-91001;
  RAISE EXCEPTION 'Invalid reflectance retained';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.sentinel2_observation SET qa_clear=false WHERE pkid=-91001;
  RAISE EXCEPTION 'Cloud-filtered index accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
 BEGIN
  UPDATE uhai.satellite_extraction SET import_status='completed',started_at=now(),completed_at=now(),importer_version='test' WHERE pkid=-91001;
  RAISE EXCEPTION 'Wrong completion count accepted';
 EXCEPTION WHEN check_violation THEN NULL; END;
END $$;
UPDATE uhai.satellite_extraction SET import_status='completed',imported_rows=1,
 started_at=now(),completed_at=now(),importer_version='test',validation_status='flagged' WHERE pkid=-91001;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM uhai.sentinel2_observation_completed WHERE pkid=-91001)
 OR EXISTS (SELECT 1 FROM uhai.sentinel2_observation_accepted WHERE pkid=-91001) THEN
  RAISE EXCEPTION 'Flagged/completed view policy broken'; END IF;
END $$;
UPDATE uhai.satellite_extraction SET validation_status='accepted' WHERE pkid=-91001;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM uhai.sentinel2_observation_accepted WHERE pkid=-91001) THEN
  RAISE EXCEPTION 'Accepted delivery hidden'; END IF;
END $$;
ROLLBACK;
\echo Satellite schema contract checks passed; fixtures rolled back.
