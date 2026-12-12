"""Shared definitions for direct, complete-input SUHI regression."""
from pathlib import Path
import os,sys,json,hashlib
os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','4')
os.environ.setdefault('LOKY_MAX_CPU_COUNT','4')
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'importers'))  # load_env
sys.path.insert(0,str(ROOT/'audits'))  # WEIGHTS_SQL
from import_sentinel2 import load_env
VERSION='SUHI-20261108'
CLASSES=[10,20,30,40,50,60,70,80,90,95,100]
STATIC=['elevation','builtup_distance']+[f'landcover_{v}' for v in CLASSES]
SPECTRAL=['b03','b04','b08','b11','b12','ndvi','ndmi','vegetation_fraction']
WEATHER=['air_temperature','relative_humidity','weather_age','weather_distance','network_aq','network_itis','network_skytel']
CORE=STATIC+SPECTRAL+['slstr_temperature','slstr_age','slstr_distance']+WEATHER+['season_sin','season_cos']
SIR=['sir_air_temperature','sir_relative_humidity','sir_age','sir_distance']
POLICY=dict(target='SUHI = observed Landsat cell LST minus same-acquisition rural area-weighted mean',
 domain='Arezzo municipality only; adopted QGIS rural reference',cell_size=100,
 rural_coverage=.8,rural_cell_purity=.8,target_coverage=.8,s2_coverage=.8,static_coverage=.8,
 temperature_uncertainty=3.,s2_max_age=72*3600,slstr_max_age=3600,slstr_time_guard=60,
 slstr_distance=1500.,weather_max_age=1800,weather_distance=5000.,sir_distance=30000.,
 missing_inputs='No imputation or NaN handling. Every declared input must be finite; otherwise no prediction.',
 quality_note='3 K is a provisional study screening rule following the availability audit, not a universal sensor recommendation or a performance-tuned threshold.',
 slstr_role='Auxiliary predictor at native centres; never a rural-reference truth or fabricated 1 km footprint',
 optional_sources='SIR is required by a separately named extended contract only; it is not a fallback for urban weather',
 core_features=CORE,sir_extra_features=SIR)

def log(s):print(s,flush=True)
def default(x):
 if hasattr(x,'isoformat'):return x.isoformat()
 if isinstance(x,np.generic):return x.item()
 if isinstance(x,Path):return str(x)
 raise TypeError(type(x).__name__)
def save_json(path,obj):
 temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(obj,indent=2,default=default,allow_nan=False)+'\n');temp.replace(path)
def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def connection():
 import psycopg
 load_env(ROOT/'.env')
 return psycopg.connect(host=os.getenv('PGHOST','127.0.0.1'),port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')),
  dbname=os.getenv('PGDATABASE','uhai'),user=os.getenv('PGUSER','uhai'),password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')),connect_timeout=10)
def readonly(conn):
 conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
 conn.execute("SET LOCAL TIME ZONE 'UTC'");conn.execute("SET LOCAL statement_timeout='180s'");conn.execute("SET LOCAL temp_file_limit='512MB'")
def warp_mean(array,transform,srid,bounds,shape,nodata=None):
 from osgeo import gdal,osr
 gdal.UseExceptions();a=np.asarray(array,dtype='float32')
 source=gdal.GetDriverByName('MEM').Create('',a.shape[1],a.shape[0],1,gdal.GDT_Float32)
 srs=osr.SpatialReference();srs.ImportFromEPSG(srid);source.SetProjection(srs.ExportToWkt());source.SetGeoTransform(transform)
 b=source.GetRasterBand(1);b.WriteArray(a)
 if nodata is not None:b.SetNoDataValue(nodata)
 args=dict(format='MEM',dstSRS='EPSG:32632',outputBounds=bounds,width=shape[1],height=shape[0],resampleAlg='average',outputType=gdal.GDT_Float32,
  warpOptions=['INIT_DEST=0','NUM_THREADS=2'])
 if nodata is not None:args.update(srcNodata=nodata,dstNodata=nodata)
 result=gdal.Warp('',source,**args)
 return result.ReadAsArray()
def source_array(rows,values,resolution,origin,srid,bounds,shape):
 """Georeferenced sparse native samples padded with known-zero validity."""
 rows=np.asarray(rows,dtype='int32');minrow,mincol=rows.min(axis=0)-16;maxrow,maxcol=rows.max(axis=0)+16
 a=np.full((maxrow-minrow+1,maxcol-mincol+1),-9999.,dtype='float32');iy=rows[:,0]-minrow;ix=rows[:,1]-mincol
 v=np.asarray(values,dtype='float32');valid=np.isfinite(v)
 a[iy[valid],ix[valid]]=v[valid]
 transform=(origin[0]+mincol*resolution,resolution,0,origin[1]-minrow*resolution,0,-resolution)
 average=warp_mean(a,transform,srid,bounds,shape,-9999.)
 coverage=warp_mean((a!=-9999).astype('float32'),transform,srid,bounds,shape,None)
 average[average==-9999.]=np.nan
 return average,coverage

def complete(frame,features):return np.isfinite(frame[features].to_numpy(dtype=float)).all(axis=1)
def predict_bundle(bundle,frame):
 if set(bundle['features'])-set(frame.columns):raise ValueError('Missing required predictor columns')
 if not complete(frame,bundle['features']).all():raise ValueError('Required predictor missing/nonfinite: no prediction')
 return bundle['estimator'].predict(frame[bundle['features']])
