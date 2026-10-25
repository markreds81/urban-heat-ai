"""Rasterize the spatial-test pixels of a completed SUHI run for analysis and web display.

Reads only report.json, dataset.parquet and predictions.parquet of a run
produced by ml/suhi_ml.py; never loads model.joblib, never predicts and never
retrains. No database or HTTP dependencies.

Outputs, in a new directory:

- analytic GeoTIFFs on the run's own target grid (CRS and transform from
  report.json), float64, NoData = NaN, one per layer;
- display PNGs (RGBA, transparent outside the test pixels) nearest-neighbour
  resampled (exact transformer) to EPSG:3857 for an OpenLayers ImageStatic source;
- metadata.json with scene, CRS, units, error definition, colour scales,
  parameters, provenance and SHA-256 hashes, written last.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import shutil
import sys
import warnings
from datetime import datetime, timezone

SCHEMA_VERSION = 1
LAYERS = ('observed', 'predicted', 'error')
# Fixed published file names: the backend serves these names only.
GEOTIFF_NAMES = {'observed': 'observed_suhi_test.tif', 'predicted': 'predicted_suhi_test.tif',
                 'error': 'error_test.tif'}
PNG_NAMES = {key: f'{key}_3857.png' for key in LAYERS}
DISPLAY_CRS = 'EPSG:3857'
SUHI_UNIT = 'Celsius difference'
# Matplotlib "inferno" anchors (perceptually uniform, sequential) for SUHI;
# ColorBrewer RdBu, reversed (blue negative, red positive), for the error.
SEQUENTIAL_STOPS = ['#000004', '#1b0c41', '#4a0c6b', '#781c6d', '#a52c60',
                    '#cf4446', '#ed6925', '#fb9b06', '#fcffa4']
DIVERGING_STOPS = ['#2166ac', '#4393c3', '#92c5de', '#d1e5f0', '#f7f7f7',
                   '#fddbc7', '#f4a582', '#d6604d', '#b2182b']


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_verified_run(run_dir):
    """Return (report, test frame) after checking hashes, association and grid placement."""
    import numpy as np
    import pandas as pd

    run_dir = Path(run_dir)
    report = json.loads((run_dir / 'report.json').read_text())
    if report.get('status') != 'completed':
        raise ValueError('report.json does not certify a completed run')
    for name in ['dataset.parquet', 'predictions.parquet']:
        expected = report.get('outputs', {}).get(name)
        if not expected or digest(run_dir / name) != expected:
            raise ValueError(f'{name}: SHA-256 differs from report.json')
    grid = report['target_grid']
    a, b, c, d, e, f = grid['transform'][:6]
    if b or d or a <= 0 or e >= 0:
        raise ValueError('Only north-up, unrotated target grids are supported')
    height, width = grid['shape']

    dataset = pd.read_parquet(run_dir / 'dataset.parquet',
                              columns=['pkid', 'row', 'col', 'x', 'y', 'suhi', 'split',
                                       'scene_product_id', 'observed_at', 'rural_reference'])
    predictions = pd.read_parquet(run_dir / 'predictions.parquet', columns=['pkid', 'suhi', 'random_forest'])
    for label, frame in [('dataset', dataset), ('predictions', predictions)]:
        if not frame['pkid'].is_unique:
            raise ValueError(f'{label}: pkid is not unique')
    if set(dataset['scene_product_id'].unique()) != {report['scene_product_id']}:
        raise ValueError('dataset scene_product_id differs from report.json')
    if dataset['observed_at'].nunique() != 1:
        raise ValueError('dataset holds more than one acquisition instant')
    test = dataset[dataset['split'] == 'test']
    if len(test) != report['counts']['test'] or len(predictions) != len(test):
        raise ValueError('test and prediction counts differ from report.json')
    merged = test.merge(predictions, on='pkid', how='outer', suffixes=('', '_saved'), indicator=True)
    if not (merged['_merge'] == 'both').all():
        raise ValueError('predictions and test pixels are not in one-to-one correspondence')
    if not np.array_equal(merged['suhi'].to_numpy(), merged['suhi_saved'].to_numpy()):
        raise ValueError('saved prediction targets differ from dataset SUHI')
    if not np.isfinite(merged[['suhi', 'random_forest']].to_numpy()).all():
        raise ValueError('non-finite SUHI or prediction values')

    # Pixel centres -> local grid indices; row/col in the dataset are full-scene indices.
    local_col = (merged['x'].to_numpy() - c) / a - 0.5
    local_row = (merged['y'].to_numpy() - f) / e - 0.5
    if not (np.allclose(local_col, np.round(local_col), atol=1e-6) and
            np.allclose(local_row, np.round(local_row), atol=1e-6)):
        raise ValueError('x/y are not pixel centres of the report grid')
    merged['local_row'] = np.round(local_row).astype('int64')
    merged['local_col'] = np.round(local_col).astype('int64')
    offsets = {'row': np.unique(merged['row'] - merged['local_row']),
               'col': np.unique(merged['col'] - merged['local_col'])}
    if any(len(v) != 1 for v in offsets.values()):
        raise ValueError('row/col offset from the report grid is not constant')
    if (merged['local_row'].min() < 0 or merged['local_col'].min() < 0 or
            merged['local_row'].max() >= height or merged['local_col'].max() >= width):
        raise ValueError('test pixels fall outside the report grid')
    if merged.duplicated(['local_row', 'local_col']).any():
        raise ValueError('more than one test sample per grid cell')

    # The saved predictions must be those the report evaluated.
    residual = merged['random_forest'].to_numpy() - merged['suhi'].to_numpy()
    expected = report['metrics']['random_forest']
    checks = {'mae': float(np.mean(np.abs(residual))), 'rmse': float(np.sqrt(np.mean(residual ** 2)))}
    for key, value in checks.items():
        if not math.isclose(value, expected[key], rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError(f'random_forest {key} recomputed from predictions differs from report.json')
    merged.attrs['scene_offset'] = {k: int(v[0]) for k, v in offsets.items()}
    return report, merged


def colour_ramp(stops, values, low, high):
    """Linear sRGB interpolation between equally spaced hex stops; values beyond [low, high] saturate."""
    import numpy as np

    rgb = np.array([[int(s[i:i + 2], 16) for i in (1, 3, 5)] for s in stops], dtype='float64')
    position = np.clip((values - low) / (high - low), 0, 1) * (len(stops) - 1)
    index = np.minimum(np.floor(position).astype('int64'), len(stops) - 2)
    weight = (position - index)[..., None]
    return np.round(rgb[index] * (1 - weight) + rgb[index + 1] * weight).astype('uint8')


def scale_summary(values, low, high):
    return {'min': low, 'max': high,
            'saturated_below': int((values < low).sum()), 'saturated_above': int((values > high).sum())}


def export(run_dir, output, saturation_percentile=98.0, display_oversampling=2):
    import numpy as np
    import rasterio as rio
    from affine import Affine
    from rasterio.crs import CRS
    from rasterio.transform import array_bounds
    from rasterio.warp import calculate_default_transform, reproject, Resampling, transform_bounds

    if not 50 < saturation_percentile <= 100:
        raise ValueError('saturation percentile must be in (50, 100]')
    if not isinstance(display_oversampling, int) or not 1 <= display_oversampling <= 4:
        raise ValueError('display oversampling must be an integer between 1 and 4')
    run_dir, output = Path(run_dir).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError(f'output already exists: {output.name}')
    if output == run_dir or run_dir in output.parents:
        raise ValueError('output must not be inside the run directory')
    report, test = load_verified_run(run_dir)
    grid = report['target_grid']
    crs = CRS.from_user_input(grid['crs'])
    transform = Affine(*grid['transform'][:6])
    height, width = grid['shape']

    values = {'observed': test['suhi'].to_numpy(),
              'predicted': test['random_forest'].to_numpy()}
    values['error'] = values['predicted'] - values['observed']  # predicted − observed
    rows, cols = test['local_row'].to_numpy(), test['local_col'].to_numpy()
    rasters = {}
    for key in LAYERS:
        raster = np.full((height, width), np.nan, dtype='float64')
        raster[rows, cols] = values[key]
        rasters[key] = raster

    # Shared limits for observed and predicted SUHI; symmetric limits for the error.
    both = np.concatenate([values['observed'], values['predicted']])
    low_p = 100 - saturation_percentile
    suhi_low, suhi_high = (float(v) for v in np.percentile(both, [low_p, saturation_percentile]))
    error_limit = float(np.percentile(np.abs(values['error']), saturation_percentile))
    if not suhi_high > suhi_low or not error_limit > 0:
        raise ValueError('degenerate colour limits')
    scales = {'observed': ('sequential', SEQUENTIAL_STOPS, suhi_low, suhi_high),
              'predicted': ('sequential', SEQUENTIAL_STOPS, suhi_low, suhi_high),
              'error': ('diverging', DIVERGING_STOPS, -error_limit, error_limit)}

    bounds = array_bounds(height, width, transform)  # (west, south, east, north) in grid CRS
    default, _, _ = calculate_default_transform(crs, DISPLAY_CRS, width, height, *bounds)
    resolution = default.a / display_oversampling
    west, south, east, north = transform_bounds(crs, DISPLAY_CRS, *bounds, densify_pts=21)
    display_width, display_height = math.ceil((east - west) / resolution), math.ceil((north - south) / resolution)
    display_transform = Affine(resolution, 0, west, 0, -resolution, north)
    display_extent = list(array_bounds(display_height, display_width, display_transform))

    staging = output.with_name(f'.{output.name}.partial')
    if staging.exists():
        raise ValueError(f'stale partial export exists: {staging.name}; inspect and remove it')
    staging.mkdir(parents=True)
    layers, display_masks = {}, {}
    try:
        for key in LAYERS:
            kind, stops, low, high = scales[key]
            with rio.open(staging / GEOTIFF_NAMES[key], 'w', driver='GTiff', width=width, height=height,
                          count=1, dtype='float64', crs=crs, transform=transform, nodata=float('nan'),
                          compress='deflate', predictor=3, tiled=True) as dst:
                dst.write(rasters[key], 1)
                dst.set_band_description(1, {'observed': 'Observed SUHI (Landsat-derived), spatial test pixels',
                                             'predicted': 'Predicted SUHI (Random Forest), spatial test pixels',
                                             'error': 'Model error: predicted minus observed SUHI'}[key])
                dst.set_band_unit(1, SUHI_UNIT)
                dst.update_tags(scene_product_id=report['scene_product_id'],
                                scene_date=report['config']['scene_date'], unit=SUHI_UNIT,
                                coverage='spatial test pixels only; NaN elsewhere')
            display = np.full((display_height, display_width), np.nan, dtype='float64')
            reproject(rasters[key], display, src_transform=transform, src_crs=crs, src_nodata=np.nan,
                      dst_transform=display_transform, dst_crs=DISPLAY_CRS, dst_nodata=np.nan,
                      resampling=Resampling.nearest, tolerance=0)  # exact transform, no approximation
            finite = np.isfinite(display)
            display_masks[key] = finite
            rgba = np.zeros((4, display_height, display_width), dtype='uint8')
            rgba[:3, finite] = colour_ramp(stops, display[finite], low, high).T
            rgba[3, finite] = 255  # NoData stays fully transparent, never colour-mapped as 0
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', rio.errors.NotGeoreferencedWarning)
                with rio.open(staging / PNG_NAMES[key], 'w', driver='PNG', width=display_width,
                              height=display_height, count=4, dtype='uint8') as dst:
                    dst.write(rgba)
            finite_values = values[key]
            layers[key] = {
                'geotiff': GEOTIFF_NAMES[key], 'png': PNG_NAMES[key],
                'geotiff_sha256': digest(staging / GEOTIFF_NAMES[key]),
                'png_sha256': digest(staging / PNG_NAMES[key]),
                'unit': SUHI_UNIT, 'pixel_count': int(len(finite_values)),
                'display_pixel_count': int(finite.sum()),
                'statistics': {'min': float(finite_values.min()), 'max': float(finite_values.max()),
                               'mean': float(finite_values.mean())},
                'colour_scale': {'kind': kind, 'stops': stops, 'interpolation': 'linear sRGB',
                                 'percentile': saturation_percentile,
                                 **scale_summary(finite_values, low, high)},
            }
        if not (np.array_equal(display_masks['observed'], display_masks['predicted']) and
                np.array_equal(display_masks['observed'], display_masks['error'])):
            raise ValueError('display masks differ between layers')
        geographic = transform_bounds(crs, 'EPSG:4326', *bounds, densify_pts=21)
        metadata = {
            'schema_version': SCHEMA_VERSION, 'status': 'completed',
            'created_at': datetime.now(timezone.utc).isoformat(),
            'experiment': {'run': run_dir.name, 'scene_product_id': report['scene_product_id'],
                           'scene_date': report['config']['scene_date'],
                           'acquired_at': test['observed_at'].iloc[0].isoformat(),
                           'model': 'RandomForestRegressor', 'split': 'spatial test (block holdout)',
                           'rural_reference': report['rural_reference'], 'rural_reference_unit': 'Celsius',
                           'test_pixel_count': int(len(test)),
                           'metrics_spatial_test': report['metrics'],
                           'limitations': report['limitations'] + [
                               'Only spatial-test pixels are rasterized; no full-scene prediction was made.',
                               'Display PNGs are nearest-neighbour resampled colour renderings, not analytic data.']},
            'definitions': {
                'observed': 'SUHI derived from Landsat Collection 2 L2SP surface temperature: '
                            'LST minus the median LST of valid rural reference pixels. Not air temperature.',
                'predicted': 'SUHI predicted by the run\'s Random Forest (model output), read from predictions.parquet.',
                'error': 'predicted minus observed SUHI; positive = model overestimates.'},
            'analytic_grid': {'crs': str(crs), 'transform': list(transform)[:6], 'shape': [height, width],
                              'bounds': list(bounds), 'bounds_epsg4326': list(geographic),
                              'nodata': 'NaN', 'dtype': 'float64',
                              'scene_index_offset': test.attrs['scene_offset']},
            'display': {'crs': DISPLAY_CRS, 'extent': display_extent, 'width': display_width,
                        'height': display_height, 'resolution': resolution,
                        'resampling': 'nearest', 'transformer_tolerance_pixels': 0,
                        'oversampling': display_oversampling,
                        'nodata': 'alpha 0'},
            'layers': layers,
            'parameters': {'saturation_percentile': saturation_percentile,
                           'display_oversampling': display_oversampling,
                           'colour_limits': 'observed/predicted share percentiles of their pooled test values; '
                                            'error uses ±percentile of |error|. Colours saturate beyond the '
                                            'limits; no pixel is removed or altered.'},
            'provenance': {'run_report_sha256': digest(run_dir / 'report.json'),
                           'run_created_at': report['created_at'],
                           'run_script_sha256': report['script_sha256'],
                           'run_outputs_sha256': report['outputs'],
                           'run_inputs_sha256': {k: v['sha256'] for k, v in report['inputs'].items()},
                           'model_loaded': False,
                           'exporter_sha256': digest(__file__), 'python': platform.python_version(),
                           'versions': {'numpy': np.__version__, 'rasterio': rio.__version__,
                                        'pandas': __import__('pandas').__version__}},
        }
        (staging / 'metadata.json').write_text(json.dumps(metadata, indent=2, allow_nan=False) + '\n')
        staging.rename(output)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('run', help='completed run directory (report.json, dataset.parquet, predictions.parquet)')
    parser.add_argument('--output', required=True, help='new directory; must not exist')
    parser.add_argument('--saturation-percentile', type=float, default=98.0)
    parser.add_argument('--display-oversampling', type=int, default=2)
    args = parser.parse_args()
    try:
        metadata = export(args.run, args.output, args.saturation_percentile, args.display_oversampling)
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({'status': 'blocked', 'error': str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({'status': metadata['status'], 'test_pixels': metadata['experiment']['test_pixel_count'],
                      'display': {k: metadata['display'][k] for k in ['crs', 'width', 'height', 'extent']},
                      'colour_limits': {k: [v['colour_scale']['min'], v['colour_scale']['max']]
                                        for k, v in metadata['layers'].items()}}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
