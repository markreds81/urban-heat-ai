"""Input contract of the direct SUHI model (exploratory, thesis section 7.1)."""

import numpy as np

VERSION = 'SUHI-20261108'
CLASSES = [10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]
STATIC = ['elevation', 'builtup_distance'] + [f'landcover_{v}' for v in CLASSES]
SPECTRAL = ['b03', 'b04', 'b08', 'b11', 'b12', 'ndvi', 'ndmi', 'vegetation_fraction']
WEATHER = [
    'air_temperature',
    'relative_humidity',
    'weather_age',
    'weather_distance',
    'network_aq',
    'network_itis',
    'network_skytel',
]
CORE = (
    STATIC
    + SPECTRAL
    + ['slstr_temperature', 'slstr_age', 'slstr_distance']
    + WEATHER
    + ['season_sin', 'season_cos']
)
SIR = ['sir_air_temperature', 'sir_relative_humidity', 'sir_age', 'sir_distance']
POLICY = dict(
    target='SUHI = observed Landsat cell LST minus same-acquisition rural area-weighted mean',
    domain='Arezzo municipality only; adopted QGIS rural reference',
    cell_size=100,
    rural_coverage=0.8,
    rural_cell_purity=0.8,
    target_coverage=0.8,
    s2_coverage=0.8,
    static_coverage=0.8,
    temperature_uncertainty=3.0,
    s2_max_age=72 * 3600,
    slstr_max_age=3600,
    slstr_time_guard=60,
    slstr_distance=1500.0,
    weather_max_age=1800,
    weather_distance=5000.0,
    sir_distance=30000.0,
    missing_inputs='No imputation or NaN handling. Every declared input must be finite; otherwise no prediction.',
    quality_note='3 K is a provisional study screening rule following the availability audit, not a universal sensor recommendation or a performance-tuned threshold.',
    slstr_role='Auxiliary predictor at native centres; never a rural-reference truth or fabricated 1 km footprint',
    optional_sources='SIR is required by a separately named extended contract only; it is not a fallback for urban weather',
    core_features=CORE,
    sir_extra_features=SIR,
)


def warp_mean(array, transform, srid, bounds, shape, nodata=None):
    """Area-average resampling onto the fixed 100 m EPSG:32632 grid.

    GDAL warp (average) through rasterio; the destination starts at 0
    (GDAL INIT_DEST=0). Verified bit-identical to the former osgeo gdal.Warp
    call on synthetic arrays and on the static rasters of the study area.
    """
    from affine import Affine
    from rasterio.crs import CRS
    from rasterio.transform import from_bounds
    from rasterio.warp import Resampling, reproject

    a = np.asarray(array, dtype='float32')
    destination = np.zeros((shape[0], shape[1]), dtype='float32')
    reproject(
        a,
        destination,
        src_transform=Affine.from_gdal(*transform),
        src_crs=CRS.from_epsg(srid),
        src_nodata=nodata,
        dst_transform=from_bounds(*bounds, shape[1], shape[0]),
        dst_crs=CRS.from_epsg(32632),
        dst_nodata=nodata,
        resampling=Resampling.average,
        init_dest_nodata=False,
        num_threads=2,
    )
    return destination


def source_array(rows, values, resolution, origin, srid, bounds, shape):
    """Georeferenced sparse native samples padded with known-zero validity."""
    rows = np.asarray(rows, dtype='int32')
    minrow, mincol = rows.min(axis=0) - 16
    maxrow, maxcol = rows.max(axis=0) + 16
    a = np.full((maxrow - minrow + 1, maxcol - mincol + 1), -9999.0, dtype='float32')
    iy = rows[:, 0] - minrow
    ix = rows[:, 1] - mincol
    v = np.asarray(values, dtype='float32')
    valid = np.isfinite(v)
    a[iy[valid], ix[valid]] = v[valid]
    transform = (
        origin[0] + mincol * resolution,
        resolution,
        0,
        origin[1] - minrow * resolution,
        0,
        -resolution,
    )
    average = warp_mean(a, transform, srid, bounds, shape, -9999.0)
    coverage = warp_mean(
        (a != -9999).astype('float32'), transform, srid, bounds, shape, None
    )
    average[average == -9999.0] = np.nan
    return average, coverage


def complete(frame, features):
    return np.isfinite(frame[features].to_numpy(dtype=float)).all(axis=1)


def predict_bundle(bundle, frame):
    if set(bundle['features']) - set(frame.columns):
        raise ValueError('Missing required predictor columns')
    if not complete(frame, bundle['features']).all():
        raise ValueError('Required predictor missing/nonfinite: no prediction')
    return bundle['estimator'].predict(frame[bundle['features']])
