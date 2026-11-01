#!/usr/bin/env python3
"""Verify trusted local urban-network results against the frozen pilot."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from db_pilot import sha


def verify(path):
    report=json.loads((path/'report.json').read_text());assert report['status']=='completed'
    source=Path(report['base_run'])
    assert sha(source/'report.json')==report['base_report_sha256']
    assert sha(source/'dataset.parquet')==report['base_dataset_sha256']
    for rel,meta in report['artifacts'].items():
        assert sha(path/rel)==meta['sha256'],rel
        assert (path/rel).stat().st_size==meta['bytes'],rel
    base=pd.read_parquet(source/'dataset.parquet');data=pd.read_parquet(path/'dataset.parquet')
    pd.testing.assert_frame_equal(data[base.columns],base)
    predictions=pd.read_parquet(path/'validation_predictions.parquet');test=data[data.split=='validation']
    assert np.array_equal(test.cell_id,predictions.cell_id)
    assert data.split.value_counts().to_dict()==report['cohort']['counts']
    assert int(test.urban_proximity.sum())==report['cohort']['urban_validation_cells']
    for net in ['aq','itis','skytel']:
        mask=data[net+'_local_available']
        assert data.loc[mask,net+'_distance'].le(5000).all()
        for variable in ['air_temperature','relative_humidity']:
            assert data.loc[~mask,net+'_local_'+variable].isna().all()
            np.testing.assert_array_equal(data.loc[mask,net+'_local_'+variable],data.loc[mask,net+'_'+variable])
    for label,result in report['models'].items():
        bundle=joblib.load(path/(label+'.joblib'))  # Trusted artifact from this local run only.
        assert bundle['features']==result['features']
        expected=bundle['model'].predict(test[result['features']].to_numpy(dtype=float))
        np.testing.assert_allclose(expected,predictions[label],atol=1e-12,rtol=0)
        for scope,metric in result['validation'].items():
            if scope=='all_cells':mask=np.ones(len(test),dtype=bool)
            elif scope=='urban_proximity':mask=test.urban_proximity.to_numpy()
            elif scope=='outside_urban_proximity':mask=~test.urban_proximity.to_numpy()
            else:mask=test[scope.replace('_proximity','_local_available')].to_numpy()
            observed=test.target.to_numpy()[mask];error=expected[mask]-observed
            values=dict(mae=np.mean(abs(error)),rmse=np.sqrt(np.mean(error**2)),bias=np.mean(error),
                r2=1-np.sum(error**2)/np.sum((observed-observed.mean())**2))
            assert len(error)==metric['cells']
            for key,value in values.items():assert abs(value-metric[key])<1e-12,(label,scope,key)
    old=pd.read_parquet(source/'validation_predictions.parquet')
    np.testing.assert_allclose(predictions.satellites_sir,old.rf_full,atol=1e-12,rtol=0)
    print(json.dumps(dict(verified=True,models=len(report['models']),artifacts=len(report['artifacts']),
        validation=len(test),urban_validation=int(test.urban_proximity.sum()),frozen_inputs_unchanged=True)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('run',type=Path)
    verify(parser.parse_args().run)
