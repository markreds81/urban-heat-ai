"""External test scenes for Hypothesis 2 (models/lst_fusion/PROTOCOLLO_IPOTESI_2.md, section 13). Read-only on the database.

Selects the partially cloudy Landsat scenes excluded from the cohort for insufficient municipal coverage that
(1) no model ever used (the direct model's dates are excluded), (2) have a Sentinel-3 granule by the
section-4 rules covering >= 80% of municipal cells, (3) are more than 24 h from every cohort acquisition and
(4) have >= 1,000 labelled complete cells. Labels, the 28 covariates and the Sentinel-3 assignment follow
exactly the component-A dataset and fusion_dataset rules (100 m grid, EPSG:32632), without the 80% Landsat
coverage gate. Each cell also gets its distance to the nearest invalid municipal cell (possible cloud
contamination). No temperature value is printed; no metric is computed here.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_external_dataset --a-dataset data/reports/suhi-a-dataset-20261110-run02 \
       --direct-model data/reports/suhi-model-20261108 --output data/reports/lst-fusion-external-dataset-20261112
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import distance_transform_edt

from models.shared.common import (
    connection,
    log,
    readonly,
    save_json,
    sha,
    source_file,
)  # noqa: E402
from models.lst_fusion.fusion_dataset import attach_s3  # noqa: E402
from models.lst_fusion.fusion_phase0 import (
    MAX_DISTANCE_M,
    MIN_CELL_COVERAGE,
    PROTOCOL,
    S3_SQL,
    WINDOW,
)  # noqa: E402
from models.lst_fusion.fusion_phase0 import (
    candidate_granules,
    select_granule,
)  # noqa: E402
from models.ab.spatial_common import (
    CONTEXT_WINDOWS,
    FEATURES,
    POLICY,
    Grid,
    cos_incidence,
    focal_mean,  # noqa: E402
    normalized_difference,
    solar_position,
)
from models.ab.spatial_dataset import (
    INVENTORY_SQL,
    composite,
    landsat_label,
    s2_cells,
)  # noqa: E402

EMBARGO = timedelta(hours=24)
MIN_ROWS = 1000


def distance_to_invalid(municipal: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Metres from each grid cell to the nearest municipal cell without a valid label."""
    invalid = municipal & ~valid
    if not invalid.any():
        return np.full(municipal.shape, np.inf)
    return distance_transform_edt(~invalid) * 100.0


def main(args):
    a_dir, out = args.a_dataset, args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    extraction = json.loads((a_dir / "extraction.json").read_text())
    for name, digest in extraction["artifacts"].items():
        if sha(a_dir / name) != digest:
            raise ValueError(f"A dataset hash mismatch: {name}")
    static_dir = Path(extraction["static_dir"])
    static_manifest = json.loads((static_dir / "manifest.json").read_text())
    for name, digest in static_manifest["artifacts"].items():
        if sha(static_dir / name) != digest:
            raise ValueError(f"Static artifact hash mismatch: {name}")
    static_info = json.loads((static_dir / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    lon, lat = static_info["grid_centre_lonlat"]
    fields = dict(np.load(static_dir / "static_grid.npz"))
    cells = pd.read_parquet(static_dir / "cells.parquet")
    iy, ix = cells.iy.to_numpy(), cells.ix.to_numpy()
    municipal_grid = np.zeros(grid.shape, bool)
    municipal_grid[iy, ix] = True
    municipal_xy = cells[["x", "y"]].to_numpy(float)
    bbox = dict(
        xmin=cells.x.min() - MAX_DISTANCE_M,
        ymin=cells.y.min() - MAX_DISTANCE_M,
        xmax=cells.x.max() + MAX_DISTANCE_M,
        ymax=cells.y.max() + MAX_DISTANCE_M,
    )

    direct_ids = set(
        pd.read_parquet(
            args.direct_model / "membership.parquet", columns=["landsat_extraction_id"]
        )
        .landsat_extraction_id.unique()
        .tolist()
    )
    cohort_times = [
        pd.Timestamp(s["observed_at"])
        for s in extraction["scenes"]
        if s["status"] == "complete"
    ]
    candidates = [
        s
        for s in extraction["scenes"]
        if s["reason"] == "insufficient_municipal_coverage"
    ]

    out.mkdir(parents=True)
    (out / "scenes").mkdir()
    for path in [
        Path(__file__),
        source_file("fusion_dataset.py"),
        source_file("fusion_phase0.py"),
        source_file("spatial_dataset.py"),
        source_file("spatial_common.py"),
        PROTOCOL,
    ]:
        shutil.copy2(path, out / path.name)

    records = []
    with connection() as conn:
        readonly(conn)
        inventory = conn.execute(INVENTORY_SQL).fetchall()
        saved = json.loads((a_dir / "satellite_inventory.json").read_text())
        if [e[0] for e in inventory] != [e[0] for e in saved]:
            raise ValueError(
                "Satellite inventory changed since the component-A dataset"
            )
        by_id = {e[0]: e for e in inventory}
        s2_by_acq = defaultdict(dict)
        for e in inventory:
            if e[4] == "SENTINEL_2":
                s2_by_acq[e[1]][int(e[9])] = e
        s2_acqs = sorted(
            ((acq, d[10][3]) for acq, d in s2_by_acq.items() if set(d) == {10, 20}),
            key=lambda a: (a[1], a[0]),
        )

        # Selection rules 1-3 (no temperature is read for them).
        selected = []
        for s in candidates:
            when = pd.Timestamp(s["observed_at"])
            record = dict(
                extraction_id=s["extraction_id"],
                date=str(when.date()),
                observed_at=when.isoformat(),
                landsat_valid_coverage=s["municipal_coverage"],
                status="excluded",
                reason=None,
            )
            records.append(record)
            if s["extraction_id"] in direct_ids:
                record["reason"] = "used_by_direct_model"
                continue
            rows = pd.DataFrame(
                conn.execute(
                    S3_SQL, dict(start=when - WINDOW, end=when + WINDOW, **bbox)
                ).fetchall(),
                columns=[
                    "pkid",
                    "extraction_id",
                    "row_reference_at",
                    "lst",
                    "uncertainty",
                    "x",
                    "y",
                ],
            )
            rows["row_reference_at"] = pd.to_datetime(rows.row_reference_at, utc=True)
            chosen = select_granule(candidate_granules(rows, when, municipal_xy))
            record["s3_coverage"] = chosen and chosen["cell_coverage"]
            if chosen is None or chosen["cell_coverage"] < MIN_CELL_COVERAGE:
                record["reason"] = "insufficient_sentinel3_coverage"
                continue
            if any(abs(when - t) <= EMBARGO for t in cohort_times):
                record["reason"] = "within_24h_of_cohort"
                continue
            selected.append((s, record, rows))

        # Features for the selected scenes (component-A rules).
        window = timedelta(days=POLICY["s2_window_days"])
        cache = {}
        for s, record, rows in selected:
            e = by_id[s["extraction_id"]]
            when = e[3]
            for acq, t in s2_acqs:
                if abs(t - when) <= window and acq not in cache:
                    support10, values10 = s2_cells(conn, s2_by_acq[acq][10], grid)
                    support20, values20 = s2_cells(conn, s2_by_acq[acq][20], grid)
                    cache[acq] = (
                        np.minimum(support10, support20),
                        np.concatenate([values10, values20]),
                    )
            label, label_support = landsat_label(conn, e, grid)
            valid_grid = (label_support >= POLICY["label_support"]) & np.isfinite(label)
            target_valid = valid_grid[iy, ix]
            bands, s2_dates, s2_count = composite(
                s2_acqs,
                cache,
                when,
                POLICY["s2_window_days"],
                POLICY["s2_cell_support"],
            )
            if bands is None:
                record["reason"] = "no_sentinel2_in_window"
                continue
            b03, b04, b08, b11, b12 = bands
            spectral = dict(
                ndvi=normalized_difference(b08, b04),
                ndbi=normalized_difference(b11, b08),
                mndwi=normalized_difference(b03, b11),
                brightness=np.mean([b03, b04, b08, b11, b12], 0),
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
            distance = distance_to_invalid(municipal_grid, valid_grid)

            data = cells.copy()
            data["landsat_extraction_id"] = e[0]
            data["observed_at"] = when
            data["date"] = when.date().isoformat()
            data["landsat_temperature"] = label[iy, ix]
            data["target_coverage"] = label_support[iy, ix]
            data["s2_dates_used"] = s2_count[iy, ix]
            data["solar_elevation"] = elevation
            data["solar_azimuth"] = azimuth
            data["cos_incidence"] = incidence[iy, ix]
            data["distance_to_invalid"] = distance[iy, ix]
            for key in FEATURES:
                if key in spectral:
                    data[key] = spectral[key][iy, ix]
                elif key not in data:
                    data[key] = fields[key][iy, ix]
            complete = target_valid & np.isfinite(
                data[FEATURES].to_numpy(dtype=float)
            ).all(axis=1)
            data, _ = attach_s3(
                data[complete].reset_index(drop=True),
                rows,
                pd.Timestamp(when),
                municipal_xy,
            )
            record.update(rows=len(data), s2_dates=s2_dates)
            if len(data) < MIN_ROWS:
                record["reason"] = "fewer_than_1000_cells"
                continue
            path = f"scenes/{e[0]}.parquet"
            data.to_parquet(out / path, index=False, compression="zstd")
            record.update(status="complete", path=path)
            log(f"{record['date']}: {len(data)} cells")

    artifacts = {
        p.relative_to(out).as_posix(): sha(p)
        for p in sorted(out.rglob("*"))
        if p.is_file()
    }
    summary = (
        pd.Series([r["reason"] or "selected" for r in records]).value_counts().to_dict()
    )
    save_json(
        out / "dataset.json",
        dict(
            status="complete",
            protocol_sha256=sha(PROTOCOL),
            a_dataset=str(a_dir),
            a_extraction_sha256=sha(a_dir / "extraction.json"),
            direct_model=str(args.direct_model),
            all_landsat_times=[s["observed_at"] for s in extraction["scenes"]],
            selection=summary,
            scenes=records,
            environment={
                p: importlib.metadata.version(p)
                for p in [
                    "numpy",
                    "pandas",
                    "scipy",
                    "rasterio",
                    "pyproj",
                    "psycopg",
                    "pyarrow",
                ]
            },
            artifacts=artifacts,
        ),
    )
    log(f"Selection: {summary}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--a-dataset", type=Path, required=True)
    parser.add_argument("--direct-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
