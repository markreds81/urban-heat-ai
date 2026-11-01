#!/usr/bin/env python3
"""Exploratory urban-network ablation on the frozen database pilot cohort."""
from __future__ import annotations

import argparse
from collections import Counter
import html
import json
from pathlib import Path
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from db_pilot import Config, S2_FEATURES, metrics, serial, sha, write_json
from verify_run import verify

NETWORKS=('aq','itis','skytel')
LABELS={
    'satellites':'Satellites only',
    'satellites_sir':'Satellites + SIR',
    'satellites_urban':'Satellites + urban networks',
    'satellites_urban_sir':'Satellites + urban networks + SIR',
    'coverage_control':'Satellites + urban coverage masks (control)',
}


def add_local_weather(data,radius=5000.,max_age=1800.):
    """Preserve original columns; local values are missing outside explicit support."""
    result=data.copy();audit={}
    for net in NETWORKS:
        values=[net+'_air_temperature',net+'_relative_humidity']
        ages=[net+'_temperature_age',net+'_humidity_age']
        required=values+ages+[net+'_distance',net+'_station_id']
        if not set(required)<=set(data):raise ValueError(f'{net}: required frozen audit columns missing')
        age_ok=data[ages].ge(0).all(axis=1)&data[ages].le(max_age).all(axis=1)
        available=np.isfinite(data[required].to_numpy(dtype=float)).all(axis=1)&age_ok&data[net+'_distance'].le(radius)
        result[net+'_local_available']=available
        for variable in ('air_temperature','relative_humidity'):
            result[net+'_local_'+variable]=data[net+'_'+variable].where(available,np.nan)
        audit[net]=dict(radius=radius,contexts=dict(aq='INSTANT_4M',itis='INSTANT_UNKNOWN_LEVEL',skytel='INSTANT_UNKNOWN_LEVEL')[net],
            coverage={s:dict(cells=int((available & data.split.eq(s)).sum()),
                stations=int(data.loc[available & data.split.eq(s),net+'_station_id'].nunique()),
                distinct_temperature_values=int(data.loc[available & data.split.eq(s),net+'_air_temperature'].nunique()),
                distinct_humidity_values=int(data.loc[available & data.split.eq(s),net+'_relative_humidity'].nunique()))
                for s in ['train','validation','buffer','excluded']})
    result['urban_proximity']=result[[n+'_local_available' for n in NETWORKS]].any(axis=1)
    return result,audit


def feature_sets():
    satellites=S2_FEATURES+['s3_surface_temperature']
    sir=['sir_air_temperature','sir_relative_humidity']
    urban=[n+'_local_'+v for n in NETWORKS for v in ['air_temperature','relative_humidity']]
    return {'satellites':satellites,'satellites_sir':S2_FEATURES+sir+['s3_surface_temperature'],
            'satellites_urban':satellites+urban,'satellites_urban_sir':satellites+urban+sir,
            'coverage_control':satellites+[n+'_local_available' for n in NETWORKS]}


def assert_same_cells(old,new):
    # Parquet drops the original DataFrame index; membership is the ordered ID,
    # not pandas' incidental row labels.
    if not np.array_equal(old.cell_id.to_numpy(),new.cell_id.to_numpy()):
        raise ValueError('Validation membership changed')


def score_regions(data,prediction):
    scopes={'all_cells':np.ones(len(data),dtype=bool),'urban_proximity':data.urban_proximity.to_numpy(),
            'outside_urban_proximity':~data.urban_proximity.to_numpy()}
    scopes.update({n+'_proximity':data[n+'_local_available'].to_numpy() for n in NETWORKS})
    return {scope:dict(cells=int(mask.sum()),**metrics(data.target.to_numpy()[mask],prediction[mask]))
            for scope,mask in scopes.items() if mask.sum()>=2}


def bootstrap_differences(validation,predictions,seed):
    """Paired whole-block MAE differences; negative means the second model improves."""
    comparisons=[('satellites','satellites_urban'),('satellites_sir','satellites_urban'),
                 ('satellites_urban','satellites_urban_sir'),('coverage_control','satellites_urban')]
    blocks=validation.block_id.unique();rng=np.random.default_rng(seed);draws={a+' -> '+b:[] for a,b in comparisons}
    errors={k:np.abs(v-validation.target.to_numpy()) for k,v in predictions.items()}
    for _ in range(500):
        weights=Counter(rng.choice(blocks,len(blocks),replace=True))
        w=validation.block_id.map(weights).fillna(0).to_numpy(dtype=float)
        for a,b in comparisons:draws[a+' -> '+b].append(float(np.average(errors[b]-errors[a],weights=w)))
    return {k:dict(mae_difference_95=[float(x) for x in np.quantile(v,[.025,.975])],
        interpretation='Paired block-bootstrap interval on an already inspected spatial holdout; exploratory, not a temporal/generalization test') for k,v in draws.items()}


def render(data,predictions,results,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size':10,'figure.dpi':150})
    keys=list(results)
    fig,axes=plt.subplots(1,2,figsize=(13,4),layout='constrained')
    for ax,scope,title in [(axes[0],'all_cells','All held-out cells'),(axes[1],'urban_proximity','Within 5 km of an urban network')]:
        ax.barh([LABELS[k] for k in keys],[results[k]['validation'][scope]['mae'] for k in keys],
            color=['#a3b2be','#a3b2be','#137e73','#6a55a1','#c6a15a'])
        ax.invert_yaxis();ax.set_title(title);ax.set_xlabel('MAE (°C); lower is better')
    fig.savefig(out/'network_comparison.png');plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(13,4),layout='constrained')
    for ax,net in zip(axes,NETWORKS):
        ax.scatter(data.x/1000,data.y/1000,c=data[net+'_local_available'].astype(int),cmap='Greens',s=2,vmin=0,vmax=1)
        ax.set(title=net.upper()+' — local availability',xlabel='Easting (km), EPSG:32632',ylabel='Northing (km)');ax.set_aspect('equal')
    fig.savefig(out/'urban_network_coverage.png');plt.close(fig)


def write_html(report,out):
    tables=''
    for scope,title in [('all_cells','All frozen validation cells'),('urban_proximity','Urban-network proximity zone')]:
        rows=''.join(f'<tr><td>{LABELS[k]}</td><td>{r["validation"][scope]["cells"]}</td><td>{r["validation"][scope]["mae"]:.3f}</td><td>{r["validation"][scope]["rmse"]:.3f}</td><td>{r["validation"][scope]["r2"]:.3f}</td></tr>' for k,r in report['models'].items())
        tables+=f'<h2>{title}</h2><table><tr><th>Configuration</th><th>Cells</th><th>MAE °C</th><th>RMSE °C</th><th>R²</th></tr>{rows}</table>'
    content=f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>UHAI — urban meteorological networks</title>
<style>body{{font:16px/1.6 system-ui;background:#f5f7f7;color:#20333a;margin:0}}main{{max-width:1200px;margin:auto;padding:36px}}section{{background:white;padding:24px;margin:20px 0;border-radius:12px}}table{{border-collapse:collapse;width:100%}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #ddd}}img{{max-width:100%;height:auto}}</style>
<main><p>UHAI · EXPLORATORY NETWORK COMPARISON</p><h1>Urban observations first, SIR as additional context</h1>
<section><p>AirQino, ITIS and SkyTel are modeled as separate meteorological features. Values more than 5 km from the corresponding nearest paired station are left missing. The Random Forest handles these missing values natively; they are not measured values filled or extrapolated over rural areas.</p>
<p>The same frozen database-derived cohort, 120 m target, 3 km blocks, 1 km separation, source observations, parameters and random seed are retained. The SIR configuration reproduces the previous pilot. No database writes or new data ingestion were performed.</p></section>
<section>{tables}<img src="network_comparison.png" alt="Network model comparison"></section>
<section><h2>Spatial availability</h2><img src="urban_network_coverage.png" alt="Urban network proximity maps"><p>This 5 km proximity zone is an exploratory coverage rule, not an urban land-cover boundary. Individual network zones overlap and their scores must not be added.</p></section>
<section><h2>Interpretation safeguards</h2><ul><li>The validation set was already inspected in the preceding pilot. This is an exploratory comparison; do not tune repeatedly on it.</li><li>One ITIS station supplies one constant temperature/humidity pair for this scene. SkyTel supplies two pairs. Additional pixel rows do not create independent meteorological observations.</li><li>Native missing-value routing can learn spatial availability. The coverage-only control separates some of this effect from numerical measurements; it does not establish causation.</li><li>The 5 km radius is fixed before model scores and was not optimized. Exact sensor representativeness and height effects remain uncertain.</li><li>Training and validation can use the same weather station values, as in the original pilot. Spatial target/Sentinel-3 separation does not constitute independent-network validation.</li><li>Only unseen dates can establish the temporal contribution of each network. The target remains Landsat LST, with its own uncertainty; no rural-referenced SUHI or real-time forecast is claimed.</li></ul></section>
<p><a href="report.json">Detailed metrics and provenance</a> · <a href="dataset.parquet">Dataset with local availability masks</a> · <a href="validation_predictions.parquet">Held-out predictions</a></p></main></html>'''
    (out/'summary.html').write_text(content,encoding='utf-8')


def run(source,out):
    if out.exists():raise ValueError('Output must be a new directory')
    start=time.monotonic();verify(source)
    base=json.loads((source/'report.json').read_text());cfg=Config(**base['configuration'])
    frozen=pd.read_parquet(source/'dataset.parquet');data,audit=add_local_weather(frozen)
    if not data.cell_id.equals(frozen.cell_id) or not data.split.equals(frozen.split):raise ValueError('Frozen cohort changed')
    train=data[data.split=='train'];validation=data[data.split=='validation']
    if not validation.urban_proximity.any():raise ValueError('No held-out cells near urban networks')
    designs=feature_sets();results={};predictions={};out.mkdir()
    prediction_frame=validation[['cell_id','x','y','target','block_id','urban_proximity']+[n+'_local_available' for n in NETWORKS]].copy()
    for label,features in designs.items():
        print('Training '+label,flush=True)
        model=RandomForestRegressor(n_estimators=cfg.trees,min_samples_leaf=cfg.min_leaf,max_depth=20,max_features=1.,random_state=cfg.seed,n_jobs=4)
        model.fit(train[features].to_numpy(dtype=float),train.target.to_numpy())
        pred=model.predict(validation[features].to_numpy(dtype=float));predictions[label]=pred;prediction_frame[label]=pred
        results[label]=dict(features=features,validation=score_regions(validation,pred),training=metrics(train.target.to_numpy(),model.predict(train[features].to_numpy(dtype=float))))
        joblib.dump(dict(model=model,features=features,base_config=base['configuration'],urban_radius=5000.,label=label,
            missing_policy='Native NaN routing; no fabricated weather values',target_unit='degrees Celsius'),out/(label+'.joblib'))
    old=pd.read_parquet(source/'validation_predictions.parquet')
    assert_same_cells(old,prediction_frame)
    np.testing.assert_allclose(predictions['satellites_sir'],old.rf_full.to_numpy(),atol=1e-12,rtol=0)
    data.to_parquet(out/'dataset.parquet',index=False,compression='zstd')
    prediction_frame.to_parquet(out/'validation_predictions.parquet',index=False,compression='zstd')
    report=dict(status='completed',analysis='Exploratory urban weather network comparison',base_run=str(source),
        base_report_sha256=sha(source/'report.json'),base_dataset_sha256=sha(source/'dataset.parquet'),
        configuration=dict(base=base['configuration'],urban_radius=5000.,native_missing_values=True,
            prespecified_primary='satellites_urban',additional_context='satellites_urban_sir',coverage_control=True),
        cohort=dict(counts=data.split.value_counts().to_dict(),identical_base_cells=True,identical_base_split=True,
            prior_sir_predictions_reproduced=True,urban_validation_cells=int(validation.urban_proximity.sum())),
        coverage=audit,models=results,paired_comparisons=bootstrap_differences(validation,predictions,cfg.seed),
        software=base['software'],source_sha256=sha(Path(__file__)),elapsed_seconds=time.monotonic()-start,
        limitations=['Already inspected holdout; exploratory comparison','One scene; no temporal or independent-station validation',
            '5 km proximity is not a verified urban boundary','Constant ITIS and sparse SkyTel readings confound weather and spatial availability'])
    render(data,prediction_frame,results,out);write_html(report,out)
    (out/'pipeline_source.py').write_text(Path(__file__).read_text(),encoding='utf-8')
    report['artifacts']={str(p.relative_to(out)):dict(sha256=sha(p),bytes=p.stat().st_size) for p in sorted(out.rglob('*')) if p.is_file()}
    write_json(out/'report.json',report)
    print(json.dumps(dict(output=str(out),results={k:r['validation'] for k,r in results.items()}),default=serial),flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--base-run',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();run(args.base_run.resolve(),args.output.resolve())
