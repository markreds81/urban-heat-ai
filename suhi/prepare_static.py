"""Persist compact 100 m static covariates from hash-verified original QGIS sources."""
import argparse,importlib.metadata,json,math
from pathlib import Path
from common import *

def main():
 from osgeo import gdal,ogr,osr
 from psycopg.types.json import Jsonb
 import pandas as pd
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-dir',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
 if args.output.exists():raise ValueError('Output exists')
 args.output.mkdir(parents=True);gdal.UseExceptions();ogr.UseExceptions()
 with connection() as conn:
  readonly(conn)
  masks=conn.execute("SELECT source_sha256,project_sha256,metadata FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS'").fetchall()
  if len(masks)!=1:raise ValueError('Ambiguous rural source')
  source_hash,project_hash,meta=masks[0];raw=meta['verified_rule_sources']
  for rel,expected in raw.items():
   if sha(args.project_dir/rel)!=expected:raise ValueError('Original static source hash changed: '+rel)
  parts=conn.execute("SELECT ST_AsBinary(ST_Transform(f.geom,32632)) FROM uhai.territorial_feature f JOIN uhai.territorial_layer l ON l.pkid=f.fk_territorial_layer WHERE l.code='AREZZO_MUNICIPAL_BOUNDARY_QGIS'").fetchall()
  if len(parts)!=1:raise ValueError('Ambiguous municipality')
  boundary=ogr.CreateGeometryFromWkb(bytes(parts[0][0]));xmin,xmax,ymin,ymax=boundary.GetEnvelope()
  xmin=math.floor(xmin/100)*100;ymin=math.floor(ymin/100)*100;xmax=math.ceil(xmax/100)*100;ymax=math.ceil(ymax/100)*100
  bounds=[xmin,ymin,xmax,ymax];shape=[round((ymax-ymin)/100),round((xmax-xmin)/100)]
  srs=osr.SpatialReference();srs.ImportFromEPSG(32632)
  raster=gdal.GetDriverByName('MEM').Create('',shape[1],shape[0],1,gdal.GDT_Byte);raster.SetProjection(srs.ExportToWkt());raster.SetGeoTransform((xmin,100,0,ymax,0,-100))
  ds=ogr.GetDriverByName('MEM').CreateDataSource('');layer=ds.CreateLayer('boundary',srs=srs);f=ogr.Feature(layer.GetLayerDefn());f.SetGeometry(boundary);layer.CreateFeature(f);gdal.RasterizeLayer(raster,[1],layer,burn_values=[1]);inside=raster.ReadAsArray()==1
  land_path=next(rel for rel in raw if 'worldcover_arezzo_3003' in rel);dtm_path=next(rel for rel in raw if 'aligned_v3' in rel);dist_path=next(rel for rel in raw if 'distance_to_builtup' in rel)
  land_ds=gdal.Open(str(args.project_dir/land_path));land=land_ds.ReadAsArray();transform=land_ds.GetGeoTransform()
  lc_coverage=warp_mean((land!=0).astype('float32'),transform,3003,bounds,shape)
  fields={}
  for cls in CLASSES:
   fields[f'landcover_{cls}']=warp_mean(np.where(land==0,-9999.,(land==cls).astype(float)),transform,3003,bounds,shape,-9999.)
  for key,rel in [('elevation',dtm_path),('builtup_distance',dist_path)]:
   d=gdal.Open(str(args.project_dir/rel));a=d.ReadAsArray();nd=d.GetRasterBand(1).GetNoDataValue();valid=np.isfinite(a)&(land!=0)
   if nd is not None:valid&=a!=nd
   fields[key]=warp_mean(np.where(valid,a,-9999.),d.GetGeoTransform(),3003,bounds,shape,-9999.)
   if key=='elevation':dem_coverage=warp_mean(valid.astype('float32'),d.GetGeoTransform(),3003,bounds,shape)
  keep=inside&(lc_coverage>=.8)&(dem_coverage>=.8)
  for a in fields.values():keep&=np.isfinite(a)&(a!=-9999.)
  iy,ix=np.where(keep);frame=pd.DataFrame({k:v[keep].astype(float) for k,v in fields.items()})
  frame['cell_row']=np.rint((ymax-(iy+.5)*100)/100-.5).astype(int)
  frame['cell_col']=np.rint((xmin+(ix+.5)*100)/100-.5).astype(int)
  frame['x']=xmin+(ix+.5)*100;frame['y']=ymax-(iy+.5)*100
  frame['landcover_coverage']=lc_coverage[keep];frame['elevation_coverage']=dem_coverage[keep]
  frame.to_parquet(args.output/'static.parquet',index=False,compression='zstd')
  info=dict(bounds=bounds,shape=shape,features=STATIC,source_rasters=raw,mask_sha256=source_hash,project_sha256=project_hash,
   method='GDAL area-average to common 100 m EPSG:32632 grid; municipal-centre selection; >=80% landcover and elevation support; categorical fractions, no invented missing values',
   gdal_version=gdal.VersionInfo(),environment={p:importlib.metadata.version(p) for p in ['numpy','pandas','psycopg','pyarrow']},units={'elevation':'metres','builtup_distance':'metres'})
  save_json(args.output/'static_sources.json',info)
  for rel,expected in raw.items():
   if sha(args.project_dir/rel)!=expected:raise ValueError('Static source changed during processing')
 # Register a compact derived vector grid in existing geographic tables; no observation copy.
 path=args.output/'static.gpkg';gpkg=ogr.GetDriverByName('GPKG').CreateDataSource(str(path));native=osr.SpatialReference();native.ImportFromEPSG(3003)
 layer=gpkg.CreateLayer('suhi_static_100m',srs=native,geom_type=ogr.wkbMultiPolygon);layer.CreateField(ogr.FieldDefn('attributes',ogr.OFTString))
 convert=osr.CoordinateTransformation(srs,native);feature_rows=[]
 layer.StartTransaction()
 for record in frame.to_dict('records'):
  x,y=record['x'],record['y'];geom=ogr.CreateGeometryFromWkt(f'POLYGON(({x-50} {y-50},{x+50} {y-50},{x+50} {y+50},{x-50} {y+50},{x-50} {y-50}))');geom.AssignSpatialReference(srs);geom.Transform(convert);geom=ogr.ForceToMultiPolygon(geom)
  props=json.loads(json.dumps(record,default=default));f=ogr.Feature(layer.GetLayerDefn());f.SetField('attributes',json.dumps(props));f.SetGeometry(geom);layer.CreateFeature(f)
  feature_rows.append((f'{int(record["cell_row"])}:{int(record["cell_col"])}',props,bytes(geom.ExportToWkb())))
 layer.CommitTransaction();gpkg.FlushCache();layer=None;gpkg=None;file_hash=sha(path);info['static_rows']=len(frame)
 with connection() as conn:
  conn.execute("SELECT pg_advisory_xact_lock(hashtext('uhai.suhi_static_import'))")
  if conn.execute("SELECT 1 FROM uhai.territorial_layer WHERE code='AREZZO_STATIC_COVARIATES_100M'").fetchone():raise ValueError('Static grid already registered; select existing version instead of overwriting')
  pk=conn.execute('''INSERT INTO uhai.territorial_layer(code,display_name,source_kind,source_path,source_sha256,project_sha256,srid,metadata)
   VALUES('AREZZO_STATIC_COVARIATES_100M','Derived static SUHI covariates, 100 m','vector_polygon',%s,%s,%s,3003,%s) RETURNING pkid''',
   (str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),file_hash,project_hash,Jsonb(info))).fetchone()[0]
  with conn.cursor() as cursor:cursor.executemany('''INSERT INTO uhai.territorial_feature(fk_territorial_layer,source_feature_id,properties,geom)
   VALUES(%s,%s,%s,ST_GeomFromWKB(%s,3003))''',[(pk,key,Jsonb(props),wkb) for key,props,wkb in feature_rows])
 info['layer_id']=pk;info['file_sha256']=file_hash;save_json(args.output/'manifest.json',info);log(f'Static grid imported: {len(frame)} cells, layer {pk}')
if __name__=='__main__':main()
