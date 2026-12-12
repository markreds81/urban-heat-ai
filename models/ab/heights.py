"""Surface, building and tree heights from the Regione Toscana DSM 2021 (1 m).

Height above ground = DSM 2021 - DTM (10 m, bilinearly resampled to each 1 m
tile). Building and tree pixels come from ISPRA class 111 (2025) and
WorldCover class 10 (2021), resampled by nearest neighbour to the tile.
Per 100 m analysis cell (EPSG:32632) the step returns:

    surface_height    mean height above ground of valid pixels (m)
    building_volume   sum of building heights / cell area (m3 per m2)
    tree_volume       sum of tree heights / cell area (m3 per m2)

Negative heights (DSM below the 10 m DTM, i.e. interpolation noise) are set to
0 for the volumes; cells with < 80% valid DSM pixels get no value.

CRS: the ASCII grids carry no .prj. The metadata of the dataset and its tile
index declare RDN2008 / UTM zone 32N (EPSG:6707); every tile header is checked
against its index footprint (within 1 m) before EPSG:6707 is assigned.
"""

from __future__ import annotations

import hashlib
import struct
import zipfile
from pathlib import Path

import numpy as np

DSM_EPSG = 6707
INDEX_STEM = "rt_cartoteca.lidar2k_DSM_autocorrelazione_2021"
FOOTPRINT_TOLERANCE_M = 1.0


def read_index(directory: Path) -> dict[str, tuple[float, float, float, float]]:
    """Tile code -> footprint bbox (EPSG:6707) from the official shapefile index."""
    shp = (directory / f"{INDEX_STEM}.shp").read_bytes()
    dbf = (directory / f"{INDEX_STEM}.dbf").read_bytes()
    count, header, record = struct.unpack("<IHH", dbf[4:12])
    fields = [
        (dbf[i : i + 11].split(b"\0")[0].decode(), dbf[i + 16])
        for i in range(32, header - 1, 32)
    ]
    codes = []
    for k in range(count):
        offset = header + k * record + 1
        for name, length in fields:
            if name == "elemento":
                codes.append(dbf[offset : offset + length].decode().strip())
            offset += length
    boxes, pos = [], 100
    while pos < len(shp):
        _, length = struct.unpack(">II", shp[pos : pos + 8])
        boxes.append(struct.unpack("<4d", shp[pos + 12 : pos + 44]))
        pos += 8 + length * 2
    if len(boxes) != len(codes):
        raise ValueError("Tile index shapefile and dbf disagree")
    return dict(zip(codes, boxes))


def read_ascii_grid(text: bytes):
    """ESRI ASCII grid -> (array with NaN for nodata, xll, yll, cellsize)."""
    lines = text.split(b"\n", 6)
    header = {k.lower(): v for k, v in (line.decode().split() for line in lines[:6])}
    cols, rows = int(header["ncols"]), int(header["nrows"])
    if "xllcorner" not in header or "yllcorner" not in header:
        raise ValueError("Only corner-registered ASCII grids are supported")
    values = np.array(lines[6].split(), dtype="float32")
    if values.size != rows * cols:
        raise ValueError("ASCII grid size does not match its header")
    array = values.reshape(rows, cols)
    array[array == float(header["nodata_value"])] = np.nan
    return (
        array,
        float(header["xllcorner"]),
        float(header["yllcorner"]),
        float(header["cellsize"]),
    )


def read_window(path, grid, margin=200.0):
    """Source raster window covering the analysis grid (plus margin), with its CRS."""
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds

    with rasterio.open(path) as ds:
        bounds = transform_bounds(
            "EPSG:32632",
            ds.crs,
            grid.xmin - margin,
            grid.ymin - margin,
            grid.xmax + margin,
            grid.ymax + margin,
            densify_pts=21,
        )
        window = from_bounds(*bounds, ds.transform).round_offsets().round_lengths()
        window = window.intersection(Window(0, 0, ds.width, ds.height))
        epsg = ds.crs.to_epsg()
        if epsg is None:
            raise ValueError(f"{path} has no EPSG code")
        return (
            ds.read(1, window=window).astype("float32"),
            ds.window_transform(window),
            epsg,
            ds.nodata,
        )


def resample_to_tile(source, shape, transform, resampling, nodata):
    """Explicit reprojection of a preloaded window onto a 1 m EPSG:6707 tile grid."""
    from rasterio.crs import CRS
    from rasterio.warp import reproject

    array, src_transform, src_epsg, _ = source
    out = np.full(shape, np.nan, dtype="float32")
    reproject(
        array,
        out,
        src_transform=src_transform,
        src_crs=CRS.from_epsg(src_epsg),
        src_nodata=nodata,
        dst_transform=transform,
        dst_crs=CRS.from_epsg(DSM_EPSG),
        dst_nodata=np.nan,
        resampling=resampling,
    )
    return out


def height_covariates(
    dsm_dir: Path,
    tiles: list[str],
    grid,
    dtm_path: Path,
    worldcover_path: Path,
    ispra_path: Path,
    building_codes: list[int],
    log=print,
):
    from pyproj import Transformer
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling

    index = read_index(dsm_dir)
    to_grid = Transformer.from_crs(DSM_EPSG, 32632, always_xy=True)
    dtm_source = read_window(dtm_path, grid)
    landcover_source = read_window(worldcover_path, grid)
    ispra_source = read_window(ispra_path, grid)
    cells = grid.rows * grid.cols
    total = np.zeros(cells)  # valid DSM pixels
    height_sum = np.zeros(cells)  # sum of heights, all valid pixels
    building_sum = np.zeros(cells)  # sum of positive heights on building pixels
    tree_sum = np.zeros(cells)  # sum of positive heights on tree pixels
    pixels = np.zeros(cells)  # all pixels falling in the cell (valid or not)
    files = {}
    for n, code in enumerate(tiles):
        path = dsm_dir / f"DSM_{code}.zip"
        data = path.read_bytes()
        files[path.name] = hashlib.sha256(data).hexdigest()
        with zipfile.ZipFile(path) as archive:
            dsm, xll, yll, size = read_ascii_grid(archive.read(f"DSM_{code}.asc"))
        rows, cols = dsm.shape
        left, bottom, right, top = index[code]
        # The lower-left corner must match the index footprint; tiles clipped at the
        # regional border are smaller than their footprint but must lie inside it.
        tol = FOOTPRINT_TOLERANCE_M
        origin_ok = abs(xll - left) <= tol and abs(yll - bottom) <= tol
        inside_ok = xll + cols * size <= right + tol and yll + rows * size <= top + tol
        if not (origin_ok and inside_ok):
            raise ValueError(f"Tile {code} header disagrees with its index footprint")
        transform = from_origin(xll, yll + rows * size, size, size)
        dtm = resample_to_tile(
            dtm_source, dsm.shape, transform, Resampling.bilinear, nodata=-9999
        )
        trees = (
            resample_to_tile(
                landcover_source, dsm.shape, transform, Resampling.nearest, nodata=0
            )
            == 10
        )
        codes = resample_to_tile(
            ispra_source, dsm.shape, transform, Resampling.nearest, nodata=255
        )
        buildings = np.isin(codes, building_codes)
        height = dsm - dtm
        valid = np.isfinite(height)
        positive = np.where(valid, np.maximum(height, 0), 0)
        # Pixel centres -> analysis grid cell, with an explicit EPSG:6707 -> EPSG:32632 transform.
        xs = xll + (np.arange(cols) + 0.5) * size
        ys = yll + rows * size - (np.arange(rows) + 0.5) * size
        gx, gy = to_grid.transform(*np.meshgrid(xs, ys))
        ix = np.floor((gx - grid.xmin) / 100).astype(int)
        iy = np.floor((grid.ymax - gy) / 100).astype(int)
        inside = (ix >= 0) & (iy >= 0) & (ix < grid.cols) & (iy < grid.rows)
        cell = (iy * grid.cols + ix)[inside]
        pixels += np.bincount(cell, minlength=cells)
        total += np.bincount(cell, weights=valid[inside].astype(float), minlength=cells)
        height_sum += np.bincount(
            cell, weights=np.where(valid, height, 0)[inside], minlength=cells
        )
        building_sum += np.bincount(
            cell, weights=(positive * buildings)[inside], minlength=cells
        )
        tree_sum += np.bincount(
            cell, weights=(positive * trees)[inside], minlength=cells
        )
        if n % 10 == 0:
            log(f"DSM tile {n + 1}/{len(tiles)} ({code})")
    support = np.divide(total, pixels, out=np.zeros(cells), where=pixels > 0)
    ok = (support >= 0.8) & (pixels >= 0.8 * 100 * 100)
    shape = (grid.rows, grid.cols)
    fields = {
        "surface_height": np.where(
            ok,
            np.divide(height_sum, total, out=np.zeros(cells), where=total > 0),
            np.nan,
        ),
        # Volumes per unit area: sum of 1 m2 pixel heights / 10,000 m2 cell.
        "building_volume": np.where(ok, building_sum / 1e4, np.nan),
        "tree_volume": np.where(ok, tree_sum / 1e4, np.nan),
        "dsm_support": support,
    }
    return {k: v.reshape(shape) for k, v in fields.items()}, files
