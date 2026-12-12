"""How many days could Hypothesis 2 map? Coverage counts only, no model (read-only on the database).

For every daytime Sentinel-3 SLSTR granule of the delivery, applies the phase-0 rules (quality rule of
fusion_phase0.S3_SQL, nearest valid centre within 1,500 m of each municipal 100 m cell, EPSG:32632) and
computes the share of municipal cells that would receive s3_lst. A UTC day is mappable if at least one
granule reaches 80%. Days are split into: Landsat cohort (33 dates used for validation), Landsat acquired
but unusable, and no Landsat acquisition. Sentinel-2 availability (at least one acquisition within
+/-15 days, needed for the composite) is a necessary, not sufficient, condition and is reported separately.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_mappable_days --dataset data/reports/suhi-a-dataset-20261110-run02 \
       --output data/reports/lst-fusion-mappable-days-20261112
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
    MIN_CELL_COVERAGE,
    S3_SQL,
    assign_nearest,
)  # noqa: E402

THRESHOLDS = [0.5, 0.8, 0.95]
S2_WINDOW_DAYS = 15


def main(args):
    source, out = args.dataset, args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    extraction = json.loads((source / "extraction.json").read_text())
    for name, digest in extraction["artifacts"].items():
        if sha(source / name) != digest:
            raise ValueError(f"Dataset hash mismatch: {name}")
    static_dir = Path(extraction["static_dir"])
    municipal = pd.read_parquet(static_dir / "cells.parquet")
    cells_xy = municipal[["x", "y"]].to_numpy(float)
    bbox = dict(
        xmin=municipal.x.min() - MAX_DISTANCE_M,
        ymin=municipal.y.min() - MAX_DISTANCE_M,
        xmax=municipal.x.max() + MAX_DISTANCE_M,
        ymax=municipal.y.max() + MAX_DISTANCE_M,
    )
    inventory = json.loads((source / "satellite_inventory.json").read_text())
    s2_days = sorted(
        {pd.Timestamp(s[3]).date() for s in inventory if s[4] == "SENTINEL_2"}
    )
    landsat = {
        pd.Timestamp(s["observed_at"]).date(): s["status"] for s in extraction["scenes"]
    }

    out.mkdir(parents=True)
    for path in [Path(__file__), source_file("fusion_phase0.py")]:
        shutil.copy2(path, out / path.name)

    with connection() as conn:
        rows = pd.DataFrame(
            conn.execute(
                S3_SQL,
                dict(
                    start=pd.Timestamp("2000-01-01", tz="UTC"),
                    end=pd.Timestamp("2100-01-01", tz="UTC"),
                    **bbox,
                ),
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
    log(
        f"Valid daytime centres: {len(rows)} in {rows.extraction_id.nunique()} granules"
    )

    granules = []
    for extraction_id, g in rows.groupby("extraction_id"):
        index, _ = assign_nearest(
            cells_xy, g[["x", "y"]].to_numpy(float), MAX_DISTANCE_M
        )
        when = g.row_reference_at.median()
        granules.append(
            dict(
                extraction_id=int(extraction_id),
                time=when,
                day=when.date(),
                coverage=float((index >= 0).mean()),
                centres=len(g),
            )
        )
    granules = pd.DataFrame(granules)
    granules.to_csv(out / "granules.csv", index=False)

    days = (
        granules.groupby("day")
        .agg(best_coverage=("coverage", "max"), granules=("coverage", "size"))
        .reset_index()
    )
    s2 = np.array(s2_days, dtype="datetime64[D]")
    days["s2_within_15_days"] = [
        bool((np.abs((s2 - np.datetime64(d, "D")).astype(int)) <= S2_WINDOW_DAYS).any())
        for d in days.day
    ]
    days["landsat"] = [
        (
            "cohort"
            if landsat.get(d) == "complete"
            else "unusable" if d in landsat else "none"
        )
        for d in days.day
    ]
    days["month"] = pd.to_datetime(days.day).dt.strftime("%Y-%m")
    days.to_csv(out / "days.csv", index=False)

    mappable = days[days.best_coverage >= MIN_CELL_COVERAGE]
    summary = dict(
        period=[str(days.day.min()), str(days.day.max())],
        days_with_valid_s3=len(days),
        by_threshold={
            str(t): dict(
                all=int((days.best_coverage >= t).sum()),
                without_usable_landsat=int(
                    ((days.best_coverage >= t) & (days.landsat != "cohort")).sum()
                ),
            )
            for t in THRESHOLDS
        },
        mappable_80=dict(
            total=len(mappable),
            cohort=int((mappable.landsat == "cohort").sum()),
            landsat_unusable=int((mappable.landsat == "unusable").sum()),
            no_landsat=int((mappable.landsat == "none").sum()),
            without_usable_landsat_and_s2=int(
                ((mappable.landsat != "cohort") & mappable.s2_within_15_days).sum()
            ),
        ),
        mappable_80_by_month=mappable[mappable.landsat != "cohort"]
        .groupby("month")
        .size()
        .to_dict(),
        landsat_cohort_dates_not_mappable=sorted(
            str(d)
            for d, s in landsat.items()
            if s == "complete" and d not in set(mappable.day)
        ),
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scipy", "psycopg"]
        },
    )
    save_json(out / "report.json", summary)
    save_json(
        out / "manifest.json",
        dict(
            status="complete",
            artifacts={
                p.name: sha(p)
                for p in sorted(out.iterdir())
                if p.name != "manifest.json"
            },
        ),
    )
    log(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
