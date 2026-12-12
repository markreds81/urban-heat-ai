"""Train direct SUHI regressors with complete input contracts and held-out dates."""

import argparse, hashlib, importlib.metadata, math, shutil
from pathlib import Path
import pandas as pd
import json
import numpy as np
from models.shared.common import source_file, connection, log, readonly, save_json, sha
from models.direct.contract import CORE, POLICY, SIR, VERSION, complete, predict_bundle
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
import joblib

CANDIDATES = ['ridge', 'hist15', 'hist31']
SEED = 20261108


def assignment(dates, anchor):
    values = sorted({(pd.Timestamp(d).date() - anchor).days // 8 for d in dates})
    if len(values) < 8:
        raise ValueError(
            f'Only {len(values)} independent acquisition blocks; insufficient for the declared development/test split'
        )
    ranked = sorted(
        values, key=lambda b: hashlib.sha256(f'SUHI:{SEED}:{b}'.encode()).hexdigest()
    )
    n = max(2, math.ceil(len(values) * 0.2))
    roles = {
        b: 'test' if i < n else 'validation' if i < 2 * n else 'train'
        for i, b in enumerate(ranked)
    }
    return roles


def split_data(data, inventory):
    anchor = min(pd.Timestamp(e[3]).date() for e in inventory if e[4] == 'LANDSAT')
    roles = assignment(data.date.unique(), anchor)
    data['time_block'] = data.date.map(
        lambda d: (pd.Timestamp(d).date() - anchor).days // 8
    )
    data['split'] = data.time_block.map(roles)
    # Keep target and correlated source observations separated at block boundaries.
    times = data[['observed_at', 'split']].drop_duplicates()
    test = times.loc[times.split == 'test', 'observed_at'].tolist()
    validation = times.loc[times.split == 'validation', 'observed_at'].tolist()
    for dt, role in times.itertuples(index=False, name=None):
        avoid = (
            test
            if role == 'validation'
            else test + validation if role == 'train' else []
        )
        if any(abs((dt - t).total_seconds()) <= 86400 for t in avoid):
            data.loc[data.observed_at == dt, 'split'] = 'embargo'
    for a, b in [('train', 'validation'), ('train', 'test'), ('validation', 'test')]:
        x = data[data.split == a]
        y = data[data.split == b]
        if set(x.time_block) & set(y.time_block):
            raise ValueError('Shared date block')
        if x.empty or y.empty:
            raise ValueError('Empty development split')
        if (
            min(
                abs((t - s).total_seconds())
                for t in x.observed_at.unique()
                for s in y.observed_at.unique()
            )
            <= 86400
        ):
            raise ValueError('Embargo violation')
        for col in [
            'slstr_observation_id',
            'temperature_id',
            'humidity_id',
            'sir_temperature_id',
            'sir_humidity_id',
        ]:
            if set(x[col].dropna()) & set(y[col].dropna()):
                raise ValueError('Source observation crossed splits: ' + col)
    return data, anchor


def weights(data):
    w = 1 / data.groupby('date').date.transform('size').to_numpy()
    return w / w.mean()


def weighted_median(y, w):
    order = np.argsort(y)
    return float(y[order][np.searchsorted(np.cumsum(w[order]), w.sum() / 2)])


def scores(frame, p):
    y = frame.target_suhi.to_numpy(dtype=float)
    p = np.asarray(p)
    err = p - y
    dates = []
    for date, indices in frame.groupby('date').indices.items():
        a = err[indices]
        den = float(np.sum((y[indices] - y[indices].mean()) ** 2))
        dates.append(
            dict(
                date=date,
                rows=len(indices),
                mae=float(abs(a).mean()),
                rmse=float(np.sqrt((a * a).mean())),
                bias=float(a.mean()),
                r2=float(1 - (a * a).sum() / den) if den else None,
            )
        )
    den = float(np.sum((y - y.mean()) ** 2))
    return dict(
        rows=len(y),
        dates=dates,
        mae=float(abs(err).mean()),
        rmse=float(np.sqrt((err * err).mean())),
        bias=float(err.mean()),
        r2=float(1 - (err * err).sum() / den) if den else None,
        date_macro_mae=float(np.mean([d['mae'] for d in dates])),
    )


def estimator(key):
    if key == 'ridge':
        return make_pipeline(StandardScaler(), Ridge(alpha=10.0))
    return HistGradientBoostingRegressor(
        max_iter=220,
        max_leaf_nodes=int(key[4:]),
        learning_rate=0.05,
        min_samples_leaf=40,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=SEED,
    )


def fit(key, features, train):
    m = estimator(key)
    w = weights(train)
    if key == 'ridge':
        m.fit(
            train[features],
            train.target_suhi,
            ridge__sample_weight=w,
            standardscaler__sample_weight=w,
        )
    else:
        m.fit(train[features], train.target_suhi, sample_weight=w)
    return m


def bootstrap(frame, p, base=None):
    err = np.abs(np.asarray(p) - frame.target_suhi.to_numpy())
    if base is not None:
        err -= np.abs(np.asarray(base) - frame.target_suhi.to_numpy())
    f = pd.DataFrame(dict(time_block=frame.time_block, date=frame.date, error=err))
    v = f.groupby(['time_block', 'date']).error.mean().reset_index()
    blocks = v.time_block.unique()
    rng = np.random.default_rng(SEED)
    grouped = {b: v.loc[v.time_block == b, 'error'].to_numpy() for b in blocks}
    samples = [
        np.concatenate(
            [grouped[b] for b in rng.choice(blocks, len(blocks), replace=True)]
        ).mean()
        for _ in range(1000)
    ]
    return np.quantile(samples, [0.025, 0.975]).tolist()


def main(args):
    source = args.inputs
    out = args.output
    if out.exists():
        raise ValueError('Output must be new')
    extraction = json.loads((source / 'extraction.json').read_text())
    if extraction['status'] != 'complete':
        raise ValueError('Input extraction incomplete')
    for f, h in extraction['artifacts'].items():
        if sha(source / f) != h:
            raise ValueError('Input hash mismatch ' + f)
    frames = [
        pd.read_parquet(source / s['path'])
        for s in extraction['scenes']
        if s['status'] == 'complete'
    ]
    data = pd.concat(frames, ignore_index=True)
    data['observed_at'] = pd.to_datetime(data.observed_at, utc=True)
    if not complete(data, CORE).all():
        raise ValueError('Core input missing; training prohibited')
    if not np.isfinite(data.target_suhi).all():
        raise ValueError('Target missing')
    if not np.allclose(
        data.target_suhi,
        data.landsat_temperature - data.rural_temperature,
        rtol=0,
        atol=1e-5,
    ):
        raise ValueError('Target is not SUHI')
    if data.duplicated(['landsat_extraction_id', 'cell_row', 'cell_col']).any():
        raise ValueError('Duplicate cell')
    inv = json.loads((source / 'satellite_inventory.json').read_text())
    data, anchor = split_data(data, inv)
    # Urban evaluation is geographic metadata only, never a predictor.
    with connection() as conn:
        readonly(conn)
        urban = conn.execute(
            """WITH u AS(SELECT ST_UnaryUnion(ST_Collect(f.geom)) geom FROM uhai.territorial_feature f
    JOIN uhai.territorial_layer l ON l.pkid=f.fk_territorial_layer WHERE l.code='AREZZO_URBAN_AREA_QGIS')
   SELECT (f.properties->>'cell_row')::int,(f.properties->>'cell_col')::int,
    ST_Covers(u.geom,ST_Transform(ST_SetSRID(ST_MakePoint((f.properties->>'x')::float8,(f.properties->>'y')::float8),32632),3003))
   FROM uhai.territorial_feature f CROSS JOIN u WHERE f.fk_territorial_layer=%s""",
            (extraction['static_layer_id'],),
        ).fetchall()
        urban_lookup = {(r, c): flag for r, c, flag in urban}
    data['urban_eval'] = [
        urban_lookup[int(r), int(c)] for r, c in zip(data.cell_row, data.cell_col)
    ]
    out.mkdir(parents=True)
    for f in Path(__file__).parent.glob('*.py'):
        shutil.copy2(f, out / f.name)
    shutil.copy2(source_file('common.py'), out / 'common.py')
    shutil.copy2(source / 'protocol.json', out / 'protocol.json')
    plan = dict(
        version=VERSION,
        input_dir=str(source.resolve()),
        input_manifest_sha256=sha(source / 'extraction.json'),
        policy_sha256=sha(out / 'protocol.json'),
        split=dict(
            anchor=anchor,
            block_days=8,
            embargo_seconds=86400,
            seed=SEED,
            test_fraction=0.2,
            validation_fraction=0.2,
        ),
        candidates=CANDIDATES,
        selection='Lowest equal-date validation MAE; test never selects role or algorithm',
        primary_contract=CORE,
        extended_contract=CORE + SIR,
        trained_target='target_suhi',
        target_units='Celsius difference (numerically kelvin difference)',
        controls='Zero anomaly and equal-date training weighted median; no Landsat temperature/reference as predictors',
        frozen_at=pd.Timestamp.now(tz='UTC'),
        environment={
            p: importlib.metadata.version(p)
            for p in [
                'numpy',
                'pandas',
                'scikit-learn',
                'joblib',
                'threadpoolctl',
                'psycopg',
                'rasterio',
            ]
        },
    )
    save_json(out / 'training_plan.json', plan)
    metadata_cols = [
        'landsat_extraction_id',
        'cell_row',
        'cell_col',
        'x',
        'y',
        'observed_at',
        'date',
        'time_block',
        'split',
        'urban_eval',
        'target_suhi',
        'landsat_temperature',
        'rural_temperature',
        'rural_coverage',
        'target_coverage',
        's2_extraction_id',
        'slstr_observation_id',
        'temperature_id',
        'humidity_id',
        'sir_temperature_id',
        'sir_humidity_id',
        'weather_network',
        'weather_context',
        'sir_complete',
    ]
    data[metadata_cols].to_parquet(
        out / 'membership.parquet', index=False, compression='zstd'
    )
    report = dict(
        version=VERSION,
        primary_contract='core',
        dataset_rows=len(data),
        scenes=len(frames),
        policy=POLICY,
        contracts={},
        limits=[
            'Validation target is derived observed Landsat SUHI, not independent in-situ surface-temperature truth.',
            '100 m grid follows nominal thermal scale; it is not established optimal or spatially independent.',
            'Single study region and observed annual cycle; time-block holdout is not validation on future years or unseen cities.',
            'Study QA/coverage choices are provisional and fixed before scores; no source scientific-acceptance flags changed.',
            'Rural mean uncertainty contains correlated/systematic effects; no square-root-N uncertainty reduction assumed.',
            'SLSTR native centre is a mixed-footprint contextual predictor, not a pure-rural reference.',
            'All core inputs required. No imputation, no missing-input inference and no filling LST gaps.',
            'Urban weather uses current station coordinates and distinct source contexts; unknown height is not invented.',
            'QGIS WorldCover 2021 and static terrain are temporally different from the 2025–2026 observations.',
            'Product processing latency is not validated; this is retrospective SUHI estimation, not a live weather forecast.',
        ],
    )
    validation_results = {}
    test_frames = {}
    test_predictions = {}
    with threadpool_limits(limits=4):
        for contract, features in [('core', CORE), ('with_sir', CORE + SIR)]:
            selected = data[
                data.split.isin(['train', 'validation', 'test'])
                & complete(data, features)
            ].copy()
            parts = {
                s: selected[selected.split == s].reset_index(drop=True)
                for s in ['train', 'validation', 'test']
            }
            if any(f.time_block.nunique() < 2 or len(f) < 200 for f in parts.values()):
                report['contracts'][contract] = dict(
                    status='insufficient_complete_split',
                    counts={s: len(f) for s, f in parts.items()},
                )
                continue
            if not all(complete(f, features).all() for f in parts.values()):
                raise ValueError('Missing predictor escaped filter')
            train, val, test = [parts[s] for s in ['train', 'validation', 'test']]
            models = {}
            development = []
            for key in CANDIDATES:
                log(
                    f'DEVELOP {contract} {key}: {len(train)} training rows / {train.date.nunique()} dates'
                )
                model = fit(key, features, train)
                models[key] = model
                m = scores(val, model.predict(val[features]))
                development.append(dict(candidate=key, validation=m))
            winner = min(
                development,
                key=lambda d: (
                    d['validation']['date_macro_mae'],
                    CANDIDATES.index(d['candidate']),
                ),
            )['candidate']
            model = models[winner]
            bundle = dict(
                version=VERSION,
                contract=contract,
                features=features,
                policy_sha256=plan['policy_sha256'],
                estimator=model,
                target='SUHI',
                cell_size=100,
                missing_policy='reject',
                training_plan_sha256=sha(out / 'training_plan.json'),
            )
            joblib.dump(bundle, out / f'suhi_{contract}.joblib', compress=3)
            pv = predict_bundle(bundle, val)
            pt = predict_bundle(bundle, test)
            median = weighted_median(train.target_suhi.to_numpy(), weights(train))
            vp = val[metadata_cols].copy()
            tp = test[metadata_cols].copy()
            vp['predicted_suhi'] = pv
            tp['predicted_suhi'] = pt
            tp['zero'] = 0.0
            tp['training_median'] = median
            vp.to_parquet(
                out / f'{contract}_validation_predictions.parquet',
                index=False,
                compression='zstd',
            )
            tp.to_parquet(
                out / f'{contract}_test_predictions.parquet',
                index=False,
                compression='zstd',
            )
            validation_results[contract] = development
            test_frames[contract] = test
            test_predictions[contract] = pt
            result = dict(
                status='trained',
                selected=winner,
                features=features,
                splits={
                    s: dict(
                        rows=len(f),
                        dates=f.date.nunique(),
                        blocks=f.time_block.nunique(),
                        months=sorted(f.observed_at.dt.strftime('%Y-%m').unique()),
                        networks=f.weather_network.value_counts().to_dict(),
                    )
                    for s, f in parts.items()
                },
                validation=scores(val, pv),
                test=scores(test, pt),
                zero_baseline=scores(test, np.zeros(len(test))),
                median_baseline=scores(test, np.full(len(test), median)),
                date_mae_interval=bootstrap(test, pt),
                difference_vs_zero_interval=bootstrap(test, pt, np.zeros(len(test))),
                target_range=[
                    float(selected.target_suhi.min()),
                    float(selected.target_suhi.max()),
                ],
            )
            urban_indices = test.urban_eval.to_numpy(dtype=bool)
            if urban_indices.any():
                result['urban_test'] = scores(
                    test[urban_indices].reset_index(drop=True), pt[urban_indices]
                )
            hot = test.target_suhi.to_numpy() >= 5
            if hot.any():
                result['strong_positive_suhi_diagnostic'] = dict(
                    threshold=5, **scores(test[hot].reset_index(drop=True), pt[hot])
                )
            report['contracts'][contract] = result
            log(
                f'{contract}: selected {winner}; SUHI test MAE {result["test"]["mae"]:.3f}, equal-date {result["test"]["date_macro_mae"]:.3f}'
            )
    if report['contracts']['core']['status'] != 'trained':
        raise ValueError(
            'No primary SUHI model could be trained under complete-input contract'
        )
    # Evaluate core on exactly the same held-out cells as the extended model.
    if 'with_sir' in test_frames:
        primary = joblib.load(out / 'suhi_core.joblib')
        frame = test_frames['with_sir']
        with threadpool_limits(limits=4):
            pred = predict_bundle(primary, frame)
        report['core_on_sir_test_cohort'] = scores(frame, pred)
    save_json(out / 'development.json', validation_results)
    save_json(out / 'report.json', report)
    plot(out, test_frames['core'], test_predictions['core'], report)
    card = make_card(report)
    (out / 'RESULTS.md').write_text(card)
    import html

    (out / 'summary.html').write_text(
        '<!doctype html><meta charset="utf-8"><title>Direct SUHI prediction</title><style>body{font:16px system-ui;max-width:1100px;margin:40px auto}pre{white-space:pre-wrap;font:inherit}img{max-width:100%}</style><pre>'
        + html.escape(card)
        + '</pre><img src="suhi_test.png"><img src="suhi_dates.png">'
    )
    save_json(
        out / 'manifest.json',
        dict(
            status='complete',
            version=VERSION,
            input_dir=str(source.resolve()),
            input_manifest_sha256=plan['input_manifest_sha256'],
            artifacts={
                f.name: sha(f)
                for f in sorted(out.iterdir())
                if f.is_file() and f.name != 'manifest.json'
            },
        ),
    )
    log('DIRECT SUHI TRAINING COMPLETE')


def plot(out, test, pred, report):
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(12, 5), layout='constrained')
    h = ax[0].hexbin(
        test.target_suhi, pred, gridsize=65, mincnt=1, bins='log', cmap='viridis'
    )
    lo = min(test.target_suhi.min(), pred.min())
    hi = max(test.target_suhi.max(), pred.max())
    ax[0].plot([lo, hi], [lo, hi], 'k--')
    ax[0].set(
        xlabel='Observed Landsat-derived SUHI (°C)',
        ylabel='Predicted SUHI (°C)',
        title='Held-out acquisition blocks',
    )
    fig.colorbar(h, ax=ax[0], label='Cell count (log)')
    r = report['contracts']['core']
    labels = ['Zero anomaly', 'Training median', 'SUHI model']
    vals = [
        r['zero_baseline']['date_macro_mae'],
        r['median_baseline']['date_macro_mae'],
        r['test']['date_macro_mae'],
    ]
    ax[1].bar(labels, vals, color=['#9aa4b0', '#9aa4b0', '#196e59'])
    ax[1].set(ylabel='Equal-date MAE (°C)', title='Same complete-input test cohort')
    fig.savefig(out / 'suhi_test.png', dpi=170)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(12, 5), layout='constrained')
    dates = r['test']['dates']
    ax.bar([d['date'] for d in dates], [d['mae'] for d in dates], color='#196e59')
    ax.tick_params(axis='x', rotation=55)
    ax.set(ylabel='SUHI MAE (°C)', title='Per-date errors, no random cell holdout')
    fig.savefig(out / 'suhi_dates.png', dpi=170)
    plt.close(fig)


def make_card(report):
    lines = [
        '# Direct SUHI prediction — first trained model',
        '',
        'Target: observed Landsat LST at each 100 m municipal cell minus the area-weighted',
        'same-acquisition rural mean from the adopted municipal QGIS mask. Signed anomalies',
        'are retained. No Landsat temperature or rural mean is a predictor.',
        '',
        'Core inputs: calibrated S2 bands/indices, preceding valid daytime SLSTR, one paired',
        'local urban temperature/humidity observation with source context, static terrain/',
        'landcover and known seasonal phase. Every core value must be finite. SIR is required',
        'only by a separately named extended contract. No missing values are filled.',
        '',
        'Whole 8-day acquisition blocks are split before algorithm scores; validation',
        'selects Ridge versus two histogram gradient-boosting complexities. All estimators',
        'are fitted only on training dates, with equal total weight per date.',
        '',
    ]
    for key, r in report['contracts'].items():
        lines += ['## ' + key, '']
        if r['status'] != 'trained':
            lines += [r['status'], '']
            continue
        lines += [
            f'Selected algorithm: {r["selected"]}.',
            '',
            '| Split | Cells | Dates | Blocks |',
            '|---|---:|---:|---:|',
        ]
        for s, v in r['splits'].items():
            lines.append(f'| {s} | {v["rows"]} | {v["dates"]} | {v["blocks"]} |')
        lines += [
            '',
            f'Test MAE {r["test"]["mae"]:.3f} °C; RMSE {r["test"]["rmse"]:.3f} °C; R² {r["test"]["r2"]:.3f}.',
            f'Equal-date test MAE {r["test"]["date_macro_mae"]:.3f} °C; block-bootstrap 95% interval {r["date_mae_interval"]}.',
            f'Validation MAE {r["validation"]["mae"]:.3f} °C; equal-date {r["validation"]["date_macro_mae"]:.3f} °C.',
            f'Zero-anomaly baseline equal-date MAE {r["zero_baseline"]["date_macro_mae"]:.3f} °C.',
            f'Model-minus-zero 95% block-bootstrap interval: {r["difference_vs_zero_interval"]}.',
            '',
        ]
        if 'urban_test' in r:
            lines += [
                f'Urban-polygon test MAE: {r["urban_test"]["mae"]:.3f} °C ({r["urban_test"]["rows"]} cells).',
                '',
            ]
        if 'strong_positive_suhi_diagnostic' in r:
            d = r['strong_positive_suhi_diagnostic']
            lines += [
                f'Post hoc observed SUHI >=5 °C diagnostic: {d["rows"]} cells, MAE {d["mae"]:.3f} °C, bias {d["bias"]:.3f} °C. Not used for selection.',
                '',
            ]
    lines += ['## Limits', ''] + ['- ' + x for x in report['limits']]
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    main(p.parse_args())
