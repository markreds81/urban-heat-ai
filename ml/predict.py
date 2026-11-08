#!/usr/bin/env python3
"""Apply a locally trusted official model to policy-v1 feature rows."""
import argparse
from pathlib import Path
import joblib
import pandas as pd
from threadpoolctl import threadpool_limits

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--model',type=Path,required=True);p.add_argument('--input',type=Path,required=True)
 p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if a.output.exists():raise ValueError('Output exists')
 model=joblib.load(a.model);data=pd.read_parquet(a.input)
 missing=set(model['features'])-set(data.columns)
 if missing:raise ValueError(f'Missing feature columns: {sorted(missing)}')
 if 'policy_version' not in data or not data.policy_version.eq('v1').all():raise ValueError('Expected dataset policy v1')
 if not data.cell_size.eq(model['cell_size']).all():raise ValueError('Wrong analysis scale')
 if 'has_urban_weather' not in data:raise ValueError('Missing urban-cohort eligibility field')
 data=data[data.has_urban_weather].copy()
 if data.empty:raise ValueError('No rows satisfy the trained urban-weather cohort')
 columns=['landsat_extraction_id','cell_size','cell_row','cell_col','observed_at']
 result=data[columns].copy()
 with threadpool_limits(limits=4):result['predicted_surface_temperature']=model['model'].predict(data[model['features']])
 result.to_parquet(a.output,index=False,compression='zstd')
if __name__=='__main__':main()
