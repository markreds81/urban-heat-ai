#!/usr/bin/env python3
"""Independent verification of official model artifacts; never queries or writes DB."""
import argparse
import hashlib
import json
import os
from pathlib import Path
os.environ.setdefault('OMP_NUM_THREADS','4')
import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

def sha(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def require(ok,msg):
 if not ok:raise ValueError(msg)
def verify(out):
 m=json.loads((out/'manifest.json').read_text());report=json.loads((out/'report.json').read_text())
 require(m['status']=='complete','Run is incomplete')
 require(m['database']['read_only']=='on','Snapshot must be read only')
 for path,expected in m['artifacts'].items():require(sha(out/path)==expected,f'Hash: {path}')
 plan=json.loads((out/'scene_plan.json').read_text())
 inventory=json.loads((out/'source_inventory.json').read_text())
 require(len(m['scenes'])==len(plan),'Incomplete scene extraction')
 for planned,actual in zip(plan,m['scenes']):
  require(planned['landsat_id']==actual['landsat_id'],'Scene plan identity')
  when=pd.Timestamp(planned['observed_at']);block=when.date().toordinal()//8
  inspected=pd.Timestamp('2026-08-07').date().toordinal()//8
  fold=int(hashlib.sha256(f'uhai-official-v1:42:{block}'.encode()).hexdigest()[:8],16)%5
  assigned='train' if block==inspected else {0:'test',1:'validation'}.get(fold,'train')
  require(planned['block']==block,'Time block definition')
  require(planned['split'] in (assigned,'embargo'),'Fixed split assignment')
  candidates=[x for x in inventory if x['mission']=='SENTINEL_2' and x['resolution_x']==20
   and 0<=(when-pd.Timestamp(x['observed_at'])).total_seconds()<=259200]
  latest=max(pd.Timestamp(x['observed_at']) for x in candidates)
  selected=[x for x in candidates if pd.Timestamp(x['observed_at'])==latest]
  require(len(selected)==1 and selected[0]['pkid']==planned['sentinel2_id'],'Latest nonfuture S2 choice')
  require(selected[0]['file_sha256']==planned['sentinel2_hash'],'S2 delivery provenance')
 frames=[]
 for scene in m['scenes']:
  if scene['rows']:
   require(sha(out/scene['path'])==scene['sha256'],'Scene hash')
   f=pd.read_parquet(out/scene['path']);require(len(f)==scene['rows'],'Scene row count')
   require(f.landsat_extraction_id.eq(scene['landsat_id']).all(),'Scene identity')
   require(f.sentinel2_extraction_id.eq(scene['sentinel2_id']).all(),'S2 identity')
   require(f['split'].eq(scene['split']).all(),'Split provenance')
   require(f.target_coverage.ge(.75).all() and f.sentinel2_coverage.ge(.8-1e-9).all(),'Coverage')
   require(f.sentinel2_age.between(0,259200).all(),'S2 age')
   require(f.surface_temperature.notna().all(),'Missing target')
   for weather in f.meteorology.map(json.loads):
    for w in weather:
     require(0<=w['age']<=1800,'Weather time')
     require(w['distance']<=(30000 if w['provider']=='MH' else 5000),'Weather distance')
     require(w['humidity_at'] is None or w['humidity_at']==w['temperature_at'],'Humidity pairing')
   for text in f.sentinel3.dropna():
    s=json.loads(text);require(60<=s['age']<=3600 and s['distance']<=1500,'SLSTR time/distance')
   frames.append(f)
 data=pd.concat(frames,ignore_index=True)
 data=data[data.has_urban_weather & data['split'].isin(['train','validation','test'])].reset_index(drop=True)
 ids=['landsat_extraction_id','cell_size','cell_row','cell_col']
 require(not data.duplicated(ids).any(),'Duplicate dataset cell')
 membership=pd.read_parquet(out/'membership.parquet')
 require(np.array_equal(data[ids].to_numpy(),membership[ids].to_numpy()),'Membership identity/order')
 require(np.array_equal(data['split'].to_numpy(),membership['split'].to_numpy()),'Membership split')
 for a,b in [('train','validation'),('train','test'),('validation','test')]:
  left=data[data['split']==a];right=data[data['split']==b]
  require(not(set(left.time_block)&set(right.time_block)),'Shared blocks')
  require(not(set(left.date)&set(right.date)),'Shared dates')
  delta=abs(left.observed_at.drop_duplicates().to_numpy()[:,None]-right.observed_at.drop_duplicates().to_numpy()[None,:])
  require(delta.min()>pd.Timedelta(days=1),'Embargo')
  for col in ['slstr_observation_id','aq_temperature_id','itis_temperature_id','skytel_temperature_id','sir_temperature_id']:
   require(not(set(left[col].dropna())&set(right[col].dropna())),'Shared source observation')
 require(not data[(data.date=='2026-08-07') & (data['split']!='train')].shape[0],'Inspected date in holdout')
 allowed={'b03','b04','b08','b11','b12','ndvi','ndmi','vegetation_fraction','day_sin','day_cos',
  'aq_air_temperature','aq_relative_humidity','itis_air_temperature','itis_relative_humidity',
  'skytel_air_temperature','skytel_relative_humidity','sir_air_temperature','sir_relative_humidity','slstr_surface_temperature'}
 with threadpool_limits(limits=4):
  for split in ('validation','test'):
   df=data[data['split']==split].reset_index(drop=True);pred=pd.read_parquet(out/f'{split}_predictions.parquet')
   require(np.array_equal(df[ids].to_numpy(),pred[ids].to_numpy()),'Prediction identity/order')
   y=df.surface_temperature.to_numpy()
   for key,features in report['features'].items():
    bundle=joblib.load(out/f'{key}.joblib')
    require(bundle['features']==features and set(features)<=allowed,'Feature contract/leakage')
    require(bundle['dataset_policy_sha256']==sha(out/'dataset_policy.sql'),'Model policy hash')
    p=bundle['model'].predict(df[features])
    require(np.allclose(p,pred[key],atol=1e-10,rtol=0),'Reloaded predictions')
    error=p-y;mae=float(np.abs(error).mean());rmse=float(np.sqrt(np.mean(error**2)))
    r2=float(1-np.sum(error**2)/np.sum((y-y.mean())**2))
    macro=float(pd.DataFrame(dict(date=df.date,error=np.abs(error))).groupby('date').error.mean().mean())
    for metric,value in [('mae',mae),('rmse',rmse),('r2',r2),('date_macro_mae',macro)]:
     require(abs(value-report['scores'][key][split][metric])<1e-9,f'Metric {key}/{split}/{metric}')
 return dict(status='verified',artifacts=len(m['artifacts']),cells=len(data),test_dates=data[data['split']=='test'].date.nunique(),
  checks=['hashes','snapshot membership','quality and temporal guards','split embargo','source observation separation',
    'feature allowlist','model reload predictions','independent numpy metrics'])
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);a=p.parse_args()
 print(json.dumps(verify(a.run),indent=2))
