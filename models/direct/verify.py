"""Independently verify direct SUHI labels, complete inputs, splits and model outputs."""

import argparse, json, hashlib
from pathlib import Path
import pandas as pd
import numpy as np
from models.shared.common import sha
from models.direct.contract import CORE, SIR, complete, predict_bundle
from threadpoolctl import threadpool_limits
import joblib


def require(ok, message):
    if not ok:
        raise ValueError(message)


def numeric_metrics(frame, pred):
    y = frame.target_suhi.to_numpy(dtype=float)
    e = np.asarray(pred) - y
    dates = (
        pd.DataFrame(dict(date=frame.date, error=np.abs(e)))
        .groupby('date')
        .error.mean()
    )
    return dict(
        mae=float(np.abs(e).mean()),
        rmse=float(np.sqrt(np.mean(e * e))),
        bias=float(e.mean()),
        r2=float(1 - np.sum(e * e) / np.sum((y - y.mean()) ** 2)),
        date_macro_mae=float(dates.mean()),
    )


def check_metrics(frame, pred, saved):
    for key, value in numeric_metrics(frame, pred).items():
        require(abs(value - saved[key]) < 1e-9, 'Metric mismatch: ' + key)


def main(args):
    out = args.run
    m = json.loads((out / 'manifest.json').read_text())
    require(m['status'] == 'complete', 'Incomplete training')
    for file, h in m['artifacts'].items():
        require(sha(out / file) == h, 'Training artifact hash: ' + file)
    source = Path(m['input_dir'])
    require(
        sha(source / 'extraction.json') == m['input_manifest_sha256'],
        'Input manifest changed',
    )
    extraction = json.loads((source / 'extraction.json').read_text())
    require(extraction['status'] == 'complete', 'Incomplete data')
    require(extraction['snapshot'][2] == 'on', 'Database snapshot was not read-only')
    for file, h in extraction['artifacts'].items():
        require(sha(source / file) == h, 'Dataset artifact hash: ' + file)
    inventory = {
        e[0]: e for e in json.loads((source / 'satellite_inventory.json').read_text())
    }
    auxiliary = json.loads((source / 'auxiliary_sources.json').read_text())
    frames = []
    for scene in extraction['scenes']:
        if scene['status'] != 'complete':
            continue
        f = pd.read_parquet(source / scene['path'])
        require(len(f) == scene['rows'], 'Scene row count')
        require(complete(f, CORE).all(), 'Missing required core predictor')
        require(
            np.array_equal(f.sir_complete.to_numpy(), complete(f, CORE + SIR)),
            'Extended complete-input flag',
        )
        require(
            np.max(abs(f.target_suhi - (f.landsat_temperature - f.rural_temperature)))
            < 1e-5,
            'Wrong target: must be observed SUHI',
        )
        require(
            f.rural_temperature.eq(scene['rural_temperature']).all(),
            'Rural reference inconsistent within scene',
        )
        rural = pd.read_parquet(
            source / 'rural_membership' / f'{scene["extraction_id"]}.parquet'
        )
        require(
            (rural.uncertainty <= 3).all() and (rural.overlap_area > 0).all(),
            'Invalid rural sample',
        )
        reference = float(
            np.sum(rural.surface_temperature.to_numpy() * rural.overlap_area.to_numpy())
            / rural.overlap_area.sum()
        )
        require(
            abs(reference - scene['rural_temperature']) < 1e-10,
            'Rural weighted mean identity',
        )
        coverage = float(rural.overlap_area.sum() / extraction['rural_area'])
        require(
            abs(coverage - scene['rural_coverage']) < 1e-10 and coverage >= 0.8,
            'Rural area coverage',
        )
        require(
            (f.target_coverage >= 0.8).all() and (f.s2_coverage >= 0.8).all(),
            'Incomplete image support',
        )
        require(f.s2_age.between(0, 259200).all(), 'Future/stale S2')
        require(
            f.slstr_age.between(60, 3600).all() and (f.slstr_distance <= 1500).all(),
            'Invalid SLSTR time/distance',
        )
        require(
            f.weather_age.between(0, 1800).all() and (f.weather_distance <= 5000).all(),
            'Invalid urban meteo time/distance',
        )
        require(
            np.allclose(
                f[['network_aq', 'network_itis', 'network_skytel']].sum(axis=1), 1
            ),
            'Unknown/mixed urban source',
        )
        when = pd.Timestamp(scene['observed_at'])
        s2 = inventory[int(f.s2_extraction_id.iloc[0])]
        require(
            (when - pd.Timestamp(s2[3])).total_seconds() == float(f.s2_age.iloc[0]),
            'S2 source time',
        )
        sources = auxiliary[str(scene['extraction_id'])]
        # Values in predictor columns must equal the actual saved observations, not fillers.
        for station, part in f.groupby('station_id'):
            candidates = [
                w
                for w in sources['weather_candidates']
                if w[0] == station and w[2] != 'MH'
            ]
            require(len(candidates) == 1, 'Urban station provenance')
            w = candidates[0]
            require(
                part.temperature_id.eq(w[5]).all() and part.humidity_id.eq(w[6]).all(),
                'Urban measurement identities',
            )
            require(
                np.allclose(part.air_temperature, w[8], rtol=0, atol=1e-10)
                and np.allclose(part.relative_humidity, w[9], rtol=0, atol=1e-10),
                'Fabricated urban measurement',
            )
        s3 = {s[0]: s for s in sources['slstr_candidates']}
        for identity, part in f.groupby('slstr_observation_id'):
            require(identity in s3, 'Unknown SLSTR observation')
            s = s3[identity]
            require(
                np.allclose(part.slstr_temperature, s[3], rtol=0, atol=1e-10),
                'Fabricated SLSTR measurement',
            )
        frames.append(f)
    data = pd.concat(frames, ignore_index=True)
    membership = pd.read_parquet(out / 'membership.parquet')
    keys = ['landsat_extraction_id', 'cell_row', 'cell_col']
    require(not data.duplicated(keys).any(), 'Duplicate training cell')
    require(
        np.array_equal(data[keys].to_numpy(), membership[keys].to_numpy()),
        'Membership order/identity',
    )
    plan = json.loads((out / 'training_plan.json').read_text())
    anchor = pd.Timestamp(plan['split']['anchor']).date()
    blocks = data.date.map(lambda d: (pd.Timestamp(d).date() - anchor).days // 8)
    require(np.array_equal(blocks, membership.time_block), 'Block definition')
    values = sorted(set(blocks))
    ranked = sorted(
        values,
        key=lambda b: hashlib.sha256(
            f'SUHI:{plan["split"]["seed"]}:{b}'.encode()
        ).hexdigest(),
    )
    n = max(2, int(np.ceil(len(values) * 0.2)))
    roles = {
        b: 'test' if i < n else 'validation' if i < 2 * n else 'train'
        for i, b in enumerate(ranked)
    }
    require(
        all(
            s in [roles[b], 'embargo']
            for s, b in zip(membership.split, membership.time_block)
        ),
        'Split not fixed by declared plan',
    )
    data['split'] = membership['split'].to_numpy()
    data['time_block'] = membership.time_block.to_numpy()
    data['urban_eval'] = membership.urban_eval.to_numpy()
    for a, b in [('train', 'validation'), ('train', 'test'), ('validation', 'test')]:
        x = data[data.split == a]
        y = data[data.split == b]
        require(not (set(x.time_block) & set(y.time_block)), 'Shared blocks')
        require(
            min(
                abs((pd.Timestamp(t) - pd.Timestamp(s)).total_seconds())
                for t in x.observed_at.unique()
                for s in y.observed_at.unique()
            )
            > 86400,
            'Temporal embargo',
        )
        for key in [
            's2_extraction_id',
            'slstr_observation_id',
            'temperature_id',
            'humidity_id',
            'sir_temperature_id',
            'sir_humidity_id',
        ]:
            require(
                not (set(x[key].dropna()) & set(y[key].dropna())),
                'Shared source across splits: ' + key,
            )
    report = json.loads((out / 'report.json').read_text())
    development = json.loads((out / 'development.json').read_text())
    forbidden = {
        'target_suhi',
        'landsat_temperature',
        'rural_temperature',
        'rural_coverage',
        'target_coverage',
        'x',
        'y',
        'date',
        'landsat_extraction_id',
    }
    with threadpool_limits(limits=4):
        for contract, features in [('core', CORE), ('with_sir', CORE + SIR)]:
            r = report['contracts'][contract]
            if r['status'] != 'trained':
                continue
            bundle = joblib.load(out / f'suhi_{contract}.joblib')
            require(
                bundle['target'] == 'SUHI'
                and bundle['features'] == features
                and not (set(features) & forbidden),
                'Wrong target or label leakage',
            )
            require(
                bundle['policy_sha256'] == sha(out / 'protocol.json'), 'Policy hash'
            )
            expected = min(
                development[contract],
                key=lambda d: (
                    d['validation']['date_macro_mae'],
                    plan['candidates'].index(d['candidate']),
                ),
            )['candidate']
            require(
                expected == r['selected'], 'Algorithm was not selected on validation'
            )
            subset = data[
                data.split.isin(['train', 'validation', 'test'])
                & complete(data, features)
            ]
            for split in ['validation', 'test']:
                f = subset[subset.split == split].reset_index(drop=True)
                p = pd.read_parquet(out / f'{contract}_{split}_predictions.parquet')
                require(
                    np.array_equal(f[keys].to_numpy(), p[keys].to_numpy()),
                    'Prediction row identities',
                )
                predicted = predict_bundle(bundle, f)
                require(
                    np.allclose(predicted, p.predicted_suhi, rtol=0, atol=1e-9),
                    'Reloaded model predictions',
                )
                check_metrics(f, predicted, r[split])
            if args.retrain:
                from models.direct.train import fit

                train = subset[subset.split == 'train'].reset_index(drop=True)
                test = subset[subset.split == 'test'].reset_index(drop=True)
                replica = fit(r['selected'], features, train)
                require(
                    np.allclose(
                        replica.predict(test[features]),
                        predict_bundle(bundle, test),
                        atol=1e-8,
                        rtol=0,
                    ),
                    'Training-only deterministic reconstruction failed',
                )
    return dict(
        status='verified',
        target='SUHI',
        rows=len(data),
        dates=data.date.nunique(),
        training_artifacts=len(m['artifacts']),
        input_artifacts=len(extraction['artifacts']),
        retrained=args.retrain,
        checks=[
            'SUHI equation',
            'rural weighted means',
            'same-acquisition references',
            'complete predictors',
            'observed-value provenance',
            'coverage/time windows',
            'date/source separation',
            'no label predictors',
            'saved predictions',
            'independent numeric metrics',
        ],
    )


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('--retrain', action='store_true')
    print(json.dumps(main(p.parse_args()), indent=2))
