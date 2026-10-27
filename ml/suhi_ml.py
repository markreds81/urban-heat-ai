"""Single-scene surface heat analysis; no database or HTTP dependencies."""
from __future__ import annotations
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import sys
from datetime import date, datetime, timezone


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_config(path):
    path = Path(path).resolve()
    cfg = json.loads(path.read_text())
    for role, asset in cfg['assets'].items():
        if asset.get('path'):
            asset['path'] = str((path.parent / asset['path']).resolve())
    return cfg


def preflight(cfg):
    required = ['worldcover', 'distance_to_builtup', 'dtm', 'rural_mask',
                'st_b10', 'qa_pixel', 'qa_radsat', 'st_qa', 'mtl']
    issues = []
    for role in required:
        asset = cfg['assets'].get(role, {})
        if not asset.get('path') or not Path(asset['path']).is_file():
            issues.append(f'{role}: missing local file')
        for field in ['source', 'product_id', 'acquired_at', 'licence', 'units']:
            if not asset.get(field):
                issues.append(f'{role}: missing {field}')
    try:
        date.fromisoformat(cfg.get('scene_date', ''))
    except (ValueError, TypeError):
        issues.append('scene_date must be an ISO calendar date')
    return issues


def metadata(path):
    text = Path(path).read_text()
    result = {}
    for line in text.splitlines():
        match = re.match(r'\s*(\w+)\s*=\s*(.*?)\s*$', line)
        if match:
            result.setdefault(match[1], match[2].strip('"'))  # product contents precede L1 provenance
    return result


def run(cfg, output, *, train=True):
    import numpy as np
    import pandas as pd
    import rasterio as rio
    from rasterio.warp import reproject, Resampling, transform_bounds
    from rasterio.windows import from_bounds, Window
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.dummy import DummyRegressor
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.model_selection import GroupShuffleSplit
    from scipy.spatial import cKDTree
    import joblib

    for key in ['min_feature_coverage', 'min_rural_fraction']:
        if not 0 < cfg[key] <= 1:
            raise ValueError(f'{key} must be in (0, 1]')
    if cfg['min_rural_pixels'] < 1 or cfg['max_st_uncertainty'] <= 0:
        raise ValueError('Rural count and uncertainty thresholds must be positive')
    assets = cfg['assets']
    paths = {k: v['path'] for k, v in assets.items()}
    mtl = metadata(paths['mtl'])
    if (mtl.get('DATE_ACQUIRED') != cfg['scene_date'] or
            mtl.get('PROCESSING_LEVEL') != 'L2SP' or
            mtl.get('COLLECTION_NUMBER') != '02' or
            mtl.get('SPACECRAFT_ID') not in ['LANDSAT_8', 'LANDSAT_9']):
        raise ValueError('MTL must identify Landsat 8/9 Collection 2 L2SP on scene_date')
    product = mtl['LANDSAT_PRODUCT_ID']
    for role, suffix in [('st_b10', 'ST_B10'), ('qa_pixel', 'QA_PIXEL'),
                         ('qa_radsat', 'QA_RADSAT'), ('st_qa', 'ST_QA')]:
        if Path(paths[role]).name != f'{product}_{suffix}.TIF':
            raise ValueError(f'{role}: require original product filename matching MTL')
        if assets[role]['product_id'] != product:
            raise ValueError(f'{role}: product_id does not match MTL')
    for role, expected in [('worldcover', 'class_code'), ('rural_mask', 'binary'),
                           ('dtm', 'metre'), ('distance_to_builtup', 'metre'),
                           ('st_b10', 'DN'), ('qa_pixel', 'bitmask'),
                           ('qa_radsat', 'bitmask'), ('st_qa', 'DN')]:
        if assets[role]['units'] != expected:
            raise ValueError(f'{role}: expected units {expected}')
    with rio.open(paths['worldcover']) as wc, rio.open(paths['dtm']) as dtm:
        if wc.crs != rio.crs.CRS.from_epsg(3003):
            raise ValueError('WorldCover must be EPSG:3003')
        if (dtm.width, dtm.height) != tuple(cfg.get('expected_dtm_shape', [3976, 3151])):
            raise ValueError('DTM dimensions differ from declared aligned grid')
        if (dtm.crs, dtm.transform, dtm.shape) != (wc.crs, wc.transform, wc.shape):
            raise ValueError('DTM and WorldCover are not exactly aligned')
        bounds, feature_crs = wc.bounds, wc.crs
    with rio.open(paths['st_b10']) as src:
        if not src.crs or not src.crs.is_projected or src.crs.linear_units != 'metre':
            raise ValueError('LST grid must use a projected metric CRS')
        if src.transform.b or src.transform.d:
            raise ValueError('Rotated LST grids are unsupported')
        extent = transform_bounds(feature_crs, src.crs, *bounds, densify_pts=21)
        requested = from_bounds(*extent, transform=src.transform)
        c0, r0 = int(np.floor(requested.col_off)), int(np.floor(requested.row_off))
        c1 = int(np.ceil(requested.col_off + requested.width))
        r1 = int(np.ceil(requested.row_off + requested.height))
        window = Window(c0, r0, c1-c0, r1-r0).intersection(Window(0, 0, src.width, src.height))
        target_transform = src.window_transform(window)
        target_crs, target_shape = src.crs, (int(window.height), int(window.width))
        signature = (src.crs, src.transform, src.shape)
        raw = src.read(1, window=window, masked=True)
    def scene_band(role):
        with rio.open(paths[role]) as src:
            if (src.crs, src.transform, src.shape) != signature:
                raise ValueError(f'{role}: QA grid differs from LST; refusing resampled QA')
            return src.read(1, window=window, masked=True)
    qa, sat, uncertainty = [scene_band(k) for k in ['qa_pixel', 'qa_radsat', 'st_qa']]
    valid = ~(np.ma.getmaskarray(raw) | np.ma.getmaskarray(qa) |
              np.ma.getmaskarray(sat) | np.ma.getmaskarray(uncertainty))
    valid &= (raw.data > 0) & ((qa.data & 63) == 0) & (sat.data == 0)
    valid &= (qa.data & (1 << 7)) == 0  # exclude water for land-surface analysis
    valid &= (uncertainty.data > 0) & (uncertainty.data * .01 <= cfg['max_st_uncertainty'])
    lst = raw.data.astype('float64') * .00341802 + 149.0 - 273.15

    def aggregate(role, resampling, selected=None):
        with rio.open(paths[role]) as src:
            data = src.read(1, masked=True).astype('float32').filled(np.nan)
            if role == 'worldcover':
                data[data == 0] = np.nan  # source encodes 0 as no class without nodata metadata
            if role == 'rural_mask' and not np.isin(data[np.isfinite(data)], [0, 1]).all():
                raise ValueError('Rural mask must be binary')
            if selected is not None:
                data = np.where(np.isfinite(data), (data == selected).astype('float32'), np.nan)
            dest = np.full(target_shape, np.nan, dtype='float32')
            reproject(data, dest, src_transform=src.transform, src_crs=src.crs,
                      src_nodata=np.nan, dst_transform=target_transform,
                      dst_crs=target_crs, dst_nodata=np.nan, resampling=resampling)
            # Zero coverage is retained; nodata is never silently interpolated into features.
            coverage = np.zeros(target_shape, dtype='float32')
            from affine import Affine
            reproject(np.pad(np.isfinite(data).astype('float32'), 1), coverage,
                      src_transform=Affine(src.transform.a, src.transform.b, src.transform.c-src.transform.a-src.transform.b,
                                           src.transform.d, src.transform.e, src.transform.f-src.transform.d-src.transform.e), src_crs=src.crs,
                      dst_transform=target_transform, dst_crs=target_crs,
                      resampling=Resampling.average)
            dest[coverage < cfg['min_feature_coverage']] = np.nan
            return dest
    rural = aggregate('rural_mask', Resampling.average, 1)
    rural_pixels = valid & np.isfinite(rural) & (rural >= cfg['min_rural_fraction'])
    if rural_pixels.sum() < cfg['min_rural_pixels']:
        raise ValueError(f'Insufficient valid rural pixels: {rural_pixels.sum()}')
    reference = float(np.median(lst[rural_pixels]))
    features = {k: aggregate(k, Resampling.average) for k in ['dtm', 'distance_to_builtup']}
    for code in [10,20,30,40,50,60,70,80,90,95,100]:
        features[f'cover_{code}'] = aggregate('worldcover', Resampling.average, code)
    keep = valid.copy()
    for values in features.values():
        keep &= np.isfinite(values)
    row, col = np.where(keep)
    if len(row) < 30:
        raise ValueError('Fewer than 30 complete valid samples')
    x, y = rio.transform.xy(target_transform, row, col)
    frame = pd.DataFrame({k: a[keep] for k, a in features.items()})
    frame.insert(0, 'pkid', np.arange(1, len(row)+1, dtype='int64'))
    frame['scene_product_id'] = product
    frame['observed_at'] = pd.to_datetime(cfg['scene_date'] + 'T' + mtl['SCENE_CENTER_TIME'], utc=True)
    frame['row'], frame['col'] = row + int(window.row_off), col + int(window.col_off)
    frame['x'], frame['y'] = x, y
    frame['lst'], frame['suhi'] = lst[keep], lst[keep] - reference
    frame['rural_fraction'] = rural[keep]
    frame['rural_reference'] = reference
    if not train:
        output = Path(output).resolve()
        output.mkdir(parents=True, exist_ok=False)
        frame.to_parquet(output/'dataset.parquet', index=False)
        report = {'status': 'completed', 'mode': 'dataset_only',
                  'scene_product_id': product, 'config': cfg,
                  'created_at': datetime.now(timezone.utc).isoformat(),
                  'script_sha256': digest(__file__), 'python': platform.python_version(),
                  'versions': {k: importlib.metadata.version(k) for k in ['numpy','pandas','rasterio','pyarrow']},
                  'inputs': {k: {'path': p, 'sha256': digest(p)} for k,p in paths.items()},
                  'target_grid': {'crs': str(target_crs), 'transform': list(target_transform), 'shape': target_shape},
                  'counts': {'valid_lst': int(valid.sum()), 'valid_rural': int(rural_pixels.sum()), 'samples': len(frame)},
                  'rural_reference': reference,
                  'units': {'lst': 'Celsius', 'suhi': 'Celsius difference', 'dtm': 'metre',
                            'distance_to_builtup': 'metre', 'cover_*': 'fraction'},
                  'target_definition': 'suhi = observed LST minus scene rural median; not aggregate SUHII',
                  'limitations': ['Single scene does not demonstrate temporal generalization.',
                                  'No train/test split or model fit in dataset-only mode.',
                                  'Rural reference uses observed temperatures across the scene.'],
                  'outputs': {'dataset.parquet': digest(output/'dataset.parquet')}}
        (output/'report.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
        return report
    block = cfg['block_size']
    if block <= 0 or cfg['buffer_distance'] < 0:
        raise ValueError('Invalid spatial split distances')
    bx, by = np.floor(np.array(x)/block).astype(int), np.floor(np.array(y)/block).astype(int)
    groups = np.array([f'{a}:{b}' for a,b in zip(bx,by)])
    if len(np.unique(groups)) < 5:
        raise ValueError('Need at least five occupied spatial blocks')
    train, test = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=cfg['seed']).split(frame, groups=groups))
    coords = frame[['x','y']].to_numpy()
    distances = cKDTree(coords[test]).query(coords[train])[0]
    train = train[distances > cfg['buffer_distance']]
    if min(len(train), len(test)) < 10:
        raise ValueError('Insufficient samples after spatial buffer')
    frame['spatial_block'] = groups
    frame['split'] = 'buffer'
    frame.loc[train,'split'], frame.loc[test,'split'] = 'train', 'test'
    fitted = train
    cap = cfg.get('max_training_samples', 20000)
    if not isinstance(cap, int) or cap < 10:
        raise ValueError('max_training_samples must be an integer >= 10')
    if len(train) > cap:
        fitted = np.sort(np.random.default_rng(cfg['seed']).choice(train, cap, replace=False))
    frame['fit_sample'] = False
    frame.loc[fitted, 'fit_sample'] = True
    columns = list(features)
    X, target = frame[columns], frame['suhi']
    models = {'baseline': DummyRegressor(strategy='median'),
              'random_forest': RandomForestRegressor(n_estimators=200, min_samples_leaf=5,
                                                     random_state=cfg['seed'], n_jobs=1)}
    metrics = {}
    predictions = frame.loc[test, ['pkid','suhi']].copy()
    for key, model in models.items():
        model.fit(X.iloc[fitted], target.iloc[fitted])
        predicted = model.predict(X.iloc[test])
        predictions[key] = predicted
        metrics[key] = {'mae': float(mean_absolute_error(target.iloc[test], predicted)),
                        'rmse': float(np.sqrt(mean_squared_error(target.iloc[test], predicted))),
                        'r2': float(r2_score(target.iloc[test], predicted))}
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    frame.to_parquet(output/'dataset.parquet', index=False)
    predictions.to_parquet(output/'predictions.parquet', index=False)
    joblib.dump({'model': models['random_forest'], 'features': columns}, output/'model.joblib')
    report = {'status': 'completed', 'scene_product_id': product, 'config': cfg,
              'created_at': datetime.now(timezone.utc).isoformat(),
              'script_sha256': digest(__file__), 'python': platform.python_version(),
              'versions': {k: importlib.metadata.version(k) for k in
                           ['numpy','pandas','rasterio','pyarrow','scikit-learn','scipy','joblib']},
              'inputs': {k: {'path': p, 'sha256': digest(p)} for k,p in paths.items()},
              'target_grid': {'crs': str(target_crs), 'transform': list(target_transform), 'shape': target_shape},
              'units': {'lst': 'Celsius', 'suhi': 'Celsius difference', 'dtm': 'metre',
                        'distance_to_builtup': 'metre', 'cover_*': 'fraction'},
              'counts': {'valid_lst': int(valid.sum()), 'valid_rural': int(rural_pixels.sum()),
                         'samples': len(frame), 'train': len(train), 'fitted': len(fitted), 'test': len(test),
                         'buffer': int((frame['split']=='buffer').sum())},
              'rural_reference': reference, 'metrics': metrics,
              'feature_importance': dict(zip(columns, models['random_forest'].feature_importances_.tolist())),
              'limitations': ['Single-scene spatial holdout does not demonstrate temporal generalization.',
                             'Rural reference uses all valid rural pixels of the scene, including holdout areas; scene-relative diagnostic, not prospective forecasting.',
                             'Landsat thermal information is coarser than its delivered 30 m grid.',
                             'Rural-mask definition and land-cover vintage require scientific review.'],
              'outputs': {p.name: digest(p) for p in output.iterdir()}}
    (output/'report.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config')
    parser.add_argument('--output')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--dataset-only', action='store_true')
    args = parser.parse_args()
    cfg = load_config(args.config)
    issues = preflight(cfg)
    if issues or args.check:
        print(json.dumps({'status': 'blocked' if issues else 'ready_for_raster_validation', 'issues': issues}, indent=2))
        return 2 if issues else 0
    if not args.output:
        parser.error('--output required for processing; directory must not exist')
    try:
        report = run(cfg, args.output, train=not args.dataset_only)
    except (ValueError, OSError, KeyError, ImportError) as exc:
        print(json.dumps({'status': 'blocked', 'error': str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({'status': report['status'], 'counts': report['counts'], 'metrics': report.get('metrics', {})}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
