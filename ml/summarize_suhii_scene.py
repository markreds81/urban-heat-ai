"""Observed urban/rural mean contrast; independent of ML train/test selection."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import rasterio as rio
from affine import Affine
from rasterio.warp import reproject, Resampling
from rasterio.windows import from_bounds
from suhi_ml import digest, metadata


def summarize(lst, valid, urban_fraction, rural_fraction, threshold, minimum=100):
    """Equal-area target cells; missing temperatures are never zero filled."""
    urban = np.isfinite(urban_fraction) & (urban_fraction >= threshold)
    rural = np.isfinite(rural_fraction) & (rural_fraction >= threshold)
    if np.any(urban & rural):
        raise ValueError('Urban and rural candidates overlap')
    result = {'fraction_threshold': threshold}
    for label, candidates in [('urban', urban), ('rural', rural)]:
        selected = candidates & valid & np.isfinite(lst)
        count, total = int(selected.sum()), int(candidates.sum())
        if count < minimum:
            raise ValueError(f'{label}: insufficient valid cells ({count})')
        values = lst[selected]
        result[label] = {'candidate_cells': total, 'valid_cells': count,
                         'valid_fraction': count / total,
                         'mean': float(values.mean()), 'median': float(np.median(values)),
                         'std': float(values.std()), 'q10': float(np.quantile(values, .1)),
                         'q90': float(np.quantile(values, .9))}
    result['suhii'] = result['urban']['mean'] - result['rural']['mean']
    return result


def run(run_dir, output):
    run_dir, output = Path(run_dir).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError('Output directory already exists')
    report_path = run_dir / 'report.json'
    report = json.loads(report_path.read_text())
    if report['status'] != 'completed':
        raise ValueError('Require completed source run')
    roles = ['worldcover', 'rural_mask', 'st_b10', 'qa_pixel', 'qa_radsat', 'st_qa', 'mtl']
    paths = {}
    for role in roles:
        asset = report['inputs'][role]
        path = Path(asset['path'])
        if digest(path) != asset['sha256']:
            raise ValueError(f'Input fingerprint mismatch: {role}')
        paths[role] = path
    cfg, grid = report['config'], report['target_grid']
    transform = Affine(*grid['transform'][:6])
    shape = tuple(grid['shape'])
    crs = rio.crs.CRS.from_string(grid['crs'])
    bounds = rio.transform.array_bounds(*shape, transform)
    with rio.open(paths['st_b10']) as src:
        window = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
        if src.window_transform(window) != transform or (int(window.height), int(window.width)) != shape:
            raise ValueError('Saved target grid does not match original LST')
        signature = (src.crs, src.transform, src.shape)
        raw = src.read(1, window=window, masked=True)
    bands = []
    for role in ['qa_pixel', 'qa_radsat', 'st_qa']:
        with rio.open(paths[role]) as src:
            if (src.crs, src.transform, src.shape) != signature:
                raise ValueError(f'QA grid mismatch: {role}')
            bands.append(src.read(1, window=window, masked=True))
    qa, sat, uncertainty = bands
    valid = np.ones(shape, dtype=bool)
    for band in [raw, *bands]:
        valid &= ~np.ma.getmaskarray(band)
    valid &= (raw.data > 0) & ((qa.data & 63) == 0) & ((qa.data & 128) == 0) & (sat.data == 0)
    valid &= (uncertainty.data > 0) & (uncertainty.data * .01 <= cfg['max_st_uncertainty'])
    lst = raw.data.astype('float64') * .00341802 + 149 - 273.15

    def fraction(role, selected):
        with rio.open(paths[role]) as src:
            values = src.read(1, masked=True).astype('float32').filled(np.nan)
            if role == 'worldcover':
                values[values == 0] = np.nan
            elif not np.isin(values[np.isfinite(values)], [0, 1]).all():
                raise ValueError('Rural mask must be binary')
            binary = np.where(np.isfinite(values), (values == selected).astype('float32'), np.nan)
            dest = np.full(shape, np.nan, dtype='float32')
            reproject(binary, dest, src_transform=src.transform, src_crs=src.crs,
                      src_nodata=np.nan, dst_transform=transform, dst_crs=crs,
                      dst_nodata=np.nan, resampling=Resampling.average)
            coverage = np.zeros(shape, dtype='float32')
            reproject(np.pad(np.isfinite(binary).astype('float32'), 1), coverage,
                      src_transform=src.transform * Affine.translation(-1, -1), src_crs=src.crs,
                      dst_transform=transform, dst_crs=crs, resampling=Resampling.average)
            dest[coverage < cfg['min_feature_coverage']] = np.nan
            return dest

    urban, rural = fraction('worldcover', 50), fraction('rural_mask', 1)
    scenarios = [summarize(lst, valid, urban, rural, threshold, cfg['min_rural_pixels'])
                 for threshold in [.5, .9, .95]]
    primary = scenarios[-1]
    if primary['rural']['valid_cells'] != report['counts']['valid_rural'] or not np.isclose(
            primary['rural']['median'], report['rural_reference'], rtol=0, atol=1e-9):
        raise ValueError('Rural selection differs from original run')
    if int(valid.sum()) != report['counts']['valid_lst']:
        raise ValueError('QA valid count differs from original run')
    mtl = metadata(paths['mtl'])
    result = {'status': 'completed', 'created_at': datetime.now(timezone.utc).isoformat(),
              'scene_product_id': report['scene_product_id'],
              'observed_at_original': mtl['DATE_ACQUIRED'] + 'T' + mtl['SCENE_CENTER_TIME'],
              'definition': 'SUHII = mean observed urban LST - mean observed rural LST',
              'units': {'lst': 'Celsius', 'suhii': 'Celsius difference', 'fractions': 'dimensionless'},
              'urban_definition': 'WorldCover 2021 built-up class 50 within saved target extent; not a municipal or morphological city boundary',
              'rural_definition': 'Existing elevation-filtered rural mask, unchanged',
              'target_grid': grid, 'qa': {'max_st_uncertainty': cfg['max_st_uncertainty'],
              'excluded_qa_pixel_bits': [0, 1, 2, 3, 4, 5, 7], 'qa_radsat_required': 0,
              'positive_st_qa_required': True},
              'min_feature_coverage': cfg['min_feature_coverage'], 'primary': primary,
              'sensitivity': scenarios, 'previous_rural_median': report['rural_reference'],
              'source_report': {'path': str(report_path), 'sha256': digest(report_path)},
              'inputs': {role: report['inputs'][role] for role in roles},
              'script_sha256': digest(__file__),
              'versions': {'numpy': np.__version__, 'rasterio': rio.__version__},
              'limitations': ['One scene: no temporal generalization.',
              'Observed QA-valid subsets only; missing cells may bias spatial means.',
              'Built-up surface proxy is not a validated city-wide urban mask.',
              'Rural cropland/elevation selection can drive negative contrasts; not air temperature.',
              'WorldCover reference year 2021 differs from Landsat acquisition 2026.',
              'Equal weights on equal-area UTM grid cells; no fractional land-cover weighting.',
              '30 m delivered grid does not imply independent 30 m thermal measurements.',
              'No retraining or full-scene model prediction; previous ML target unchanged.']}
    # Recheck fingerprints before exporting, so concurrent source edits fail explicitly.
    for role, path in paths.items():
        if digest(path) != report['inputs'][role]['sha256']:
            raise ValueError(f'Input changed during processing: {role}')
    output.mkdir(parents=True, exist_ok=False)
    with (output / 'sensitivity.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['fraction_threshold', 'group', 'candidate_cells',
                 'valid_cells', 'valid_fraction', 'mean', 'median', 'std', 'q10', 'q90', 'suhii'])
        writer.writeheader()
        for scenario in scenarios:
            for group in ['urban', 'rural']:
                writer.writerow({'fraction_threshold': scenario['fraction_threshold'], 'group': group,
                                 **scenario[group], 'suhii': scenario['suhii']})
    result['outputs'] = {'sensitivity.csv': digest(output / 'sensitivity.csv')}
    (output / 'report.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.run_dir, args.output)['primary'], indent=2))
