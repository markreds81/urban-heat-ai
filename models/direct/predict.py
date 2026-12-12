"""Apply one explicit SUHI input contract; never substitute missing measurements."""

import argparse
from pathlib import Path
import pandas as pd
import joblib
import json
import numpy as np
from models.shared.common import sha
from models.direct.contract import complete, predict_bundle
from threadpoolctl import threadpool_limits


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model', type=Path, required=True)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--provenance', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        raise ValueError('Output exists')
    bundle = joblib.load(args.model)
    meta = json.loads(args.provenance.read_text())
    if meta['policy_sha256'] != bundle['policy_sha256'] or meta['status'] != 'complete':
        raise ValueError('Wrong or incomplete input policy')
    relative = str(args.input.resolve().relative_to(args.provenance.parent.resolve()))
    if sha(args.input) != meta['artifacts'].get(relative):
        raise ValueError('Unverified feature file')
    data = pd.read_parquet(args.input)
    features = bundle['features']
    if set(features) - set(data.columns):
        raise ValueError('Required predictor columns absent')
    good = complete(data, features)
    good &= (
        data.s2_coverage.ge(0.8)
        & data.s2_age.between(0, 259200)
        & data.slstr_age.between(60, 3600)
        & data.slstr_distance.le(1500)
    )
    good &= data.weather_age.between(0, 1800) & data.weather_distance.le(5000)
    if bundle['contract'] == 'with_sir':
        good &= data.sir_age.between(0, 1800) & data.sir_distance.le(30000)
    output = data[['cell_row', 'cell_col', 'x', 'y', 'observed_at']].copy()
    output['predicted_suhi'] = np.nan
    output['status'] = np.where(good, 'predicted', 'missing_or_invalid_required_inputs')
    if good.any():
        with threadpool_limits(limits=4):
            output.loc[good, 'predicted_suhi'] = predict_bundle(bundle, data.loc[good])
    output.to_parquet(args.output, index=False, compression='zstd')
    print(
        json.dumps(
            dict(
                contract=bundle['contract'],
                predicted=int(good.sum()),
                no_prediction=int((~good).sum()),
            )
        )
    )


if __name__ == '__main__':
    main()
