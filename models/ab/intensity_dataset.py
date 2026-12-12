"""Build the component B dataset: one row per Landsat acquisition.

Target (only where both terms are defined):

    B(t) = median_municipality LST(t) - LST_rural(t)

* The municipal median comes from the component A dataset (>= 80% of
  municipal cells valid).
* LST_rural(t) is recomputed for every acquisition with the adopted rule of the
  direct pipeline: area-weighted mean over the municipal rural reference of
  quality-screened 30 m pixels (uncertainty <= 3 K) that are >= 80% rural, with
  valid pixels covering >= 80% of the reference.

Scene predictors use no Landsat temperature:

* Sentinel-2 composite (+-15 days, same rule as component A): rural-weighted
  mean NDVI/NDBI of the rural reference and municipal median NDVI/NDBI.
* Solar elevation and day-of-year phase.
* Urban air temperature and relative humidity (ITIS, SkyTel): most recent
  paired reading per station within 30 minutes before the acquisition, median
  over stations. AirQino is excluded because it only covers June-August.

Read-only on the database; outputs go to a new directory with hashes.

    models/.venv/bin/python -m models.ab.intensity_dataset \
        --a-dataset data/reports/suhi-a-dataset-20261110 --output data/reports/suhi-b-dataset-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import (
    connection,
    log,
    readonly,
    save_json,
    sha,
)  # also puts importers/ and audits/ on sys.path
from audit_suhi_thermal_coverage import WEIGHTS_SQL
from models.ab.spatial_common import POLICY, Grid, normalized_difference, solar_position
from models.ab.spatial_dataset import (
    INVENTORY_SQL,
    composite,
    s2_cells,
    s2_footprint_check,
)

RURAL_PIXEL_SUPPORT = 0.8
RURAL_COVERAGE = 0.8
RURAL_S2_SUPPORT = 0.8
WEATHER_MAX_AGE = timedelta(minutes=30)

LANDSAT_PIXELS_SQL = """
SELECT o.fk_satellite_pixel, o.surface_temperature, o.uncertainty,
       o.qa_clear = 1 AND o.qa_fill = 0 AND o.qa_dilated_cloud = 0 AND o.qa_cirrus = 0 AND o.qa_cloud = 0
       AND o.qa_cloud_shadow = 0 AND o.qa_snow = 0 AND o.qa_water = 0 AS good
FROM uhai.landsat_observation o
WHERE o.fk_satellite_extraction = %s AND o.fk_satellite_pixel = ANY(%s::bigint[])
"""
RURAL_FRACTION_SQL = """
WITH rural AS (SELECT ST_UnaryUnion(ST_Collect(geom)) AS geom FROM uhai.suhi_rural_reference)
SELECT (f.properties->>'cell_row')::int, (f.properties->>'cell_col')::int,
       ST_Area(ST_Intersection(f.geom, r.geom)) / ST_Area(f.geom)
FROM uhai.territorial_feature f CROSS JOIN rural r
WHERE f.fk_territorial_layer = %s AND ST_Intersects(f.geom, r.geom)
"""
WEATHER_SQL = """
SELECT st.code, pair.observed_at, pair.air_temperature, pair.relative_humidity
FROM uhai.meteo_station st
JOIN uhai.meteo_network n ON n.pkid = st.fk_meteo_network
JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
JOIN uhai.meteo_context c ON c.code = 'INSTANT_UNKNOWN_LEVEL'
JOIN LATERAL (
    SELECT t.observed_at, t.value AS air_temperature, h.value AS relative_humidity
    FROM uhai.meteo_observation t
    JOIN uhai.meteo_observation h ON h.fk_meteo_station = t.fk_meteo_station
         AND h.observed_at = t.observed_at AND h.fk_meteo_context = t.fk_meteo_context
    WHERE t.fk_meteo_station = st.pkid AND t.fk_meteo_context = c.pkid
      AND t.fk_meteo_variable = (SELECT pkid FROM uhai.meteo_variable WHERE code = 'AIR_TEMP')
      AND h.fk_meteo_variable = (SELECT pkid FROM uhai.meteo_variable WHERE code = 'REL_HUMIDITY')
      AND t.observed_at BETWEEN %s AND %s
    ORDER BY t.observed_at DESC LIMIT 1
) pair ON true
WHERE (src.code, n.code) IN (('ITIS', 'ITIS'), ('SKYTEL', 'STA'))
ORDER BY st.code
"""


def rural_reference(conn, extraction, regions, rural_area, weights_cache):
    """Area-weighted rural mean with the adopted direct-pipeline rule, or None."""
    ex, grid_id = extraction[0], extraction[11]
    srid, ox, oy = extraction[6], extraction[7], extraction[8]
    if grid_id not in weights_cache:
        weights_cache[grid_id] = conn.execute(
            WEIGHTS_SQL,
            (
                ["rural"] * len(regions),
                [bytes(r[0]) for r in regions],
                grid_id,
                ox,
                oy,
                ox,
                oy,
                srid,
            ),
        ).fetchall()
    weights = weights_cache[grid_id]
    rows = conn.execute(LANDSAT_PIXELS_SQL, (ex, [w[0] for w in weights])).fetchall()
    by_pixel = {r[0]: r for r in rows}
    covered, weighted = 0.0, 0.0
    for pixel, _, area, cell, _ in weights:
        r = by_pixel.get(pixel)
        if r is None or area / cell < RURAL_PIXEL_SUPPORT:
            continue
        _, temperature, uncertainty, good = r
        if (
            good
            and temperature is not None
            and uncertainty is not None
            and uncertainty <= 3.0
        ):
            covered += area
            weighted += area * temperature
    coverage = covered / rural_area
    return (weighted / covered if coverage >= RURAL_COVERAGE else None), coverage


def main(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    a_report = json.loads((args.a_dataset / "extraction.json").read_text())
    if a_report["status"] != "complete":
        raise ValueError("Component A dataset incomplete")
    static_dir = Path(a_report["static_dir"])
    static_info = json.loads((static_dir / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    lon, lat = static_info["grid_centre_lonlat"]
    cells = pd.read_parquet(static_dir / "cells.parquet")
    iy, ix = cells.iy.to_numpy(), cells.ix.to_numpy()
    medians = {
        s["extraction_id"]: s["municipal_median"]
        for s in a_report["scenes"]
        if s["status"] == "complete"
    }

    out.mkdir(parents=True)
    rows, notes = [], {}
    with connection() as conn:
        readonly(conn)
        snapshot = conn.execute(
            "SELECT transaction_timestamp(), pg_current_snapshot()::text"
        ).fetchone()
        regions = conn.execute(
            "SELECT ST_AsEWKB(geom), ST_Area(geom) FROM uhai.suhi_rural_reference"
        ).fetchall()
        rural_area = sum(r[1] for r in regions)
        fractions = conn.execute(
            RURAL_FRACTION_SQL, (static_info["static_layer_id"],)
        ).fetchall()
        rural_fraction = np.zeros(len(cells))
        position = {
            (r, c): i for i, (r, c) in enumerate(zip(cells.cell_row, cells.cell_col))
        }
        captured = 0.0
        for r, c, f in fractions:
            if (r, c) in position:
                rural_fraction[position[(r, c)]] = f
                captured += f * 1e4
        notes["rural_area_m2"] = rural_area
        notes["rural_area_captured_by_static_cells"] = captured / rural_area

        inventory = conn.execute(
            INVENTORY_SQL.replace(
                "g.resolution_x, e.validation_status",
                "g.resolution_x, e.validation_status, g.pkid",
            )
        ).fetchall()
        landsat = [e for e in inventory if e[4] == "LANDSAT"]
        s2_by_acq = defaultdict(dict)
        for e in inventory:
            if e[4] == "SENTINEL_2":
                s2_by_acq[e[1]][int(e[9])] = e
        s2_acqs = sorted(
            ((acq, d[10][3]) for acq, d in s2_by_acq.items() if set(d) == {10, 20}),
            key=lambda a: (a[1], a[0]),
        )
        window = timedelta(days=POLICY["s2_window_days"])
        cache = {}
        for n, (acq, t) in enumerate(s2_acqs):
            if any(abs(t - e[3]) <= window for e in landsat):
                s10, v10 = s2_cells(conn, s2_by_acq[acq][10], grid)
                s20, v20 = s2_cells(conn, s2_by_acq[acq][20], grid)
                cache[acq] = (np.minimum(s10, s20), np.concatenate([v10, v20]))
            if n % 40 == 0:
                log(f"S2 {n + 1}/{len(s2_acqs)}")
        notes["s2_municipal_footprint"] = s2_footprint_check(cache, iy, ix)

        weights_cache = {}
        for number, e in enumerate(landsat):
            ex, when = e[0], e[3]
            rural, rural_coverage = rural_reference(
                conn, e, regions, rural_area, weights_cache
            )
            median = medians.get(ex)
            row = dict(
                landsat_extraction_id=ex,
                product_id=e[2],
                observed_at=when,
                date=when.date().isoformat(),
                platform=e[5],
                rural_temperature=rural,
                rural_coverage=rural_coverage,
                municipal_median=median,
                target_b=(
                    (median - rural)
                    if (median is not None and rural is not None)
                    else None
                ),
            )
            elevation, _ = solar_position(when, lon, lat)
            day = when.timetuple().tm_yday
            row.update(
                solar_elevation=elevation,
                doy_sin=math.sin(2 * math.pi * (day - 1) / 365.2425),
                doy_cos=math.cos(2 * math.pi * (day - 1) / 365.2425),
            )

            bands, dates, _ = composite(
                s2_acqs,
                cache,
                when,
                POLICY["s2_window_days"],
                POLICY["s2_cell_support"],
            )
            row["s2_dates"] = len(dates)
            if bands is not None:
                b03, b04, b08, b11, b12 = (b[iy, ix] for b in bands)
                ndvi, ndbi = normalized_difference(b08, b04), normalized_difference(
                    b11, b08
                )
                valid = np.isfinite(ndvi) & np.isfinite(ndbi)
                rural_weight = rural_fraction * valid
                row["s2_rural_support"] = float(
                    rural_weight.sum() / rural_fraction.sum()
                )
                row["s2_municipal_support"] = float(valid.mean())
                if (
                    row["s2_rural_support"] >= RURAL_S2_SUPPORT
                    and row["s2_municipal_support"] >= RURAL_S2_SUPPORT
                ):
                    row["ndvi_rural"] = float(
                        np.sum(rural_weight * np.where(valid, ndvi, 0))
                        / rural_weight.sum()
                    )
                    row["ndbi_rural"] = float(
                        np.sum(rural_weight * np.where(valid, ndbi, 0))
                        / rural_weight.sum()
                    )
                    row["ndvi_municipal"] = float(np.median(ndvi[valid]))
                    row["ndbi_municipal"] = float(np.median(ndbi[valid]))
                    row["ndvi_contrast"] = row["ndvi_municipal"] - row["ndvi_rural"]
                    row["ndbi_contrast"] = row["ndbi_municipal"] - row["ndbi_rural"]

            weather = conn.execute(
                WEATHER_SQL, (when - WEATHER_MAX_AGE, when)
            ).fetchall()
            row["weather_stations"] = len(weather)
            if weather:
                row["air_temperature"] = float(np.median([w[2] for w in weather]))
                row["relative_humidity"] = float(np.median([w[3] for w in weather]))
                row["weather_codes"] = ",".join(w[0] for w in weather)
            rows.append(row)
            rural_text = "none" if rural is None else f"{rural:.2f}"
            b_text = "none" if row["target_b"] is None else f"{row['target_b']:.2f}"
            log(
                f"Landsat {number + 1}/{len(landsat)} {e[2]}: rural {rural_text} ({rural_coverage:.0%}), B {b_text}"
            )

    frame = pd.DataFrame(rows)
    frame.to_parquet(out / "scenes.parquet", index=False, compression="zstd")
    report = dict(
        status="complete",
        version=POLICY["version"],
        a_dataset=str(args.a_dataset.resolve()),
        a_manifest_sha256=sha(args.a_dataset / "extraction.json"),
        snapshot=snapshot,
        rules=dict(
            rural_pixel_support=RURAL_PIXEL_SUPPORT,
            rural_coverage=RURAL_COVERAGE,
            s2_support=RURAL_S2_SUPPORT,
            weather_max_age_seconds=WEATHER_MAX_AGE.total_seconds(),
            weather_networks=["ITIS/ITIS", "SKYTEL/STA"],
            s2_window_days=POLICY["s2_window_days"],
        ),
        scenes=len(frame),
        with_target=int(frame.target_b.notna().sum()),
        notes=notes,
        environment={
            p: importlib.metadata.version(p) for p in ["numpy", "pandas", "psycopg"]
        },
    )
    save_json(out / "report.json", report)
    save_json(
        out / "manifest.json",
        dict(
            status="complete",
            artifacts={
                f.name: sha(f)
                for f in sorted(out.iterdir())
                if f.name != "manifest.json"
            },
        ),
    )
    log(
        f"Component B dataset: {len(frame)} scenes, {report['with_target']} with target B"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--a-dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
