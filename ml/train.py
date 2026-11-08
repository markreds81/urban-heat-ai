#!/usr/bin/env python3
"""Official v1: database-only, retrospective LST estimation on held-out time blocks."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import html
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import time

os.environ.setdefault('OMP_NUM_THREADS','4')
os.environ.setdefault('OPENBLAS_NUM_THREADS','4')
import joblib
import numpy as np
import pandas as pd
import psycopg
from psycopg.rows import dict_row
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error,mean_squared_error,r2_score
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from import_sentinel2 import load_env
VERSION='official-v1.0.0'
SEED=42
S2=['b03','b04','b08','b11','b12','ndvi','ndmi','vegetation_fraction']
SEASON=['day_sin','day_cos']
URBAN=[f'{n}_{v}' for n in ('aq','itis','skytel') for v in ('air_temperature','relative_humidity')]
SIR=['sir_air_temperature','sir_relative_humidity']
SLSTR=['slstr_surface_temperature']
FEATURES={'median':S2+SEASON,'satellite_only':S2+SEASON,
 'urban_primary':S2+SEASON+URBAN,'urban_sir':S2+SEASON+URBAN+SIR,
 'urban_slstr':S2+SEASON+URBAN+SLSTR}
NETWORKS={('CNR','AQ'):'aq',('ITIS','ITIS'):'itis',('SKYTEL','STA'):'skytel',('MH','SIR'):'sir'}

def log(x):print(x,flush=True)
def serial(x):
 if isinstance(x,(datetime,pd.Timestamp)):return x.isoformat()
 if isinstance(x,np.generic):return x.item()
 if isinstance(x,Path):return str(x)
 raise TypeError(type(x).__name__)
def save_json(path,obj):
 tmp=path.with_suffix(path.suffix+'.tmp')
 tmp.write_text(json.dumps(obj,indent=2,default=serial,allow_nan=False)+'\n')
 tmp.replace(path)
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def day_block(dt):return pd.Timestamp(dt).date().toordinal()//8

def split_for(dt):
 """Whole fixed 8-day blocks; historical inspected August 7 block always training."""
 block=day_block(dt)
 if block==day_block('2026-08-07'):return 'train'
 fold=int(hashlib.sha256(f'uhai-official-v1:{SEED}:{block}'.encode()).hexdigest()[:8],16)%5
 return {0:'test',1:'validation'}.get(fold,'train')

def plan_sources(inventory):
 landsat=sorted((x for x in inventory if x['mission']=='LANDSAT'),key=lambda x:(x['observed_at'],x['product_id']))
 s2=[x for x in inventory if x['mission']=='SENTINEL_2' and x['resolution_x']==20]
 plan=[]
 for l in landsat:
  candidates=[x for x in s2 if 0<=(l['observed_at']-x['observed_at']).total_seconds()<=259200]
  if not candidates:raise ValueError(f'No S2 candidate: {l["product_id"]}')
  latest=max(x['observed_at'] for x in candidates)
  chosen=[x for x in candidates if x['observed_at']==latest]
  if len(chosen)!=1:raise ValueError(f'Ambiguous latest S2: {l["product_id"]}; resolve before training')
  s=chosen[0]
  plan.append(dict(landsat_id=l['pkid'],landsat_product=l['product_id'],observed_at=l['observed_at'],
    sentinel2_id=s['pkid'],sentinel2_product=s['product_id'],sentinel2_at=s['observed_at'],
    landsat_hash=l['file_sha256'],sentinel2_hash=s['file_sha256'],
    srid=l['srid'],block=day_block(l['observed_at']),split=split_for(l['observed_at'])))
 # 24-hour embargo across train/validation/test. Test has highest priority.
 for row in plan:
  other=[x for x in plan if (x['split']=='test' and row['split']!='test') or
      (x['split']=='validation' and row['split']=='train')]
  if any(abs((row['observed_at']-x['observed_at']).total_seconds())<=86400 for x in other):
   row['split']='embargo'
 return plan

def flatten(rows):
 df=pd.DataFrame(rows)
 if df.empty:return df
 for f in URBAN+SIR+SLSTR:df[f]=np.nan
 for n in ('aq','itis','skytel','sir'):
  df[f'{n}_temperature_id']=pd.array([None]*len(df),dtype='Int64')
 df['slstr_observation_id']=pd.array([None]*len(df),dtype='Int64')
 df['has_urban_weather']=False
 for i,row in enumerate(rows):
  for w in row['meteorology']:
   prefix=NETWORKS[(w['provider'],w['network'])]
   if not 0<=float(w['age'])<=1800:raise ValueError('Future/stale weather')
   if float(w['distance'])>(30000 if prefix=='sir' else 5000):raise ValueError('Weather distance')
   if w['humidity_at'] is not None and w['humidity_at']!=w['temperature_at']:raise ValueError('Humidity time mismatch')
   for v in ('air_temperature','relative_humidity'):
    df.at[i,f'{prefix}_{v}']=w[v] if w[v] is not None else np.nan
   df.at[i,f'{prefix}_temperature_id']=w['temperature_id']
   if prefix!='sir':df.at[i,'has_urban_weather']=True
  s=row['sentinel3']
  if s is not None:
   if not 60<=float(s['age'])<=3600 or float(s['distance'])>1500:raise ValueError('SLSTR time/distance')
   df.at[i,'slstr_surface_temperature']=s['surface_temperature']
   df.at[i,'slstr_observation_id']=s['observation_id']
 df['meteorology']=df['meteorology'].map(lambda x:json.dumps(x,sort_keys=True))
 df['sentinel3']=df['sentinel3'].map(lambda x:json.dumps(x,sort_keys=True) if x is not None else None)
 df['observed_at']=pd.to_datetime(df['observed_at'],utc=True)
 day=df['observed_at'].dt.dayofyear
 df['day_sin']=np.sin(2*np.pi*(day-1)/365.2425)
 df['day_cos']=np.cos(2*np.pi*(day-1)/365.2425)
 df['date']=df['observed_at'].dt.strftime('%Y-%m-%d')
 df['time_block']=df['observed_at'].map(day_block)
 if df[['landsat_extraction_id','cell_size','cell_row','cell_col']].duplicated().any():raise ValueError('Duplicate cell')
 if (df['target_coverage']<.75).any() or (df['sentinel2_coverage']<.8-1e-9).any():raise ValueError('Coverage')
 if not df['sentinel2_age'].between(0,259200).all():raise ValueError('S2 time')
 return df.drop(columns=['geom'],errors='ignore')

def connect():
 load_env(ROOT/'.env')
 return psycopg.connect(host=os.getenv('PGHOST','127.0.0.1'),
  port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')),
  dbname=os.getenv('PGDATABASE','uhai'),user=os.getenv('PGUSER','uhai'),
  password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')),connect_timeout=10,
  row_factory=dict_row)

def extract(out):
 if out.exists():raise ValueError('Output exists; use a new run directory')
 out.mkdir(parents=True);(out/'scenes').mkdir()
 shutil.copy2(__file__,out/'training_source.py')
 manifest=dict(version=VERSION,status='extracting',created_at=datetime.now(timezone.utc),
   config=dict(cell_size=120,seed=SEED,split='fixed 8-day SHA256 blocks; 24-hour embargo',
    inspected_date='2026-08-07 forced training block',s2_selection='latest preceding <=72h, ambiguity fails',
    primary_cohort='at least one urban network; SIR supplementary',
    model='HistGradientBoostingRegressor',max_iter=200,learning_rate=.05,min_samples_leaf=50,
    l2_regularization=1,early_stopping=False,max_leaf_nodes_candidates=[15,31],
    weights='equal total weight per acquisition date',cell_size_status='120 m fixed provisional, not optimized'),
   environment={x:importlib.metadata.version(x) for x in ('numpy','pandas','scikit-learn','psycopg','pyarrow','joblib')},
   python=platform.python_version(),artifacts={})
 with connect() as conn:
  conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
  conn.execute("SET LOCAL TIME ZONE 'UTC'")
  conn.execute("SET LOCAL statement_timeout='120s'")
  conn.execute("SET LOCAL temp_file_limit='512MB'")
  manifest['database']=conn.execute("SELECT current_database() database,version() version,pg_current_snapshot()::text snapshot,transaction_timestamp() snapshot_at,current_setting('transaction_read_only') read_only").fetchone()
  inventory=conn.execute('SELECT pkid,mission,product_id,observed_at,resolution_x,srid,file_sha256,validation_status FROM uhai.model_extraction_v1 ORDER BY observed_at,pkid').fetchall()
  definitions=conn.execute("SELECT pg_get_functiondef('uhai.model_dataset_v1(bigint,bigint,integer,integer,integer)'::regprocedure) definition").fetchone()['definition']
  for view in ('model_extraction_v1','landsat_quality_v1','sentinel2_quality_v1','sentinel3_quality_v1'):
   definitions+='\n-- '+view+'\n'+conn.execute('SELECT pg_get_viewdef(%s::regclass,true) definition',('uhai.'+view,)).fetchone()['definition']
  (out/'dataset_policy.sql').write_text(definitions)
  save_json(out/'source_inventory.json',inventory)
  plan=plan_sources(inventory);save_json(out/'scene_plan.json',plan)
  manifest['plan_counts']=dict(Counter(x['split'] for x in plan));manifest['scenes']=[]
  save_json(out/'manifest.json',manifest)
  for index,row in enumerate(plan):
   start=time.monotonic();log(f'EXTRACT {index+1}/{len(plan)} {row["landsat_product"]} {row["split"]}')
   # Include every planned scene in coverage audit, including embargo scenes.
   with conn.cursor(name=f'scene_{index}') as cursor:
    cursor.execute('SELECT d.*,ST_X(d.geom) x,ST_Y(d.geom) y FROM uhai.model_dataset_v1(%s,%s,120) d',
     (row['landsat_id'],row['sentinel2_id']))
    rows=[]
    while batch:=cursor.fetchmany(10000):rows.extend(batch)
   df=flatten(rows)
   record={**row,'rows':len(df),'seconds':round(time.monotonic()-start,3)}
   if not df.empty:
    df['split']=row['split']
    path=out/'scenes'/f'{row["landsat_id"]}.parquet'
    df.to_parquet(path,index=False,compression='zstd')
    record['urban_rows']=int(df['has_urban_weather'].sum())
    record['path']=str(path.relative_to(out));record['sha256']=digest(path)
   else:record['urban_rows']=0
   manifest['scenes'].append(record);save_json(out/'manifest.json',manifest)
   log(f'  {record["rows"]} quality cells, {record["urban_rows"]} urban, {record["seconds"]} s')
 manifest['status']='extracted';save_json(out/'manifest.json',manifest)
 return manifest

def metrics(y,p):
 return dict(rows=len(y),mae=float(mean_absolute_error(y,p)),rmse=float(np.sqrt(mean_squared_error(y,p))),
  r2=float(r2_score(y,p)) if len(y)>1 else None,bias=float(np.mean(p-np.asarray(y))))

def evaluate(frame,p):
 result=metrics(frame.surface_temperature,p)
 dates=[]
 for date,indices in frame.groupby('date').indices.items():
  dates.append(dict(date=date,**metrics(frame.surface_temperature.iloc[indices],p[indices])))
 result['date_macro_mae']=float(np.mean([x['mae'] for x in dates]))
 result['dates']=dates
 return result

def equal_date_weights(df):
 sizes=df.groupby('date')['date'].transform('size').to_numpy()
 w=1/sizes
 return w/w.mean()

def check_splits(df):
 for left,right in (('train','validation'),('train','test'),('validation','test')):
  a=df[df.split==left];b=df[df.split==right]
  if set(a.time_block)&set(b.time_block):raise ValueError('Shared time blocks')
  if set(a.date)&set(b.date):raise ValueError('Shared date')
  if len(a) and len(b):
   distance=np.min(abs(a.observed_at.drop_duplicates().to_numpy()[:,None]-b.observed_at.drop_duplicates().to_numpy()[None,:]))
   if distance<=pd.Timedelta(days=1):raise ValueError('Temporal embargo violated')
  for col in ['slstr_observation_id']+[f'{n}_temperature_id' for n in ('aq','itis','skytel','sir')]:
   if set(a[col].dropna())&set(b[col].dropna()):raise ValueError(f'Shared source observation {col}')

def bootstrap_dates(frame,pred,reference=None):
 # Resample whole 8-day blocks, not correlated pixels. Equal date weighting.
 work=pd.DataFrame(dict(block=frame.time_block,date=frame.date,error=np.abs(pred-frame.surface_temperature.to_numpy())))
 if reference is not None:work['error']-=np.abs(reference-frame.surface_temperature.to_numpy())
 perdate=work.groupby(['block','date']).error.mean().reset_index()
 blocks=perdate.block.unique();rng=np.random.default_rng(SEED)
 values=[]
 for _ in range(1000):
  selected=rng.choice(blocks,size=len(blocks),replace=True)
  values.append(float(np.mean(np.concatenate([perdate.loc[perdate.block==x,'error'].to_numpy() for x in selected]))))
 return [float(x) for x in np.quantile(values,[.025,.975])]

def train(out):
 manifest=json.loads((out/'manifest.json').read_text())
 if manifest['status']!='extracted':raise ValueError('Requires a complete extraction; never silently skip failed scenes')
 frames=[]
 for s in manifest['scenes']:
  if s['rows']:
   path=out/s['path']
   if digest(path)!=s['sha256']:raise ValueError('Snapshot hash mismatch')
   frames.append(pd.read_parquet(path))
 allrows=pd.concat(frames,ignore_index=True)
 df=allrows[allrows.has_urban_weather & allrows.split.isin(['train','validation','test'])].copy().reset_index(drop=True)
 check_splits(df)
 splits={s:df[df.split==s].reset_index(drop=True) for s in ('train','validation','test')}
 for s,f in splits.items():
  if f.date.nunique()<4 or len(f)<1000:raise ValueError(f'Insufficient {s} dates/cells: {f.date.nunique()}/{len(f)}')
 manifest['status']='training';save_json(out/'manifest.json',manifest)
 summary={s:dict(rows=len(f),dates=f.date.nunique(),blocks=f.time_block.nunique(),
   start=f.observed_at.min(),end=f.observed_at.max(),months=sorted(f.observed_at.dt.strftime('%Y-%m').unique())) for s,f in splits.items()}
 save_json(out/'split_summary.json',summary)
 auditcols=['landsat_extraction_id','cell_size','cell_row','cell_col','date','time_block','split','surface_temperature','x','y']
 df[auditcols].to_parquet(out/'membership.parquet',index=False,compression='zstd')
 trainset=splits['train'];validation=splits['validation'];test=splits['test']
 weights=equal_date_weights(trainset)
 y=trainset.surface_temperature.to_numpy();selection=[]
 def estimator(leaves):return HistGradientBoostingRegressor(max_iter=200,learning_rate=.05,
    max_leaf_nodes=leaves,min_samples_leaf=50,l2_regularization=1,early_stopping=False,random_state=SEED)
 with threadpool_limits(limits=4):
  for leaves in (15,31):
   log(f'DEVELOP primary leaves={leaves}')
   model=estimator(leaves).fit(trainset[FEATURES['urban_primary']],y,sample_weight=weights)
   score=evaluate(validation,model.predict(validation[FEATURES['urban_primary']]))
   selection.append(dict(max_leaf_nodes=leaves,validation=score))
  leaves=min(selection,key=lambda x:(x['validation']['date_macro_mae'],x['max_leaf_nodes']))['max_leaf_nodes']
  save_json(out/'development.json',dict(candidates=selection,selected_max_leaf_nodes=leaves,
    criterion='lowest equal-date validation MAE, ties smaller model; test not consulted'))
  models={};predictions={s:f[auditcols].copy() for s,f in (('validation',validation),('test',test))};scores={}
  for key,features in FEATURES.items():
   log(f'TRAIN {key}, features={len(features)}, leaves={leaves}')
   model=DummyRegressor(strategy='median') if key=='median' else estimator(leaves)
   model.fit(trainset[features],y,sample_weight=weights)
   joblib.dump(dict(version=VERSION,model=model,features=features,role=key,
    target='land surface temperature, Celsius',dataset_policy_sha256=digest(out/'dataset_policy.sql'),
    cell_size=120),out/f'{key}.joblib',compress=3)
   models[key]=model;scores[key]={}
   for split,frame in (('validation',validation),('test',test)):
    pred=model.predict(frame[features]);predictions[split][key]=pred
    scores[key][split]=evaluate(frame,pred)
   log(f'  test date-MAE={scores[key]["test"]["date_macro_mae"]:.3f}, cell-MAE={scores[key]["test"]["mae"]:.3f}')
  for split,frame in predictions.items():frame.to_parquet(out/f'{split}_predictions.parquet',index=False,compression='zstd')
 primary=predictions['test']['urban_primary'].to_numpy();sat=predictions['test']['satellite_only'].to_numpy()
 intervals=dict(primary_date_mae_95=bootstrap_dates(test,primary),
  primary_minus_satellite_date_mae_95=bootstrap_dates(test,primary,sat))
 # Per-date within-scene scores prevent annual seasonality from hiding spatial error.
 report=dict(version=VERSION,primary_model='urban_primary',target='retrospective daytime land surface temperature (Celsius)',
  cohort='at least one available urban weather network, same cohort for all comparisons',
  extracted_rows=len(allrows),urban_eligible_rows=len(df),splits=summary,scores=scores,intervals=intervals,
  selected_max_leaf_nodes=leaves,features=FEATURES,
  limitations=['One observed annual cycle; blocked interleaved dates are not future-year validation.',
   'Same geographic study area across splits; no claim of out-of-area or independent-station generalization.',
   '120 m is provisional and fixed for v1, not optimized or a native thermal resolution.',
   'Latest preceding S2 only; heavily cloudy scenes may eliminate otherwise useful Landsat dates.',
   'Pending/flagged deliveries admitted under explicit policy; resampling and instrument QC not independently certified.',
   'Urban cohort depends on time-varying station availability; no causal meteorological interpretation.',
   'S3 is retrospective; exact sensing time, footprint and real-time availability are not established.',
   'No uncertainty calibration or rural reference; this is neither SUHI nor air temperature.'])
 save_json(out/'report.json',report)
 plot(out,test,predictions['test'],scores)
 card=make_card(report)
 (out/'MODEL_CARD.md').write_text(card)
 (out/'summary.html').write_text('<!doctype html><meta charset="utf-8"><title>UHAI official model v1</title><style>body{font:17px system-ui;max-width:1000px;margin:40px auto;line-height:1.5}pre{white-space:pre-wrap}img{max-width:100%}</style><h1>UHAI official model v1</h1><pre>'+html.escape(card)+'</pre><img src="test_performance.png"><img src="date_errors.png">')
 manifest['status']='complete';manifest['completed_at']=datetime.now(timezone.utc)
 manifest['artifacts']={str(p.relative_to(out)):digest(p) for p in sorted(out.rglob('*')) if p.is_file() and p.name!='manifest.json'}
 save_json(out/'manifest.json',manifest)
 log(f'COMPLETE {out}')
 return report

def plot(out,test,pred,scores):
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,ax=plt.subplots(1,2,figsize=(12,5),layout='constrained')
 hb=ax[0].hexbin(test.surface_temperature,pred.urban_primary,gridsize=70,mincnt=1,bins='log',cmap='viridis')
 lo=min(test.surface_temperature.min(),pred.urban_primary.min());hi=max(test.surface_temperature.max(),pred.urban_primary.max())
 ax[0].plot([lo,hi],[lo,hi],'--',color='black');ax[0].set(xlabel='Observed Landsat LST (°C)',ylabel='Predicted LST (°C)',title='Official v1 — held-out time blocks')
 fig.colorbar(hb,ax=ax[0],label='Cell count (log scale)')
 keys=list(FEATURES);vals=[scores[k]['test']['date_macro_mae'] for k in keys]
 ax[1].barh(keys,vals,color=['#8899aa','#8899aa','#176b5b','#8899aa','#8899aa'])
 ax[1].set(xlabel='Equal-date MAE (°C)',title='Identical urban-weather test cohort',xlim=(0,max(vals)*1.15))
 for i,v in enumerate(vals):ax[1].text(v,i,f' {v:.2f}',va='center')
 fig.savefig(out/'test_performance.png',dpi=160);plt.close(fig)
 dates=scores['urban_primary']['test']['dates'];fig,ax=plt.subplots(figsize=(12,5),layout='constrained')
 ax.bar([x['date'] for x in dates],[x['mae'] for x in dates],color='#176b5b')
 ax.tick_params(axis='x',rotation=60);ax.set(ylabel='Cell MAE within date (°C)',title='Unseen-date error — no random pixel split')
 fig.savefig(out/'date_errors.png',dpi=160);plt.close(fig)

def make_card(r):
 lines=['# UHAI official model v1','',r['target']+'.','',
  'Primary model: urban_primary. Fixed 120 m provisional analysis scale.',
  'Training, validation and test use disjoint fixed 8-day blocks, with a 24-hour embargo.',
  'The previously inspected 7 August 2026 block is forced to training.',
  'Primary role was declared before scores. Models are trained on training data only;',
  'validation chooses between 15 and 31 leaves; test is evaluated after that choice.',
  'All comparisons use exactly the same urban-weather cohort. Missing inputs remain NaN.',
  'Equal date weights are used during fitting; no target, IDs, x/y, quality or source-distance fields are model inputs.','',
  '| Split | Cells | Dates | Time blocks |','|---|---:|---:|---:|']
 for s,v in r['splits'].items():lines.append(f'| {s} | {v["rows"]} | {v["dates"]} | {v["blocks"]} |')
 lines+=['','| Model | Test cell MAE | Test RMSE | Test R² | Equal-date MAE |','|---|---:|---:|---:|---:|']
 for key,v in r['scores'].items():
  m=v['test'];lines.append(f'| {key} | {m["mae"]:.3f} | {m["rmse"]:.3f} | {m["r2"]:.3f} | {m["date_macro_mae"]:.3f} |')
 lines+=['',f'Primary equal-date MAE 95% block bootstrap interval: {r["intervals"]["primary_date_mae_95"]}.',
  f'Urban minus satellite equal-date MAE 95% interval: {r["intervals"]["primary_minus_satellite_date_mae_95"]}.',
  'Intervals are conditional on this limited set of held-out blocks, not guarantees for future years.','',
  '## Limits','']+[f'- {x}' for x in r['limitations']]
 return '\n'.join(lines)+'\n'

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
 p.add_argument('--phase',choices=['all','extract','train'],default='all');args=p.parse_args()
 if args.phase in ('all','extract'):extract(args.output)
 if args.phase in ('all','train'):train(args.output)
if __name__=='__main__':main()
