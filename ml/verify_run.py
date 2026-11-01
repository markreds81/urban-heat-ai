#!/usr/bin/env python3
"""Independently verify a trusted locally generated database pilot run."""
import argparse
from pathlib import Path
import hashlib
import json

import joblib
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree


def verify(path):
    report=json.loads((path/'report.json').read_text())
    assert report['status']=='completed'
    assert report['provenance']['database']['read_only']=='on'
    for rel,info in report['artifacts'].items():
        p=path/rel;h=hashlib.sha256()
        with p.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        assert h.hexdigest()==info['sha256'],rel
        assert p.stat().st_size==info['bytes'],rel
    data=pd.read_parquet(path/'dataset.parquet');pred=pd.read_parquet(path/'validation_predictions.parquet')
    assert data.cell_id.is_unique and pred.cell_id.is_unique
    assert len(data)==report['audit']['target_cells']
    assert data.split.value_counts().to_dict()==report['split']['counts']
    train=data[data.split=='train'];validation=data[data.split=='validation']
    assert set(validation.cell_id)==set(pred.cell_id)
    assert not set(train.block_id)&set(validation.block_id)
    assert not set(train.s3_observation_id)&set(validation.s3_observation_id)
    distance=cKDTree(validation[['x','y']]).query(train[['x','y']],k=1)[0].min()
    assert distance>=report['configuration']['separation']
    assert train.target_coverage.ge(report['configuration']['target_coverage']).all()
    assert validation.s2_coverage.ge(report['configuration']['s2_coverage']).all()
    assert data.s2_age.ge(0).all()
    assert data.sir_temperature_age.ge(0).all() and data.sir_humidity_age.ge(0).all()
    complete=data[data.eligible]
    assert complete.s3_age.ge(report['configuration']['s3_reference_margin']).all()
    saved=joblib.load(path/'model.joblib')  # Only load this project's trusted local artifact.
    columns=saved['features']
    assert not set(columns)&{'target','x','y','cell_id','observation_id','s3_observation_id','station_id'}
    actual=saved['model'].predict(validation[columns].to_numpy())
    np.testing.assert_allclose(actual,pred.rf_full.to_numpy(),rtol=0,atol=1e-12)
    observed=pred.target.to_numpy();error=actual-observed
    calculated=dict(mae=float(np.mean(np.abs(error))),rmse=float(np.sqrt(np.mean(error**2))),
        r2=float(1-np.sum(error**2)/np.sum((observed-observed.mean())**2)),bias=float(error.mean()))
    for key,value in calculated.items():assert abs(value-report['models']['rf_full']['validation'][key])<1e-12,key
    print(json.dumps(dict(verified=True,artifacts=len(report['artifacts']),training=len(train),validation=len(validation),metrics=calculated)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('run',type=Path)
    verify(parser.parse_args().run)
