#!/usr/bin/env python3
"""Database-first single-scene LST pilot. Read-only inputs; reproducible spatial holdout."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import html
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import time

import joblib
import numpy as np
import pandas as pd
import psycopg
from scipy.spatial import cKDTree
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupShuffleSplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from import_sentinel2 import load_env

VERSION='1.0.0'
BANDS=['b03','b04','b08','b11','b12']
S2_FEATURES=BANDS+['ndvi','ndmi','vegetation_fraction']
WEATHER_CONTEXTS={'SIR':('MH','SIR','INSTANT_2M'), 'AQ':('CNR','AQ','INSTANT_4M'),
                  'ITIS':('ITIS','ITIS','INSTANT_UNKNOWN_LEVEL'),
                  'SKYTEL':('SKYTEL','STA','INSTANT_UNKNOWN_LEVEL')}


@dataclass(frozen=True)
class Config:
    scene: str='LC08_L2SP_192030_20260807_02_T1'
    cell_size: int=120
    target_coverage: float=.75
    s2_coverage: float=.8
    landsat_uncertainty: float=3.
    s3_uncertainty: float=3.
    s2_max_age_hours: int=72
    s3_max_age_minutes: int=60
    s3_reference_margin: int=60
    weather_max_age_minutes: int=30
    weather_max_distance: float=50000.
    s3_max_distance: float=1500.
    block_size: int=3000
    separation: float=1000.
    test_fraction: float=.2
    seed: int=42
    trees: int=200
    min_leaf: int=10


def log(message):
    print(message,flush=True)


def serial(value):
    if isinstance(value,(datetime,pd.Timestamp)):return value.isoformat()
    if isinstance(value,Path):return str(value)
    if isinstance(value,np.generic):return value.item()
    raise TypeError(type(value).__name__)


def write_json(path,obj):
    path.write_text(json.dumps(obj,indent=2,default=serial,allow_nan=False),encoding='utf-8')


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def read_frame(conn,query,params=()):
    chunks=[]
    with conn.cursor(name='pilot_read') as cursor:
        cursor.execute(query,params)
        columns=[c.name for c in cursor.description]
        while rows:=cursor.fetchmany(100000):
            chunks.append(pd.DataFrame.from_records(rows,columns=columns))
    return pd.concat(chunks,ignore_index=True) if chunks else pd.DataFrame(columns=columns)


def select_sources(inventory,cfg):
    landsat=[e for e in inventory if e['mission']=='LANDSAT' and e['item_id']==cfg.scene and e['import_status']=='completed']
    if len(landsat)!=1:raise ValueError('Select exactly one completed Landsat extraction; corrected delivery versions must be resolved explicitly')
    target=landsat[0]['observed_at']
    s2=[e for e in inventory if e['mission']=='SENTINEL_2' and e['resolution_x']==20 and
        e['import_status']=='completed' and 0<=(target-e['observed_at']).total_seconds()<=cfg.s2_max_age_hours*3600]
    if not s2:raise ValueError('No preceding Sentinel-2 20 m extraction in the configured window')
    latest=max(e['observed_at'] for e in s2);selected=[e for e in s2 if e['observed_at']==latest]
    if len(selected)!=1:raise ValueError('Multiple latest S2 products; resolve tile/version choice explicitly')
    slstr=[e for e in inventory if e['mission']=='SENTINEL_3' and e['import_status']=='completed' and
           0<=(target-e['observed_at']).total_seconds()<=cfg.s3_max_age_minutes*60]
    if not slstr:raise ValueError('No preceding SLSTR extraction in the configured window')
    # Consecutive granules may jointly cover an overpass. Duplicate positions
    # across granules are checked after filtering, not selected using the target.
    return landsat[0],selected[0],slstr


def snapshot(cfg,out):
    load_env(ROOT/'.env')
    conninfo=dict(host=os.getenv('PGHOST','127.0.0.1'),port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')),
        dbname=os.getenv('PGDATABASE','uhai'),user=os.getenv('PGUSER','uhai'),
        password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')))
    with psycopg.connect(**conninfo,connect_timeout=10) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        conn.execute("SET LOCAL statement_timeout='180s'")
        db=conn.execute("SELECT current_database(),current_setting('server_version'),pg_current_snapshot()::text,transaction_timestamp(),current_setting('transaction_read_only')").fetchone()
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute('''SELECT e.pkid AS extraction_id,e.fk_satellite_grid AS grid_id,e.file_sha256,e.metadata,
                e.import_status,e.validation_status,e.validation_notes,e.expected_rows,e.imported_rows,
                a.pkid AS acquisition_id,a.provider_item_id AS item_id,a.observed_at,p.code AS platform,p.mission,
                g.srid,g.origin_x,g.origin_y,g.resolution_x,g.resolution_y
                FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
                JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform
                LEFT JOIN uhai.satellite_grid g ON g.pkid=e.fk_satellite_grid ORDER BY a.observed_at,e.pkid''')
            inventory=cur.fetchall()
        ls,s2,s3=select_sources(inventory,cfg);target=ls['observed_at']
        if ls['srid']!=32632 or ls['resolution_x']!=30 or ls['resolution_y']!=30:raise ValueError('Expected Landsat EPSG:32632, 30 m grid')
        if s2['srid']!=32632 or s2['resolution_y']!=20:raise ValueError('Expected S2 EPSG:32632, 20 m grid')
        log(f'Reading Landsat extraction {ls["extraction_id"]}, S2 {s2["extraction_id"]}, SLSTR {[e["extraction_id"] for e in s3]}')
        frames={}
        frames['landsat']=read_frame(conn,'''SELECT o.pkid AS observation_id,o.fk_satellite_pixel AS pixel_id,p.row,p.col,
            ST_X(p.geom) AS x,ST_Y(p.geom) AS y,o.surface_temperature,o.uncertainty,o.qa_pixel,
            o.qa_fill,o.qa_dilated_cloud,o.qa_cirrus,o.qa_cloud,o.qa_cloud_shadow,o.qa_snow,o.qa_water
            FROM uhai.landsat_observation o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
            WHERE o.fk_satellite_extraction=%s ORDER BY o.pkid''',(ls['extraction_id'],))
        frames['sentinel2']=read_frame(conn,'''SELECT o.pkid AS observation_id,ST_X(p.geom) AS x,ST_Y(p.geom) AS y,
            o.b03,o.b04,o.b08,o.b11,o.b12,o.b03_valid,o.b04_valid,o.b08_valid,o.b11_valid,o.b12_valid,o.scl,o.qa_clear,o.ndvi AS provider_ndvi
            FROM uhai.sentinel2_observation o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
            WHERE o.fk_satellite_extraction=%s ORDER BY o.pkid''',(s2['extraction_id'],))
        frames['sentinel3']=read_frame(conn,'''SELECT o.pkid AS observation_id,o.fk_satellite_extraction AS extraction_id,
            o.row,o.col,o.row_reference_at,ST_X(ST_Transform(o.geom,32632)) AS x,ST_Y(ST_Transform(o.geom,32632)) AS y,
            o.surface_temperature,o.uncertainty,o.confidence_in,o.flag_land,o.flag_ocean,o.flag_inland_water,
            o.flag_unfilled,o.flag_cosmetic,o.flag_duplicate,o.flag_day,o.flag_twilight,o.flag_snow,o.flag_summary_cloud,o.flag_summary_pointing
            FROM uhai.sentinel3_observation o WHERE o.fk_satellite_extraction=ANY(%s) ORDER BY o.pkid''',([e['extraction_id'] for e in s3],))
        frames['meteo']=read_frame(conn,'''SELECT DISTINCT ON (o.fk_meteo_station,o.fk_meteo_variable,o.fk_meteo_context)
            o.pkid AS observation_id,o.fk_meteo_station AS station_id,o.observed_at,o.value,s.code AS station_code,
            ST_X(ST_Transform(s.geom,32632)) AS x,ST_Y(ST_Transform(s.geom,32632)) AS y,
            src.code AS source,n.code AS network,v.code AS variable,v.unit,c.code AS context,c.level_height,c.processing
            FROM uhai.meteo_observation o JOIN uhai.meteo_station s ON s.pkid=o.fk_meteo_station
            JOIN uhai.meteo_network n ON n.pkid=s.fk_meteo_network JOIN uhai.meteo_source src ON src.pkid=n.fk_meteo_source
            JOIN uhai.meteo_variable v ON v.pkid=o.fk_meteo_variable JOIN uhai.meteo_context c ON c.pkid=o.fk_meteo_context
            WHERE v.code IN ('AIR_TEMP','REL_HUMIDITY') AND o.observed_at BETWEEN %s AND %s
            AND ST_DWithin(s.geom::geography,ST_SetSRID(ST_MakePoint(11.88068,43.46276),4326)::geography,50000)
            ORDER BY o.fk_meteo_station,o.fk_meteo_variable,o.fk_meteo_context,o.observed_at DESC,o.pkid DESC''',
            (target-timedelta(minutes=cfg.weather_max_age_minutes),target))
        for key,expected in [('landsat',ls['expected_rows']),('sentinel2',s2['expected_rows']),('sentinel3',sum(e['expected_rows'] for e in s3))]:
            if len(frames[key])!=expected:raise ValueError(f'{key}: persisted input row count mismatch')
        provenance=dict(database=dict(database=db[0],server_version=db[1],snapshot=db[2],captured_at=db[3],read_only=db[4]),
            inventory=inventory,selected=dict(landsat=ls,sentinel2=s2,sentinel3=s3),
            selection_policy='Completed deliveries selected explicitly; pending/flagged retained in this authorized pilot only; database acceptance states unchanged.',
            s2_provider_clarification='Provider confirmed 20 m overviews can be used; effective interpolation kernel is unknown. 20 m NDVI is computed after reflectance resampling.')
        out.mkdir();inputs=out/'inputs';inputs.mkdir()
        for key,frame in frames.items():frame.to_parquet(inputs/(key+'.parquet'),index=False,compression='zstd')
        write_json(inputs/'provenance.json',provenance)
        return frames,provenance


def aggregate_target(raw,grid,cfg):
    if cfg.cell_size%30:raise ValueError('Target cell size must be a multiple of 30 m')
    factor=cfg.cell_size//30
    data=raw.copy();data['cell_row']=data.row//factor;data['cell_col']=data.col//factor
    qa=data[['qa_fill','qa_dilated_cloud','qa_cirrus','qa_cloud','qa_cloud_shadow','qa_snow','qa_water']].eq(0).all(axis=1)
    data['target_valid']=qa & data.surface_temperature.notna() & data.uncertainty.notna() & data.uncertainty.le(cfg.landsat_uncertainty)
    result=data.groupby(['cell_row','cell_col']).agg(delivered_pixels=('observation_id','size')).reset_index()
    valid=data[data.target_valid].groupby(['cell_row','cell_col']).agg(target=('surface_temperature','mean'),
        valid_pixels=('observation_id','size'),target_uncertainty_max=('uncertainty','max')).reset_index()
    result=result.merge(valid,on=['cell_row','cell_col'],how='left')
    result['valid_pixels']=result.valid_pixels.fillna(0).astype(int)
    result['target_coverage']=result.valid_pixels/(factor*factor)
    result['target_eligible']=result.target_coverage.ge(cfg.target_coverage)
    result['x']=grid['origin_x']+(result.cell_col+.5)*cfg.cell_size
    result['y']=grid['origin_y']-(result.cell_row+.5)*cfg.cell_size
    result['cell_id']=result.cell_row.astype(str)+'_'+result.cell_col.astype(str)
    return result,data[['observation_id','pixel_id','cell_row','cell_col','target_valid']]


def aggregate_s2(raw,target,grid,cfg):
    """Exact axis-aligned overlap areas, not nearest/centre-only resampling."""
    valid=raw.qa_clear.eq(True)&raw.scl.isin([4,5])
    for b in BANDS:valid &= raw[b+'_valid'].eq(True)&raw[b].notna()
    data=raw[valid]
    rmin=int(target.cell_row.min());cmin=int(target.cell_col.min())
    height=int(target.cell_row.max())-rmin+1;width=int(target.cell_col.max())-cmin+1
    size=height*width;area=np.zeros(size);sums={b:np.zeros(size) for b in BANDS+['vegetation_fraction']}
    x=data.x.to_numpy();y=data.y.to_numpy();res=cfg.cell_size;ox=grid['origin_x'];oy=grid['origin_y']
    c0=np.floor((x-10-ox)/res).astype(int);c1=np.floor((x+10-ox-1e-7)/res).astype(int)
    r0=np.floor((oy-y-10)/res).astype(int);r1=np.floor((oy-y+10-1e-7)/res).astype(int)
    for dr in [0,1]:
        for dc in [0,1]:
            r=r0+dr;c=c0+dc
            good=(r<=r1)&(c<=c1)&(r>=rmin)&(r<rmin+height)&(c>=cmin)&(c<cmin+width)
            left=ox+c*res;top=oy-r*res
            weight=np.maximum(0,np.minimum(x+10,left+res)-np.maximum(x-10,left))*np.maximum(0,np.minimum(y+10,top)-np.maximum(y-10,top-res))
            key=(r[good]-rmin)*width+c[good]-cmin
            area+=np.bincount(key,weights=weight[good],minlength=size)
            for b in sums:
                vals=data[b].to_numpy() if b in BANDS else data.scl.eq(4).to_numpy(dtype=float)
                sums[b]+=np.bincount(key,weights=weight[good]*vals[good],minlength=size)
    key=(target.cell_row.to_numpy()-rmin)*width+target.cell_col.to_numpy()-cmin
    result=target.copy();result['s2_coverage']=area[key]/(res*res)
    if result.s2_coverage.max()>1.000001:raise ValueError('S2 overlap double counted')
    for b in sums:result[b]=np.divide(sums[b][key],area[key],out=np.full(len(key),np.nan),where=area[key]>0)
    result['ndvi']=(result.b08-result.b04)/(result.b08+result.b04)
    result['ndmi']=(result.b08-result.b11)/(result.b08+result.b11)
    return result,dict(input_rows=len(raw),valid_land_pixels=len(data),aggregation='Exact overlap-weighted band means; indices recomputed from aggregated reflectances')


def nearest_join(target,sources,columns,prefix,max_distance):
    result=target.copy()
    if sources.empty:raise ValueError(f'No eligible {prefix} observations')
    sources=sources.sort_values('observation_id').reset_index(drop=True)
    distances,indices=cKDTree(sources[['x','y']].to_numpy()).query(result[['x','y']].to_numpy(),k=1)
    chosen=sources.iloc[indices].reset_index(drop=True);good=distances<=max_distance
    result[prefix+'_distance']=distances
    for column in columns:
        values=chosen[column].to_numpy()
        if pd.api.types.is_numeric_dtype(chosen[column].dtype):
            values=values.astype(float);values[~good]=np.nan
        else:
            values=values.astype(object);values[~good]=None
        result[prefix+'_'+column]=values
    return result


def attach_s3(target,raw,cutoff,cfg):
    data=raw.copy();data['row_reference_at']=pd.to_datetime(data.row_reference_at,utc=True)
    data['age']=(pd.Timestamp(cutoff)-data.row_reference_at).dt.total_seconds()
    valid=data.flag_land.eq(True)&data.flag_day.eq(True)&data.uncertainty.le(cfg.s3_uncertainty)&data.surface_temperature.notna()
    for flag in ['flag_ocean','flag_inland_water','flag_unfilled','flag_cosmetic','flag_duplicate','flag_twilight','flag_snow','flag_summary_cloud','flag_summary_pointing']:
        valid &= data[flag].eq(False)
    valid &= data.age.between(cfg.s3_reference_margin,cfg.s3_max_age_minutes*60)
    chosen=data[valid].sort_values('observation_id')
    # Same coordinate/time duplicated across granules represents one source support.
    chosen=chosen.drop_duplicates(['x','y','row_reference_at'],keep='first')
    result=nearest_join(target,chosen,['surface_temperature','uncertainty','observation_id','extraction_id','age','row_reference_at'],'s3',cfg.s3_max_distance)
    return result,dict(input_rows=len(raw),eligible_unique_sources=len(chosen),max_distance=cfg.s3_max_distance,
        interpretation='Nearest valid native field-of-view centre; nominal 1 km is not a square footprint. Cosmetic/duplicate/cloud/unfilled observations excluded. A 60-second row-reference guard is approximate, not exact pixel timing.')


def attach_weather(target,raw,cutoff,cfg):
    result=target.copy();audit={}
    for label,(source,network,context) in WEATHER_CONTEXTS.items():
        data=raw[(raw.source==source)&(raw.network==network)&(raw.context==context)].copy()
        if data.empty:
            if label=='SIR':raise ValueError('No SIR 2 m observations')
            audit[label]={'paired_stations':0};continue
        data['observed_at']=pd.to_datetime(data.observed_at,utc=True)
        data['age']=(pd.Timestamp(cutoff)-data.observed_at).dt.total_seconds()
        if not data.age.between(0,cfg.weather_max_age_minutes*60).all():raise ValueError('Future or stale meteorological measurement')
        if not data.processing.eq('instant').all():raise ValueError('Incompatible meteorological processing')
        for variable,unit in [('AIR_TEMP','°C'),('REL_HUMIDITY','%')]:
            if not data[data.variable==variable].unit.eq(unit).all():raise ValueError('Meteo unit mismatch')
        temp=data[data.variable=='AIR_TEMP'][['station_id','x','y','value','observation_id','age']].rename(columns={
            'value':'air_temperature','observation_id':'temperature_observation_id','age':'temperature_age'})
        humidity=data[data.variable=='REL_HUMIDITY'][['station_id','value','observation_id','age']].rename(columns={
            'value':'relative_humidity','observation_id':'humidity_observation_id','age':'humidity_age'})
        paired=temp.merge(humidity,on='station_id',validate='one_to_one');paired['observation_id']=paired.temperature_observation_id
        if paired.empty:
            if label=='SIR':raise ValueError('No paired SIR temperature/humidity stations')
            audit[label]={'paired_stations':0};continue
        result=nearest_join(result,paired,['air_temperature','relative_humidity','station_id','temperature_observation_id',
            'humidity_observation_id','temperature_age','humidity_age'],label.lower(),cfg.weather_max_distance)
        audit[label]=dict(paired_stations=len(paired),source=source,network=network,context=context,
            station_ids=paired.station_id.tolist(),max_distance=cfg.weather_max_distance)
    return result,audit


def spatial_split(data,cfg):
    eligible=data.eligible.to_numpy();indices=np.flatnonzero(eligible)
    if len(indices)<1000:raise ValueError('Too few complete target cells')
    coords=data.loc[eligible,['x','y']].to_numpy()
    block=np.floor(coords/cfg.block_size).astype(int)
    groups=np.array([f'{x}_{y}' for x,y in block])
    if len(np.unique(groups))<10:raise ValueError('Too few spatial blocks')
    train,test=next(GroupShuffleSplit(n_splits=1,test_size=cfg.test_fraction,random_state=cfg.seed).split(coords,groups=groups))
    distances=cKDTree(coords[test]).query(coords[train],k=1)[0]
    test_source=set(data.iloc[indices[test]].s3_observation_id)
    shared=data.iloc[indices[train]].s3_observation_id.isin(test_source).to_numpy()
    keep=(distances>=cfg.separation)&~shared
    result=data.copy();result['split']='excluded';result.loc[eligible,'split']='buffer'
    result.loc[indices[test],'split']='validation';result.loc[indices[train[keep]],'split']='train'
    result['block_id']=np.floor(result.x/cfg.block_size).astype(int).astype(str)+'_'+np.floor(result.y/cfg.block_size).astype(int).astype(str)
    if keep.sum()<500 or len(test)<200:raise ValueError('Insufficient cells after spatial separation')
    training=result[result.split=='train'];validation=result[result.split=='validation']
    minimum=float(cKDTree(validation[['x','y']]).query(training[['x','y']],k=1)[0].min())
    if minimum<cfg.separation or set(training.block_id)&set(validation.block_id) or set(training.s3_observation_id)&set(validation.s3_observation_id):
        raise ValueError('Spatial split leakage')
    return result,dict(block_size=cfg.block_size,separation=cfg.separation,min_train_validation_distance=minimum,
        shared_s3_sources=0,train_blocks=training.block_id.nunique(),validation_blocks=validation.block_id.nunique(),
        candidate_train=len(train),buffer_removed=int((~keep).sum()),counts=result.split.value_counts().to_dict())


def metrics(observed,predicted):
    return dict(mae=float(mean_absolute_error(observed,predicted)),rmse=float(np.sqrt(mean_squared_error(observed,predicted))),
                r2=float(r2_score(observed,predicted)),bias=float(np.mean(predicted-observed)))


def train_models(data,cfg,out):
    train=data[data.split=='train'];test=data[data.split=='validation']
    meteo=['sir_air_temperature','sir_relative_humidity']
    designs={'median':[], 'slstr_linear':['s3_surface_temperature'], 'rf_s2':S2_FEATURES,
             'rf_s2_sir':S2_FEATURES+meteo,'rf_full':S2_FEATURES+meteo+['s3_surface_temperature']}
    predictions=test[['cell_id','cell_row','cell_col','x','y','target','s3_observation_id','block_id']].copy()
    results={};importance={}
    for label,features in designs.items():
        log('Training '+label)
        xtrain=train[features].to_numpy() if features else np.zeros((len(train),1))
        xtest=test[features].to_numpy() if features else np.zeros((len(test),1))
        if label=='median':model=DummyRegressor(strategy='median')
        elif label=='slstr_linear':model=LinearRegression()
        else:model=RandomForestRegressor(n_estimators=cfg.trees,min_samples_leaf=cfg.min_leaf,
            max_depth=20,max_features=1.,random_state=cfg.seed,n_jobs=4)
        model.fit(xtrain,train.target.to_numpy());pred=model.predict(xtest)
        results[label]=dict(features=features,validation=metrics(test.target.to_numpy(),pred),training=metrics(train.target.to_numpy(),model.predict(xtrain)))
        predictions[label]=pred
        if label.startswith('rf_'):importance[label]=dict(zip(features,map(float,model.feature_importances_)))
        if label=='rf_full':
            joblib.dump(dict(model=model,features=features,configuration=asdict(cfg),target_unit='degrees Celsius',version=VERSION),out/'model.joblib')
    # Frozen-model validation metrics; bootstrap whole held-out blocks, not pixels.
    rng=np.random.default_rng(cfg.seed);blocks=test.block_id.unique();samples=[]
    for _ in range(500):
        weights=Counter(rng.choice(blocks,size=len(blocks),replace=True))
        w=test.block_id.map(weights).fillna(0).to_numpy(dtype=float)
        samples.append(np.average(np.abs(predictions.rf_full-test.target),weights=w))
    results['rf_full']['validation']['mae_block_bootstrap_95']=[float(v) for v in np.quantile(samples,[.025,.975])]
    predictions['error']=predictions.rf_full-predictions.target
    return results,predictions,importance


def figures(data,pred,results,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size':10,'figure.dpi':150})
    fig,ax=plt.subplots(figsize=(6,5));limits=[min(pred.target.min(),pred.rf_full.min()),max(pred.target.max(),pred.rf_full.max())]
    ax.hexbin(pred.target,pred.rf_full,gridsize=55,mincnt=1,cmap='viridis');ax.plot(limits,limits,'k--',lw=1)
    ax.set(xlabel='Observed Landsat LST (°C)',ylabel='Predicted LST (°C)',title='Spatial validation — full model');fig.tight_layout();fig.savefig(out/'observed_predicted.png');plt.close(fig)
    fig,ax=plt.subplots(figsize=(7,4));labels=list(results);ax.barh(labels,[results[k]['validation']['mae'] for k in labels],color=['#a9b7c6']*4+['#137d72'])
    ax.set(xlabel='Validation MAE (°C); lower is better',title='Same held-out cells for every model');fig.tight_layout();fig.savefig(out/'model_comparison.png');plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(14,4),layout='constrained')
    for label,color in [('excluded','#d4d4d4'),('buffer','#f3c677'),('train','#18857a'),('validation','#7156a5')]:
        selected=data[data.split==label];axes[0].scatter(selected.x/1000,selected.y/1000,s=2,c=color,label=label,rasterized=True)
    axes[0].legend(markerscale=4,fontsize=7);axes[0].set_title('Spatial split (1 km separation)')
    low,high=np.quantile(pred.target,[.02,.98])
    for ax,field,title in [(axes[1],'target','Observed LST — validation cells'),(axes[2],'rf_full','Predicted LST — validation cells')]:
        points=ax.scatter(pred.x/1000,pred.y/1000,c=pred[field],s=5,vmin=low,vmax=high,cmap='inferno',rasterized=True)
        ax.set_title(title);fig.colorbar(points,ax=ax,label='°C',shrink=.8)
    for ax in axes:ax.set_aspect('equal');ax.set_xlabel('Easting (km), EPSG:32632');ax.set_ylabel('Northing (km)')
    fig.savefig(out/'spatial_validation.png');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4),layout='constrained');axes[0].hist(pred.error,bins=50,color='#18857a');axes[0].axvline(0,color='black',lw=1)
    axes[0].set(xlabel='Predicted − observed LST (°C)',ylabel='Validation cells',title='Held-out errors')
    bound=float(np.quantile(np.abs(pred.error),.98));points=axes[1].scatter(pred.x/1000,pred.y/1000,c=pred.error,cmap='RdBu_r',vmin=-bound,vmax=bound,s=5)
    axes[1].set_aspect('equal');axes[1].set_title('Validation error map');fig.colorbar(points,ax=axes[1],label='°C');fig.savefig(out/'validation_errors.png');plt.close(fig)


def report_html(report,out):
    rows=''.join(f'<tr><td>{label}</td><td>{r["validation"]["mae"]:.3f}</td><td>{r["validation"]["rmse"]:.3f}</td><td>{r["validation"]["r2"]:.3f}</td><td>{r["validation"]["bias"]:.3f}</td></tr>' for label,r in report['models'].items())
    selected=report['provenance']['selected'];counts=report['split']['counts']
    content=f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>UHAI — database pilot</title>
<style>body{{font:16px/1.6 system-ui;color:#20333a;background:#f5f7f7;margin:0}}main{{max-width:1100px;margin:auto;padding:40px}}h1,h2{{line-height:1.2}}section{{background:white;padding:24px;border-radius:12px;margin:20px 0}}table{{border-collapse:collapse;width:100%}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #ddd}}img{{max-width:100%;height:auto}}.note{{border-left:5px solid #c48c35;padding-left:16px}}code{{overflow-wrap:anywhere}}</style>
<main><p>UHAI · FIRST DATABASE-BASED PILOT</p><h1>Predicting the spatial pattern of surface temperature</h1>
<p>Observed scene: {selected['landsat']['observed_at'].isoformat()} · Arezzo · 120 m analysis cells</p>
<section><h2>What this milestone establishes</h2><p>Normalized Landsat, Sentinel-2, SLSTR and meteorological observations were joined from a read-only database snapshot. A frozen Random Forest was evaluated on spatially held-out areas.</p>
<p>Training: {counts.get('train',0):,} cells · validation: {counts.get('validation',0):,} · buffer: {counts.get('buffer',0):,}.</p>
<p class="note">This is a one-scene retrospective spatial reconstruction using earlier observations. It is not a future-day forecast, an air-temperature model, or a verified urban heat-island estimate. No rural baseline is invented.</p></section>
<section><h2>Held-out performance</h2><table><tr><th>Model</th><th>MAE °C</th><th>RMSE °C</th><th>R²</th><th>Bias °C</th></tr>{rows}</table>
<p>All models use the same training and validation cells. Hyperparameters were fixed in advance; no tuning on this holdout. The SLSTR linear baseline is calibrated only on training data.</p>
<img src="model_comparison.png" alt="Model comparison"></section>
<section><h2>Spatial validation</h2><img src="spatial_validation.png" alt="Spatial split and held-out maps"><p>3 km blocks, at least 1 km between training and validation centres, and no shared SLSTR source observations. This reduces spatial dependence; unknown SLSTR footprints prevent a guarantee of independent physical support.</p></section>
<section><h2>Prediction diagnostics</h2><img src="observed_predicted.png" alt="Observed versus predicted"><img src="validation_errors.png" alt="Validation errors"></section>
<section><h2>Data and timing</h2><p>Sentinel-2: <code>{html.escape(selected['sentinel2']['item_id'])}</code>. Its bands are aggregated by exact overlap area, with indices computed afterward. SLSTR uses native centres, with cosmetic, duplicate, cloudy and unfilled pixels excluded. Only preceding observations are selected.</p>
<p>Meteorological predictors use paired SIR instantaneous temperature/humidity at 2 m, at most 30 minutes before overpass. Other networks and sensor contexts are retained separately for audit. No interpolation or mixed-height pooling is performed.</p>
<p>The supplied SLSTR NTC product was processed after the scene date. Earlier sensing time does not mean the product was available in real time; this is a retrospective reconstruction.</p></section>
<section><h2>Limits and next acquisition</h2><ul><li>One Landsat scene: no temporal validation.</li><li>120 m cells reduce oversampling but do not recover independent 100 m thermal measurements.</li><li>QA_RADSAT, exact SLSTR footprints and pixel sensing times are absent.</li><li>Pending/flagged source statuses were recorded as a pilot-specific override; no database acceptance states were changed.</li><li>Training-derived weather fields are not learned here; repeated station values do not add independent weather events.</li></ul>
<p>Request more dates spanning November 2025 onward, preserve quality/uncertainty and source metadata, then hold out entire acquisition dates and seasons. The current result supports continuing data collection, not an operational accuracy claim.</p></section>
<p>Detailed configuration, provenance, metrics and artifact hashes: <a href="report.json">report.json</a>. Complete dataset: <a href="dataset.parquet">dataset.parquet</a>. Validation predictions: <a href="validation_predictions.parquet">validation_predictions.parquet</a>.</p></main></html>'''
    (out/'summary.html').write_text(content,encoding='utf-8')


def run(cfg,out):
    if out.exists():raise ValueError('Output directory already exists; preserve completed runs')
    start=time.monotonic();frames,provenance=snapshot(cfg,out)
    selected=provenance['selected'];grid=selected['landsat'];cutoff=grid['observed_at']
    log('Aggregating target and predictors')
    dataset,membership=aggregate_target(frames['landsat'],grid,cfg)
    dataset,s2_audit=aggregate_s2(frames['sentinel2'],dataset,grid,cfg)
    dataset,s3_audit=attach_s3(dataset,frames['sentinel3'],cutoff,cfg)
    dataset,weather_audit=attach_weather(dataset,frames['meteo'],cutoff,cfg)
    dataset['landsat_extraction_id']=grid['extraction_id'];dataset['s2_extraction_id']=selected['sentinel2']['extraction_id']
    dataset['observed_at']=cutoff;dataset['s2_age']=(cutoff-selected['sentinel2']['observed_at']).total_seconds()
    required=S2_FEATURES+['sir_air_temperature','sir_relative_humidity','s3_surface_temperature']
    dataset['eligible']=dataset.target_eligible & dataset.s2_coverage.ge(cfg.s2_coverage) & np.isfinite(dataset[required].to_numpy(dtype=float)).all(axis=1)
    dataset['exclusion_reason']=[
        ';'.join(reason for reason,bad in [('landsat_quality_or_coverage',not a),('sentinel2_coverage',b<cfg.s2_coverage),
            ('missing_model_predictor',not c)] if bad)
        for a,b,c in zip(dataset.target_eligible,dataset.s2_coverage,np.isfinite(dataset[required].to_numpy(dtype=float)).all(axis=1))]
    dataset,split=spatial_split(dataset,cfg)
    membership.to_parquet(out/'target_membership.parquet',index=False,compression='zstd')
    dataset.to_parquet(out/'dataset.parquet',index=False,compression='zstd')
    schema=dict(target=dict(column='target',unit='degrees Celsius',meaning='Mean QA-filtered Landsat LST within a 120 m cell'),
        coordinates=dict(crs='EPSG:32632',unit='metre',role='Spatial join and validation only, excluded from model inputs'),
        bands=dict(columns=BANDS,unit='dimensionless BOA reflectance',aggregation='Exact 20 m/120 m rectangle overlap area weighting'),
        indices=dict(columns=['ndvi','ndmi','vegetation_fraction'],unit='dimensionless'),
        weather=dict(temperature_unit='degrees Celsius',humidity_unit='percent',age_unit='seconds before cutoff',distance_unit='metre',
            model_context='SIR instantaneous height_above_ground 2 m',other_networks='Audit columns only; different sensor contexts remain separate'),
        slstr=dict(temperature_unit='degrees Celsius',uncertainty_unit='kelvin',age_unit='seconds before cutoff',distance_unit='metre',
            support='Nearest eligible native swath centre; no square footprint assumed'),
        provenance='Observation/extraction/station identifiers are uhai database keys, retained for traceability and excluded from model features',
        split='train, validation, buffer or excluded; buffer is not used for fitting or scoring',
        rows='All target cells remain; eligible identifies the common complete-case ablation cohort',
        columns=[dict(column=k,dtype=str(v)) for k,v in dataset.dtypes.items()])
    write_json(out/'dataset_schema.json',schema)
    (out/'pipeline_source.py').write_text(Path(__file__).read_text(),encoding='utf-8')
    results,predictions,importance=train_models(dataset,cfg,out)
    predictions.to_parquet(out/'validation_predictions.parquet',index=False,compression='zstd')
    figures(dataset,predictions,results,out)
    audit=dict(landsat_raw=len(frames['landsat']),target_cells=len(dataset),target_quality_cells=int(dataset.target_eligible.sum()),
        s2_coverage_cells=int(dataset.s2_coverage.ge(cfg.s2_coverage).sum()),complete_cells=int(dataset.eligible.sum()),
        sentinel2=s2_audit,sentinel3=s3_audit,weather=weather_audit)
    versions={k:importlib.metadata.version(k) for k in ['numpy','pandas','scipy','scikit-learn','pyarrow','matplotlib','psycopg','joblib']}
    report=dict(status='completed',version=VERSION,configuration=asdict(cfg),target='Landsat LST in degrees Celsius',
        provenance=provenance,audit=audit,split=split,models=results,training_impurity_importance=importance,
        software=dict(python=platform.python_version(),packages=versions),elapsed_seconds=time.monotonic()-start,
        script_sha256=sha(Path(__file__)),limitations=['Single scene; spatial validation only','No rural reference; no SUHI claim',
        'No QA_RADSAT or exact SLSTR support geometry','Delivered SLSTR NTC product processed after observation date; no real-time product availability is claimed'])
    report_html(report,out)
    report['artifacts']={str(p.relative_to(out)):dict(sha256=sha(p),bytes=p.stat().st_size) for p in sorted(out.rglob('*')) if p.is_file()}
    write_json(out/'report.json',report)
    log(json.dumps(dict(output=str(out),split=split,models=results),default=serial))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--scene',default=Config.scene)
    args=parser.parse_args()
    run(Config(scene=args.scene),args.output.resolve())


if __name__=='__main__':main()
