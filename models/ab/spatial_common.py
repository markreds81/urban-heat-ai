"""Shared definitions for the spatial SUHI component (component A).

The agreed target SUHI(x, t) = LST(x, t) - LST_rural(t) is decomposed exactly as

    SUHI(x, t) = A(x, t) + B(t)
    A(x, t)    = LST(x, t) - median_municipality LST(t)      (this component)
    B(t)       = median_municipality LST(t) - LST_rural(t)   (scene intensity, not here)

Component A describes where a scene is warmer or cooler than the municipal
median. It does not depend on the rural reference, so it can use every scene
with enough valid Landsat coverage of the municipality. Predictors describe
the surface and the terrain only: no Landsat temperature, no meteorological
station and no rural reference value is ever a predictor.

All grids in this module are the fixed 100 m analysis grid in EPSG:32632 that
is also used by the registered static layer AREZZO_STATIC_COVARIATES_100M.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

VERSION = "SUHI-A-20261110"
GRID_SRID = 32632
CELL_SIZE = 100.0

# WorldCover 2021 classes present in the Arezzo study area. Classes 70 (snow),
# 95 (mangroves) and 100 (moss/lichen) do not occur there; the static step
# reports their municipal fraction to confirm it.
LANDCOVER_CLASSES = [10, 20, 30, 40, 50, 60, 80, 90]
ABSENT_LANDCOVER_CLASSES = [70, 95, 100]

TERRAIN_FEATURES = ["elevation", "slope", "northness", "eastness"]
LANDCOVER_FEATURES = ["builtup_distance"] + [
    f"landcover_{c}" for c in LANDCOVER_CLASSES
]
SOLAR_FEATURES = ["solar_elevation", "cos_incidence"]
SPECTRAL_FEATURES = ["ndvi", "ndbi", "mndwi", "brightness"]
CONTEXT_WINDOWS = {300: 3, 900: 9}  # window width in metres -> cells per side
CONTEXT_FEATURES = [
    f"{v}_ctx{w}" for v in ["ndvi", "ndbi", "builtup", "tree"] for w in CONTEXT_WINDOWS
] + ["water_ctx900"]
FEATURES = (
    TERRAIN_FEATURES
    + LANDCOVER_FEATURES
    + SOLAR_FEATURES
    + SPECTRAL_FEATURES
    + CONTEXT_FEATURES
)

# Optional urban covariates from ISPRA's Carta nazionale del consumo di suolo
# (10 m, EPSG:7794): shares of the 10 m pixels of each 100 m cell. They extend
# the base set only in the ablation feature sets below; FEATURES is unchanged
# so earlier runs stay reproducible.
ISPRA_FEATURES = ["consumed_soil", "buildings_share", "paved_share"] + [
    f"{v}_ctx{w}" for v in ["consumed_soil", "buildings_share"] for w in CONTEXT_WINDOWS
]
# Optional heights from the Regione Toscana DSM 2021 (1 m) minus the 10 m DTM
# (models/ab/heights.py): m above ground and m3 of volume per m2 of cell.
HEIGHT_FEATURES = ["surface_height", "building_volume", "tree_volume"] + [
    f"{v}_ctx{w}" for v in ["building_volume", "tree_volume"] for w in CONTEXT_WINDOWS
]
FEATURE_SETS = {
    "base": FEATURES,
    "ispra": FEATURES + ISPRA_FEATURES,
    "heights": FEATURES + HEIGHT_FEATURES,
}

# Official legend of the 2025 edition (Legenda_QGIS_2025_v8.qml); 255 is NoData.
ISPRA_CONSUMED_CODES = [
    1,
    11,
    12,
    111,
    112,
    113,
    114,
    115,
    116,
    117,
    118,
    121,
    122,
    123,
    124,
    125,
    126,
]
ISPRA_BUILDING_CODES = [111]
ISPRA_PAVED_CODES = [112, 113, 116]
ISPRA_NODATA = 255

# Feature groups used to aggregate SHAP values for interpretation.
GROUPS = {
    "vegetation": [
        "ndvi",
        "ndvi_ctx300",
        "ndvi_ctx900",
        "tree_ctx300",
        "tree_ctx900",
        "landcover_10",
        "landcover_20",
        "landcover_30",
        "landcover_90",
    ],
    "built-up": [
        "ndbi",
        "ndbi_ctx300",
        "ndbi_ctx900",
        "builtup_ctx300",
        "builtup_ctx900",
        "landcover_50",
        "builtup_distance",
    ],
    "cropland/bare soil": ["landcover_40", "landcover_60"],
    "water": ["mndwi", "water_ctx900", "landcover_80"],
    "optical brightness": ["brightness"],
    "terrain": ["elevation", "slope", "northness", "eastness"],
    "solar geometry": ["solar_elevation", "cos_incidence"],
}

ISPRA_GROUP = {
    "soil sealing (ISPRA)": ISPRA_FEATURES,
    "heights (DSM 2021)": HEIGHT_FEATURES,
}


def groups_for(features: list[str]) -> dict[str, list[str]]:
    """SHAP/permutation groups restricted to (and covering) the given features."""
    groups = {
        g: [c for c in cols if c in features]
        for g, cols in {**GROUPS, **ISPRA_GROUP}.items()
    }
    return {g: cols for g, cols in groups.items() if cols}


# Columns that must never be predictors (target, its sources and evaluation metadata).
FORBIDDEN_PREDICTORS = {
    "target_a",
    "landsat_temperature",
    "municipal_median",
    "target_coverage",
    "urban_eval",
    "rural_temperature",
    "target_suhi",
}

POLICY = dict(
    version=VERSION,
    target="A(x,t) = Landsat cell LST(x,t) minus the median LST of valid municipal cells of the same acquisition",
    decomposition="SUHI(x,t) = A(x,t) + B(t); B(t) = municipal median minus rural reference (not modelled here)",
    grid="Fixed 100 m EPSG:32632 grid of AREZZO_STATIC_COVARIATES_100M; cells whose centre lies in the municipality",
    landsat_quality="QA clear, no fill/dilated cloud/cirrus/cloud/shadow/snow/water, ST uncertainty <= 3 K",
    label_support=0.8,
    municipal_coverage=0.8,
    s2_window_days=15,
    s2_cell_support=0.8,
    s2_scl_classes=[4, 5],
    s2_composite="Per date the extraction with the most clear 20 m pixels per cell; per-band median over dates; indices from composite bands",
    context="NaN-aware square focal means on the 100 m grid; a window needs >= 50% valid cells",
    context_min_fraction=0.5,
    static_support=0.8,
    terrain="Horn gradient on the 10 m DTM (EPSG:3003), normals rotated to true north, averaged to 100 m",
    solar="NOAA solar position at the grid centre and the acquisition time; no cast shadows",
    missing_inputs="No imputation: a row with any non-finite feature is not used and not predicted",
    features=FEATURES,
)


@dataclass(frozen=True)
class Grid:
    """North-up 100 m grid in EPSG:32632; row 0 is the northern edge."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float
    rows: int
    cols: int

    @classmethod
    def from_layer_metadata(cls, bounds, shape) -> "Grid":
        xmin, ymin, xmax, ymax = (float(v) for v in bounds)
        rows, cols = (int(v) for v in shape)
        grid = cls(xmin, ymin, xmax, ymax, rows, cols)
        if not (
            math.isclose((xmax - xmin) / CELL_SIZE, cols)
            and math.isclose((ymax - ymin) / CELL_SIZE, rows)
        ):
            raise ValueError("Static grid bounds and shape do not describe 100 m cells")
        return grid

    @property
    def transform(self):
        from rasterio.transform import from_origin

        return from_origin(self.xmin, self.ymax, CELL_SIZE, CELL_SIZE)

    @property
    def shape(self) -> tuple[int, int]:
        return self.rows, self.cols

    def cell_row(self, iy):
        """Global 100 m row number used by the static layer (floor(y / 100))."""
        return np.rint(self.ymax / CELL_SIZE - np.asarray(iy) - 1).astype(int)

    def cell_col(self, ix):
        return np.rint(self.xmin / CELL_SIZE + np.asarray(ix)).astype(int)

    def centre(self, iy, ix):
        return (
            self.xmin + (np.asarray(ix) + 0.5) * CELL_SIZE,
            self.ymax - (np.asarray(iy) + 0.5) * CELL_SIZE,
        )


def average_to_grid(values, src_transform, src_epsg, grid: Grid, nodata=-9999.0):
    """Area-average a source raster onto the analysis grid.

    Returns (mean, coverage). `mean` is NaN where no valid source pixel
    contributes; `coverage` is the fraction of the cell covered by valid source
    pixels. Source cells equal to `nodata` or non-finite are invalid.
    """
    from rasterio.crs import CRS
    from rasterio.warp import Resampling, reproject

    source = np.asarray(values, dtype="float32").copy()
    valid = np.isfinite(source) & (source != nodata)
    source[~valid] = nodata
    mean = np.full(grid.shape, nodata, dtype="float32")
    coverage = np.zeros(grid.shape, dtype="float32")
    common = dict(
        src_transform=src_transform,
        src_crs=CRS.from_epsg(src_epsg),
        dst_transform=grid.transform,
        dst_crs=CRS.from_epsg(GRID_SRID),
        resampling=Resampling.average,
    )
    reproject(source, mean, src_nodata=nodata, dst_nodata=nodata, **common)
    reproject(valid.astype("float32"), coverage, **common)
    mean[mean == nodata] = np.nan
    return mean, coverage


def class_shares_to_grid(path, grid: Grid, classes: dict[str, list[int]], nodata: int):
    """Shares of categorical 10 m classes in every analysis cell, from any CRS.

    Reads only the window of the source raster covering the grid (plus a
    margin) and area-averages 0/1 class masks onto the grid with an explicit
    reprojection. Returns ({name: share}, coverage); NoData pixels count as
    missing, so shares are relative to the valid pixels.
    """
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds

    with rasterio.open(path) as ds:
        left, bottom, right, top = transform_bounds(
            f"EPSG:{GRID_SRID}",
            ds.crs,
            grid.xmin,
            grid.ymin,
            grid.xmax,
            grid.ymax,
            densify_pts=21,
        )
        margin = 10 * max(ds.res)
        window = from_bounds(
            left - margin, bottom - margin, right + margin, top + margin, ds.transform
        )
        # Clip to the raster extent so the window transform matches the data read.
        window = (
            window.round_offsets()
            .round_lengths()
            .intersection(Window(0, 0, ds.width, ds.height))
        )
        codes = ds.read(1, window=window)
        transform = ds.window_transform(window)
        epsg = ds.crs.to_epsg()
    if epsg is None:
        raise ValueError(f"{path} has no EPSG code; refusing an implicit CRS")
    valid = codes != nodata
    shares = {}
    for name, members in classes.items():
        mask = np.where(valid, np.isin(codes, members).astype(float), np.nan)
        shares[name], _ = average_to_grid(mask, transform, epsg, grid)
    _, coverage = average_to_grid(np.where(valid, 1.0, np.nan), transform, epsg, grid)
    return shares, coverage, epsg


def focal_mean(array, size: int, min_fraction: float):
    """NaN-aware square moving average with `size` x `size` cells.

    A window needs at least `min_fraction` of its cells valid; otherwise NaN.
    Cells outside the array count as missing.
    """
    a = np.asarray(array, dtype="float64")
    valid = np.isfinite(a)
    pad = size // 2

    def window_sum(x):
        padded = np.pad(x, pad, mode="constant")
        s = np.cumsum(np.cumsum(padded, axis=0), axis=1)
        s = np.pad(s, ((1, 0), (1, 0)), mode="constant")
        return s[size:, size:] - s[:-size, size:] - s[size:, :-size] + s[:-size, :-size]

    total = window_sum(np.where(valid, a, 0.0))
    count = window_sum(valid.astype("float64"))
    result = np.full(a.shape, np.nan)
    enough = count >= min_fraction * size * size
    result[enough] = total[enough] / count[enough]
    return result


def dilate(mask, radius: int):
    """Square (Chebyshev) dilation of a boolean grid by `radius` cells."""
    return focal_mean(np.asarray(mask, dtype=float), 2 * radius + 1, 0.0) > 0


def terrain_normals(dem, resolution: float):
    """Unit surface normals from a north-up DEM with Horn's 3x3 gradient.

    Returns (east, north, up) components in the raster grid frame. Edge cells
    and cells next to missing elevation are NaN.
    """
    z = np.pad(
        np.asarray(dem, dtype="float64"), 1, mode="constant", constant_values=np.nan
    )
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dz_east = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * resolution)
    dz_south = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * resolution)
    dz_north = -dz_south
    norm = np.sqrt(dz_east**2 + dz_north**2 + 1.0)
    return -dz_east / norm, -dz_north / norm, 1.0 / norm


def rotate_to_true_north(east, north, true_north_grid_azimuth: float):
    """Rotate horizontal grid components into true east/north.

    `true_north_grid_azimuth` is the azimuth (degrees, clockwise) of true north
    measured in the grid frame. A grid azimuth a corresponds to true azimuth
    a - theta.
    """
    t = math.radians(true_north_grid_azimuth)
    return east * math.cos(t) - north * math.sin(t), north * math.cos(
        t
    ) + east * math.sin(t)


def true_north_grid_azimuth(epsg: int, lon: float, lat: float) -> float:
    """Azimuth of true north in a projected grid, measured numerically."""
    from pyproj import Transformer

    to_grid = Transformer.from_crs(4326, epsg, always_xy=True)
    x0, y0 = to_grid.transform(lon, lat)
    x1, y1 = to_grid.transform(lon, lat + 0.001)
    return math.degrees(math.atan2(x1 - x0, y1 - y0))


def solar_position(when: datetime, lon: float, lat: float) -> tuple[float, float]:
    """Solar elevation and azimuth (degrees, azimuth clockwise from true north).

    NOAA general solar position equations (Meeus); no atmospheric refraction.
    """
    when = when.astimezone(timezone.utc)
    jd = when.timestamp() / 86400.0 + 2440587.5
    jc = (jd - 2451545.0) / 36525.0
    mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    ecc = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    m = math.radians(mean_anom)
    centre = (
        math.sin(m) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(2 * m) * (0.019993 - 0.000101 * jc)
        + math.sin(3 * m) * 0.000289
    )
    omega = math.radians(125.04 - 1934.136 * jc)
    apparent_long = mean_long + centre - 0.00569 - 0.00478 * math.sin(omega)
    mean_obliquity = (
        23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    )
    obliquity = math.radians(mean_obliquity + 0.00256 * math.cos(omega))
    declination = math.asin(math.sin(obliquity) * math.sin(math.radians(apparent_long)))
    y = math.tan(obliquity / 2) ** 2
    l0 = math.radians(mean_long)
    equation_of_time = 4 * math.degrees(
        y * math.sin(2 * l0)
        - 2 * ecc * math.sin(m)
        + 4 * ecc * y * math.sin(m) * math.cos(2 * l0)
        - 0.5 * y * y * math.sin(4 * l0)
        - 1.25 * ecc * ecc * math.sin(2 * m)
    )
    minutes = when.hour * 60 + when.minute + when.second / 60 + when.microsecond / 6e7
    true_solar_time = (minutes + equation_of_time + 4 * lon) % 1440
    hour_angle = math.radians(true_solar_time / 4 - 180)
    phi = math.radians(lat)
    cos_zenith = math.sin(phi) * math.sin(declination) + math.cos(phi) * math.cos(
        declination
    ) * math.cos(hour_angle)
    zenith = math.acos(max(-1.0, min(1.0, cos_zenith)))
    cos_az = (math.sin(phi) * math.cos(zenith) - math.sin(declination)) / (
        math.cos(phi) * math.sin(zenith)
    )
    az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
    azimuth = (az + 180) % 360 if hour_angle > 0 else (540 - az) % 360
    return 90.0 - math.degrees(zenith), azimuth


def cos_incidence(east, north, up, elevation_deg: float, azimuth_deg: float):
    """Cosine of the solar incidence angle on surfaces with the given normals."""
    z = math.radians(90.0 - elevation_deg)
    a = math.radians(azimuth_deg)
    return up * math.cos(z) + math.sin(z) * (east * math.sin(a) + north * math.cos(a))


def normalized_difference(a, b):
    a = np.asarray(a, dtype="float64")
    b = np.asarray(b, dtype="float64")
    denominator = a + b
    out = np.full(np.broadcast(a, b).shape, np.nan)
    np.divide(
        a - b, denominator, out=out, where=np.isfinite(denominator) & (denominator != 0)
    )
    return out


def best_per_cell(candidates):
    """Pick, per cell, the candidate with the largest pixel count.

    `candidates` is a list of (count, values) with values shaped (bands, rows,
    cols). Ties keep the earlier candidate. Returns (count, values).
    """
    count = np.array(candidates[0][0], dtype="float64")
    values = np.array(candidates[0][1], dtype="float64")
    for other_count, other_values in candidates[1:]:
        better = other_count > count
        count = np.where(better, other_count, count)
        values = np.where(better[None], other_values, values)
    return count, values


def balanced_folds(keys, k: int, seed: str) -> dict:
    """Deterministic, balanced assignment of keys to k folds via SHA-256 ranking."""
    ranked = sorted(
        set(keys), key=lambda key: hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()
    )
    return {key: i % k for i, key in enumerate(ranked)}
