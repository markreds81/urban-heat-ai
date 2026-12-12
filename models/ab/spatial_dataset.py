"""Build the component A dataset: within-scene Landsat anomalies and surface predictors.

For every imported Landsat acquisition:

1. 100 m label: area mean of quality-screened Landsat LST (>= 80% valid support).
2. Scene kept only if >= 80% of municipal cells have a label (the median of a
   spatially selective subset would be biased).
3. Target A = label - median of valid municipal labels of the same acquisition.
4. Sentinel-2 median composite of clear acquisitions within +-15 days:
   B03/B04/B08 from the 10 m delivery, B11/B12 from the native 20 m delivery
   (the 10-to-20 m sampling of the 20 m delivery is still unverified).
5. Spectral indices, spectral context, solar geometry and static covariates.

Rows with any missing predictor are dropped (no imputation). Read-only on the
database; everything is written to a new output directory with hashes.

    models/.venv/bin/python -m models.ab.spatial_dataset \
        --static data/reports/suhi-a-static-20261110 --output data/reports/suhi-a-dataset-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import time
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import connection, log, readonly, save_json, sha
from models.ab.spatial_common import (
    CONTEXT_WINDOWS,
    FEATURES,
    POLICY,
    Grid,
    average_to_grid,
    best_per_cell,
    cos_incidence,
    focal_mean,
    normalized_difference,
    solar_position,
)

INVENTORY_SQL = """
SELECT e.pkid, a.pkid, a.product_id, a.observed_at, p.mission, p.code, g.srid, g.origin_x, g.origin_y,
       g.resolution_x, e.validation_status
FROM uhai.satellite_extraction e
JOIN uhai.satellite_acquisition a ON a.pkid = e.fk_satellite_acquisition
JOIN uhai.satellite_platform p ON p.pkid = a.fk_satellite_platform
JOIN uhai.satellite_grid g ON g.pkid = e.fk_satellite_grid
WHERE e.import_status = 'completed' AND e.validation_status <> 'rejected'
  AND p.mission IN ('LANDSAT', 'SENTINEL_2')
ORDER BY a.observed_at, e.pkid
"""
LANDSAT_SQL = """
SELECT p.row, p.col, o.surface_temperature, o.uncertainty,
       o.qa_clear = 1 AND o.qa_fill = 0 AND o.qa_dilated_cloud = 0 AND o.qa_cirrus = 0 AND o.qa_cloud = 0
       AND o.qa_cloud_shadow = 0 AND o.qa_snow = 0 AND o.qa_water = 0 AS good
FROM uhai.landsat_observation o
JOIN uhai.satellite_pixel p ON p.pkid = o.fk_satellite_pixel
WHERE o.fk_satellite_extraction = %s
"""
# 10 m and 20 m Sentinel-2 pixels nest exactly into the 100 m cells (checked
# below), so the area mean is an exact grouped average computed in SQL.
S2_SQL = """
SELECT floor((%(ymax)s - (%(oy)s - (p.row + 0.5) * %(res)s)) / 100)::int AS iy,
       floor((%(ox)s + (p.col + 0.5) * %(res)s - %(xmin)s) / 100)::int AS ix,
       count(*), {means}
FROM uhai.sentinel2_observation o
JOIN uhai.satellite_pixel p ON p.pkid = o.fk_satellite_pixel
WHERE o.fk_satellite_extraction = %(ex)s AND o.qa_clear AND o.scl IN (4, 5) AND {valid}
GROUP BY 1, 2
"""
S2_BANDS = {10: ["b03", "b04", "b08"], 20: ["b11", "b12"]}
BAND_ORDER = ["b03", "b04", "b08", "b11", "b12"]


def landsat_label(conn, extraction, grid: Grid):
    ex, srid, ox, oy, res = (
        extraction[0],
        extraction[6],
        extraction[7],
        extraction[8],
        extraction[9],
    )
    rows = conn.execute(LANDSAT_SQL, (ex,)).fetchall()
    if res != 30:
        raise ValueError("Unsupported Landsat delivery spacing")
    r = np.array([x[0] for x in rows], dtype=int)
    c = np.array([x[1] for x in rows], dtype=int)
    temperature = np.array([x[2] for x in rows], dtype=float)
    uncertainty = np.array([x[3] for x in rows], dtype=float)
    good = (
        np.array([x[4] for x in rows], dtype=bool)
        & np.isfinite(temperature)
        & np.isfinite(uncertainty)
    )
    good &= uncertainty <= 3.0
    array = np.full((r.max() - r.min() + 1, c.max() - c.min() + 1), np.nan)
    array[r[good] - r.min(), c[good] - c.min()] = temperature[good]
    from rasterio.transform import from_origin

    transform = from_origin(ox + c.min() * res, oy - r.min() * res, res, res)
    return average_to_grid(array, transform, srid, grid)


def s2_cells(conn, extraction, grid: Grid):
    """Per-cell clear-pixel support (0-1) and band means for one S2 delivery."""
    ex, srid, ox, oy, res = (
        extraction[0],
        extraction[6],
        extraction[7],
        extraction[8],
        int(extraction[9]),
    )
    if srid != 32632 or (ox - grid.xmin) % res or (grid.ymax - oy) % res or 100 % res:
        raise ValueError("Sentinel-2 grid does not nest into the 100 m analysis grid")
    bands = S2_BANDS[res]
    sql = S2_SQL.format(
        means=", ".join(f"avg(o.{b})" for b in bands),
        valid=" AND ".join(f"o.{b}_valid" for b in bands),
    )
    rows = conn.execute(
        sql, dict(ox=ox, oy=oy, res=res, xmin=grid.xmin, ymax=grid.ymax, ex=ex)
    ).fetchall()
    return cells_from_rows(rows, grid, len(bands), (100 // res) ** 2)


def cells_from_rows(rows, grid: Grid, n_bands: int, per_cell: int):
    """Place grouped SQL rows (iy, ix, count, band means...) on the grid.

    Row 0 is the northern edge (iy from y), column 0 the western edge (ix from x).
    """
    support = np.zeros(grid.shape)
    values = np.full((n_bands,) + grid.shape, np.nan)
    for iy, ix, count, *means in rows:
        if 0 <= iy < grid.rows and 0 <= ix < grid.cols:
            support[iy, ix] = count / per_cell
            values[:, iy, ix] = means
    return support, values


def s2_footprint_check(cache, iy, ix, minimum=0.95):
    """Guard: the union of clear S2 support must reach almost every municipal cell."""
    union = np.zeros(next(iter(cache.values()))[0].shape)
    for support, _ in cache.values():
        union = np.maximum(union, support)
    fraction = float((union[iy, ix] > 0).mean())
    if fraction < minimum:
        raise ValueError(
            f"Sentinel-2 support reaches only {fraction:.1%} of municipal cells: check grid indexing"
        )
    return fraction


def composite(acquisitions, cache, when, window_days, min_support):
    """Median composite of the per-date best Sentinel-2 acquisitions around `when`."""
    by_date = defaultdict(list)
    for acq_id, observed_at in acquisitions:
        if abs((observed_at - when).total_seconds()) <= window_days * 86400:
            by_date[observed_at.date()].append(cache[acq_id])
    stack, dates = [], []
    for date in sorted(by_date):
        support, values = best_per_cell(by_date[date])
        values = np.where((support >= min_support)[None], values, np.nan)
        stack.append(values)
        dates.append(date.isoformat())
    if not stack:
        return None, dates, None
    stack = np.stack(stack)  # dates x bands x rows x cols
    with np.errstate(all="ignore"):
        median = np.nanmedian(stack, axis=0)
    count = np.isfinite(stack[:, 0]).sum(axis=0)
    return median, dates, count


def build(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    static_manifest = json.loads((args.static / "manifest.json").read_text())
    for name, digest in static_manifest["artifacts"].items():
        if sha(args.static / name) != digest:
            raise ValueError(f"Static artifact hash mismatch: {name}")
    static_info = json.loads((args.static / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    lon, lat = static_info["grid_centre_lonlat"]
    fields = dict(np.load(args.static / "static_grid.npz"))
    cells = pd.read_parquet(args.static / "cells.parquet")
    iy, ix = cells.iy.to_numpy(), cells.ix.to_numpy()

    out.mkdir(parents=True)
    (out / "scenes").mkdir()
    save_json(out / "policy.json", POLICY)
    report = dict(
        status="extracting",
        version=POLICY["version"],
        static_dir=str(args.static.resolve()),
        static_manifest_sha256=sha(args.static / "manifest.json"),
        scenes=[],
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "rasterio", "pyproj", "psycopg", "pyarrow"]
        },
    )

    with connection() as conn:
        readonly(conn)
        report["snapshot"] = conn.execute(
            "SELECT transaction_timestamp(), pg_current_snapshot()::text"
        ).fetchone()
        inventory = conn.execute(INVENTORY_SQL).fetchall()
        save_json(out / "satellite_inventory.json", inventory)
        landsat = [e for e in inventory if e[4] == "LANDSAT"]
        s2_by_acq = defaultdict(dict)
        for e in inventory:
            if e[4] == "SENTINEL_2":
                if int(e[9]) in s2_by_acq[e[1]]:
                    raise ValueError("Ambiguous repeated Sentinel-2 delivery")
                s2_by_acq[e[1]][int(e[9])] = e
        # (acquisition id, acquisition time) for acquisitions delivered at both 10 m and 20 m.
        s2_acqs = sorted(
            (
                (acq, deliveries[10][3])
                for acq, deliveries in s2_by_acq.items()
                if set(deliveries) == {10, 20}
            ),
            key=lambda a: (a[1], a[0]),
        )
        report["sentinel2_acquisitions"] = len(s2_acqs)

        # Aggregate every needed Sentinel-2 acquisition once.
        window = timedelta(days=POLICY["s2_window_days"])
        needed = {
            acq for acq, t in s2_acqs if any(abs(t - e[3]) <= window for e in landsat)
        }
        cache = {}
        start = time.monotonic()
        for n, acq in enumerate(sorted(needed)):
            support10, values10 = s2_cells(conn, s2_by_acq[acq][10], grid)
            support20, values20 = s2_cells(conn, s2_by_acq[acq][20], grid)
            cache[acq] = (
                np.minimum(support10, support20),
                np.concatenate([values10, values20]),
            )
            if n % 20 == 0:
                log(
                    f"S2 {n + 1}/{len(needed)} aggregated ({time.monotonic() - start:.0f} s)"
                )
        report["s2_municipal_footprint"] = s2_footprint_check(cache, iy, ix)

        for number, e in enumerate(landsat):
            ex, _, product, when = e[0], e[1], e[2], e[3]
            record = dict(
                extraction_id=ex,
                product_id=product,
                observed_at=when,
                platform=e[5],
                srid=e[6],
                validation_status=e[10],
                status="excluded",
                reason=None,
            )
            report["scenes"].append(record)
            label, label_support = landsat_label(conn, e, grid)
            target_valid = (
                label_support[iy, ix] >= POLICY["label_support"]
            ) & np.isfinite(label[iy, ix])
            record["municipal_coverage"] = float(target_valid.mean())
            if record["municipal_coverage"] < POLICY["municipal_coverage"]:
                record["reason"] = "insufficient_municipal_coverage"
                log(
                    f"Landsat {number + 1}/{len(landsat)} {product}: coverage {record['municipal_coverage']:.1%}, excluded"
                )
                continue
            median = float(np.median(label[iy, ix][target_valid]))
            record["municipal_median"] = median

            bands, s2_dates, s2_count = composite(
                s2_acqs,
                cache,
                when,
                POLICY["s2_window_days"],
                POLICY["s2_cell_support"],
            )
            record["s2_dates"] = s2_dates
            if bands is None:
                record["reason"] = "no_sentinel2_in_window"
                continue
            b03, b04, b08, b11, b12 = bands
            spectral = dict(
                ndvi=normalized_difference(b08, b04),
                ndbi=normalized_difference(b11, b08),
                mndwi=normalized_difference(b03, b11),
                brightness=np.mean([b03, b04, b08, b11, b12], axis=0),
            )
            for width, size in CONTEXT_WINDOWS.items():
                for key in ["ndvi", "ndbi"]:
                    spectral[f"{key}_ctx{width}"] = focal_mean(
                        spectral[key], size, POLICY["context_min_fraction"]
                    )
            elevation, azimuth = solar_position(when, lon, lat)
            incidence = cos_incidence(
                fields["eastness"],
                fields["northness"],
                fields["normal_up"],
                elevation,
                azimuth,
            )

            data = cells.copy()
            data["landsat_extraction_id"] = ex
            data["observed_at"] = when
            data["date"] = when.date().isoformat()
            data["landsat_temperature"] = label[iy, ix]
            data["target_coverage"] = label_support[iy, ix]
            data["municipal_median"] = median
            data["target_a"] = data.landsat_temperature - median
            data["s2_dates_used"] = s2_count[iy, ix]
            data["solar_elevation"] = elevation
            data["solar_azimuth"] = azimuth
            data["cos_incidence"] = incidence[iy, ix]
            for key in FEATURES:
                if key in spectral:
                    data[key] = spectral[key][iy, ix]
                elif key not in data:
                    data[key] = fields[key][iy, ix]
            complete = target_valid & np.isfinite(
                data[FEATURES].to_numpy(dtype=float)
            ).all(axis=1)
            data = data[complete].reset_index(drop=True)
            record.update(
                target_cells=int(target_valid.sum()),
                rows=len(data),
                solar_elevation=elevation,
                solar_azimuth=azimuth,
            )
            if data.empty:
                record["reason"] = "no_complete_cells"
                continue
            path = out / "scenes" / f"{ex}.parquet"
            data.to_parquet(path, index=False, compression="zstd")
            record.update(
                status="complete", path=str(path.relative_to(out)), sha256=sha(path)
            )
            log(
                f"Landsat {number + 1}/{len(landsat)} {product}: {len(data)} rows, median {median:.2f} C, "
                f"{len(s2_dates)} S2 dates"
            )
            save_json(out / "extraction.json", report)

    report["status"] = "complete"
    report["artifacts"] = {
        str(f.relative_to(out)): sha(f)
        for f in sorted(out.rglob("*"))
        if f.is_file() and f.name != "extraction.json"
    }
    save_json(out / "extraction.json", report)
    kept = [s for s in report["scenes"] if s["status"] == "complete"]
    log(
        f"Component A dataset complete: {len(kept)} scenes, {sum(s['rows'] for s in kept)} rows"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--static", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args())
