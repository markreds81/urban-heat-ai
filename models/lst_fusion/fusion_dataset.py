"""Hypothesis 2 dataset (models/lst_fusion/PROTOCOLLO_IPOTESI_2.md): component-A cells plus Sentinel-3 SLSTR inputs.

For each of the 33 cohort scenes it takes the labelled 100 m cells of the component-A dataset (EPSG:32632),
selects the SLSTR granule closest in time within +/-60 minutes and assigns each cell its nearest valid
centre within 1,500 m (rules identical to phase 0). Cells without a centre are dropped, never imputed.
It also computes, for every municipal cell, the area of its intersection with uhai.suhi_rural_reference
(EPSG:3003, transformed explicitly to EPSG:32632), used only for the secondary derived-SUHI metric.
Read-only on the database.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_dataset --a-dataset data/reports/suhi-a-dataset-20261110-run02 \
       --b-dataset data/reports/suhi-b-dataset-20261110-run02 --output data/reports/lst-fusion-dataset-20261112
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import (
    connection,
    log,
    save_json,
    sha,
    source_file,
)  # noqa: E402
from models.lst_fusion.fusion_phase0 import (
    MAX_DISTANCE_M,
    PROTOCOL,
    S3_SQL,
    WINDOW,
    assign_nearest,  # noqa: E402
    candidate_granules,
    select_granule,
)

CELL = 100.0
RURAL_SQL = """
WITH rural AS (SELECT ST_Union(ST_Transform(geom, 32632)) AS g FROM uhai.suhi_rural_reference),
cells AS (
  SELECT c.cell_row, c.cell_col,
         ST_MakeEnvelope(c.x - 50, c.y - 50, c.x + 50, c.y + 50, 32632) AS g
  FROM unnest(%(rows)s::int[], %(cols)s::int[], %(xs)s::float8[], %(ys)s::float8[]) AS c(cell_row, cell_col, x, y)
)
SELECT cells.cell_row, cells.cell_col, ST_Area(ST_Intersection(cells.g, rural.g)) AS rural_area
FROM cells, rural
WHERE cells.g && rural.g AND ST_Intersects(cells.g, rural.g)
"""
S3_COLUMNS = ["s3_lst", "s3_distance", "s3_offset_s"]


def attach_s3(
    cells: pd.DataFrame,
    rows: pd.DataFrame,
    landsat_time: pd.Timestamp,
    municipal_xy: np.ndarray,
):
    """Add SLSTR columns to labelled cells; returns (cells with S3 only, granule record)."""
    chosen = select_granule(candidate_granules(rows, landsat_time, municipal_xy))
    if chosen is None:
        return cells.iloc[0:0].assign(**{c: [] for c in S3_COLUMNS}), None
    g = rows[rows.extraction_id == chosen["extraction_id"]].reset_index(drop=True)
    index, distance = assign_nearest(
        cells[["x", "y"]].to_numpy(float), g[["x", "y"]].to_numpy(float), MAX_DISTANCE_M
    )
    keep = index >= 0
    out = cells[keep].copy()
    centre = g.iloc[index[keep]]
    out["s3_lst"] = centre.lst.to_numpy(float)
    out["s3_uncertainty"] = centre.uncertainty.to_numpy(float)
    out["s3_distance"] = distance[keep]
    out["s3_offset_s"] = (
        (centre.row_reference_at - landsat_time).dt.total_seconds().to_numpy()
    )
    out["s3_observation_id"] = centre.pkid.to_numpy()
    out["s3_extraction_id"] = chosen["extraction_id"]
    return out, chosen


def main(args):
    a_dir, b_dir, out = args.a_dataset, args.b_dataset, args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    extraction = json.loads((a_dir / "extraction.json").read_text())
    if extraction["status"] != "complete":
        raise ValueError("A dataset incomplete")
    for name, digest in extraction["artifacts"].items():
        if sha(a_dir / name) != digest:
            raise ValueError(f"A dataset hash mismatch: {name}")
    b_manifest = json.loads((b_dir / "manifest.json").read_text())
    for name, digest in b_manifest["artifacts"].items():
        if sha(b_dir / name) != digest:
            raise ValueError(f"B dataset hash mismatch: {name}")
    static_dir = Path(extraction["static_dir"])
    if (
        sha(static_dir / "cells.parquet")
        != json.loads((static_dir / "manifest.json").read_text())["artifacts"][
            "cells.parquet"
        ]
    ):
        raise ValueError("Static cells hash mismatch")

    municipal = pd.read_parquet(static_dir / "cells.parquet")
    municipal_xy = municipal[["x", "y"]].to_numpy(float)
    bbox = dict(
        xmin=municipal.x.min() - MAX_DISTANCE_M,
        ymin=municipal.y.min() - MAX_DISTANCE_M,
        xmax=municipal.x.max() + MAX_DISTANCE_M,
        ymax=municipal.y.max() + MAX_DISTANCE_M,
    )
    b_scenes = pd.read_parquet(b_dir / "scenes.parquet").set_index(
        "landsat_extraction_id"
    )
    scenes = [s for s in extraction["scenes"] if s["status"] == "complete"]

    out.mkdir(parents=True)
    (out / "scenes").mkdir()
    for path in [
        Path(__file__),
        source_file("fusion_phase0.py"),
        source_file("common.py"),
        PROTOCOL,
    ]:
        shutil.copy2(path, out / path.name)

    records = []
    with connection() as conn:
        weights = pd.DataFrame(
            conn.execute(
                RURAL_SQL,
                dict(
                    rows=municipal.cell_row.tolist(),
                    cols=municipal.cell_col.tolist(),
                    xs=municipal.x.tolist(),
                    ys=municipal.y.tolist(),
                ),
            ).fetchall(),
            columns=["cell_row", "cell_col", "rural_area"],
        )
        weights = weights[weights.rural_area > 0].reset_index(drop=True)
        total = float(
            conn.execute(
                "SELECT sum(ST_Area(ST_Transform(geom, 32632))) "
                "FROM uhai.suhi_rural_reference"
            ).fetchone()[0]
        )
        log(
            f"Rural weights: {len(weights)} cells, {weights.rural_area.sum() / 1e6:.4f} km2 "
            f"(reference {total / 1e6:.4f} km2 in EPSG:32632)"
        )
        # Boundary cells whose centre lies outside the municipality are not in the grid (no labels, no
        # predictors); their share of the rural reference is reported. Integrity guard, not a model choice.
        rural_covered = float(weights.rural_area.sum() / total)
        if rural_covered < 0.99:
            raise ValueError(
                f"Municipal cells cover only {rural_covered:.4f} of the rural reference"
            )
        weights.to_parquet(out / "rural_weights.parquet", index=False)

        for scene in sorted(scenes, key=lambda s: s["observed_at"]):
            when = pd.Timestamp(scene["observed_at"])
            cells = pd.read_parquet(a_dir / scene["path"])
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
            data, chosen = attach_s3(cells, rows, when, municipal_xy)
            b = b_scenes.loc[scene["extraction_id"]]
            if not np.isclose(
                b.municipal_median, cells.municipal_median.iloc[0], atol=1e-4
            ):
                raise ValueError(
                    f"Municipal median differs between A and B for {scene['extraction_id']}"
                )
            data["rural_temperature"] = float(b.rural_temperature)
            path = f"scenes/{scene['extraction_id']}.parquet"
            data.to_parquet(out / path, index=False, compression="zstd")
            records.append(
                dict(
                    extraction_id=scene["extraction_id"],
                    date=str(when.date()),
                    path=path,
                    labelled_cells=len(cells),
                    cells_with_s3=len(data),
                    slstr_extraction_id=chosen and chosen["extraction_id"],
                    median_offset_s=chosen and chosen["median_offset_s"],
                )
            )
            log(f"{when.date()}: {len(data)}/{len(cells)} labelled cells with S3")

    artifacts = {
        p.relative_to(out).as_posix(): sha(p)
        for p in sorted(out.rglob("*"))
        if p.is_file()
    }
    save_json(
        out / "dataset.json",
        dict(
            status="complete",
            protocol_sha256=sha(PROTOCOL),
            a_dataset=str(a_dir),
            a_extraction_sha256=sha(a_dir / "extraction.json"),
            b_dataset=str(b_dir),
            b_manifest_sha256=sha(b_dir / "manifest.json"),
            static_dir=str(static_dir),
            all_landsat_times=[s["observed_at"] for s in extraction["scenes"]],
            rule=dict(
                window_minutes=60, max_distance_m=MAX_DISTANCE_M, crs="EPSG:32632"
            ),
            scenes=records,
            rural_reference_area_m2=total,
            rural_reference_share_in_cells=rural_covered,
            environment={
                p: importlib.metadata.version(p)
                for p in ["numpy", "pandas", "scipy", "psycopg", "pyarrow"]
            },
            artifacts=artifacts,
        ),
    )
    log(
        f"Rows with S3: {sum(r['cells_with_s3'] for r in records)} of "
        f"{sum(r['labelled_cells'] for r in records)}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--a-dataset", type=Path, required=True)
    parser.add_argument("--b-dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
