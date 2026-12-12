"""Phase 0 of the Hypothesis 2 protocol (models/lst_fusion/PROTOCOLLO_IPOTESI_2.md): feasibility counts only.

For each of the 33 cohort scenes of the component-A dataset it finds the valid daytime Sentinel-3 SLSTR
centres within +/-60 minutes of the Landsat acquisition, selects the granule closest in time, assigns
every municipal 100 m cell (EPSG:32632) to its nearest valid centre within 1,500 m and reports coverage.
Nothing is trained, imputed or written to the database (read-only queries).

Continuation rule (protocol, section 5): proceed if at least 20 dates have an SLSTR value on at least
80% of the municipal cells.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_phase0 --dataset data/reports/suhi-a-dataset-20261110-run02 \
       --output data/reports/lst-fusion-phase0-20261112
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from models.shared.common import (
    connection,
    log,
    save_json,
    sha,
    source_file,
)  # noqa: E402

PROTOCOL = Path(__file__).resolve().parent / "PROTOCOLLO_IPOTESI_2.md"
WINDOW = timedelta(minutes=60)
MAX_DISTANCE_M = 1500.0
MIN_CELL_COVERAGE = 0.80
MIN_DATES = 20

# Same quality rule as audits/audit_suhi_thermal_coverage.py, plus flag_day ("daytime granules").
# Centres are transformed explicitly from EPSG:4326 to EPSG:32632.
S3_SQL = """
SELECT o.pkid, o.fk_satellite_extraction, o.row_reference_at, o.surface_temperature, o.uncertainty,
       ST_X(ST_Transform(o.geom, 32632)) AS x, ST_Y(ST_Transform(o.geom, 32632)) AS y
FROM uhai.sentinel3_observation o
JOIN uhai.satellite_extraction e ON e.pkid = o.fk_satellite_extraction
WHERE e.import_status = 'completed' AND e.validation_status <> 'rejected'
  AND o.row_reference_at BETWEEN %(start)s AND %(end)s
  AND o.flag_day AND o.flag_land
  AND NOT o.flag_ocean AND NOT o.flag_inland_water AND NOT o.flag_unfilled AND NOT o.flag_cosmetic
  AND NOT o.flag_duplicate AND NOT o.flag_twilight AND NOT o.flag_snow AND NOT o.flag_summary_cloud
  AND NOT o.flag_summary_pointing
  AND o.surface_temperature IS NOT NULL AND o.uncertainty <= 3
  AND ST_Transform(o.geom, 32632) && ST_MakeEnvelope(%(xmin)s, %(ymin)s, %(xmax)s, %(ymax)s, 32632)
ORDER BY o.fk_satellite_extraction, o.pkid
"""


def assign_nearest(cells_xy: np.ndarray, centres_xy: np.ndarray, max_distance: float):
    """Index of the nearest centre for each cell and its distance; -1 / inf beyond max_distance."""
    if len(centres_xy) == 0:
        return np.full(len(cells_xy), -1), np.full(len(cells_xy), np.inf)
    distance, index = cKDTree(centres_xy).query(cells_xy, k=1)
    index = np.where(distance <= max_distance, index, -1)
    return index, np.where(index >= 0, distance, np.inf)


def candidate_granules(
    rows: pd.DataFrame, landsat_time: pd.Timestamp, cells_xy: np.ndarray
) -> list[dict]:
    """Granules with at least one valid centre within MAX_DISTANCE_M of a municipal cell."""
    out = []
    for extraction_id, g in rows.groupby("extraction_id", sort=True):
        index, _ = assign_nearest(
            cells_xy, g[["x", "y"]].to_numpy(float), MAX_DISTANCE_M
        )
        if (index >= 0).any():
            offsets = (g.row_reference_at - landsat_time).dt.total_seconds().to_numpy()
            out.append(
                dict(
                    extraction_id=int(extraction_id),
                    median_offset_s=float(np.median(offsets)),
                    min_offset_s=float(offsets.min()),
                    max_offset_s=float(offsets.max()),
                    centres=int(len(g)),
                    cell_coverage=float((index >= 0).mean()),
                )
            )
    return out


def select_granule(candidates: list[dict]) -> dict | None:
    """Protocol rule: the granule closest in time (|median offset|); ties broken by extraction id."""
    if not candidates:
        return None
    return min(
        candidates, key=lambda c: (abs(c["median_offset_s"]), c["extraction_id"])
    )


def main(args):
    source, out = args.dataset, args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    extraction = json.loads((source / "extraction.json").read_text())
    if extraction["status"] != "complete":
        raise ValueError("Dataset extraction incomplete")
    for name, digest in extraction["artifacts"].items():
        if sha(source / name) != digest:
            raise ValueError(f"Dataset hash mismatch: {name}")
    static_dir = Path(extraction["static_dir"])
    static_manifest = json.loads((static_dir / "manifest.json").read_text())
    if (
        sha(static_dir / "cells.parquet")
        != static_manifest["artifacts"]["cells.parquet"]
    ):
        raise ValueError("Static cells hash mismatch")

    cells = pd.read_parquet(
        static_dir / "cells.parquet"
    )  # municipal 100 m cells, centres in EPSG:32632
    cells_xy = cells[["x", "y"]].to_numpy(float)
    bbox = dict(
        xmin=cells.x.min() - MAX_DISTANCE_M,
        ymin=cells.y.min() - MAX_DISTANCE_M,
        xmax=cells.x.max() + MAX_DISTANCE_M,
        ymax=cells.y.max() + MAX_DISTANCE_M,
    )
    scenes = [s for s in extraction["scenes"] if s["status"] == "complete"]
    log(f"Cohort scenes: {len(scenes)}, municipal cells: {len(cells)}")

    out.mkdir(parents=True)
    for path in [Path(__file__), source_file("common.py"), PROTOCOL]:
        shutil.copy2(path, out / path.name)

    per_date, all_candidates = [], []
    with connection() as conn:
        for scene in sorted(scenes, key=lambda s: s["observed_at"]):
            when = pd.Timestamp(scene["observed_at"])
            labelled = pd.read_parquet(source / scene["path"], columns=["x", "y"])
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
            candidates = candidate_granules(rows, when, cells_xy)
            chosen = select_granule(candidates)
            record = dict(
                date=str(when.date()),
                landsat_extraction_id=scene["extraction_id"],
                landsat_observed_at=when.isoformat(),
                candidate_granules=len(candidates),
                slstr_extraction_id=None,
                median_offset_s=None,
                centres_in_area=0,
                centres_assigned=0,
                municipal_coverage=0.0,
                labelled_coverage=0.0,
                distance_p50_m=None,
                distance_p90_m=None,
                distance_max_m=None,
            )
            if chosen:
                g = rows[rows.extraction_id == chosen["extraction_id"]]
                centres = g[["x", "y"]].to_numpy(float)
                index, distance = assign_nearest(cells_xy, centres, MAX_DISTANCE_M)
                lab_index, _ = assign_nearest(
                    labelled[["x", "y"]].to_numpy(float), centres, MAX_DISTANCE_M
                )
                ok = index >= 0
                record.update(
                    slstr_extraction_id=chosen["extraction_id"],
                    median_offset_s=chosen["median_offset_s"],
                    centres_in_area=int(len(g)),
                    centres_assigned=int(np.unique(index[ok]).size),
                    municipal_coverage=float(ok.mean()),
                    labelled_coverage=float((lab_index >= 0).mean()),
                    distance_p50_m=(
                        float(np.percentile(distance[ok], 50)) if ok.any() else None
                    ),
                    distance_p90_m=(
                        float(np.percentile(distance[ok], 90)) if ok.any() else None
                    ),
                    distance_max_m=float(distance[ok].max()) if ok.any() else None,
                )
            record["meets_coverage"] = record["municipal_coverage"] >= MIN_CELL_COVERAGE
            per_date.append(record)
            all_candidates += [
                dict(date=record["date"], chosen=c is chosen, **c) for c in candidates
            ]
            log(
                f"{record['date']}: {len(candidates)} granules, coverage {record['municipal_coverage']:.3f}"
            )

    frame = pd.DataFrame(per_date)
    frame.to_csv(out / "per_date.csv", index=False)
    pd.DataFrame(all_candidates).to_csv(out / "candidate_granules.csv", index=False)
    qualifying = int(frame.meets_coverage.sum())
    decision = "proceed" if qualifying >= MIN_DATES else "stop"
    report = dict(
        protocol="models/lst_fusion/PROTOCOLLO_IPOTESI_2.md",
        protocol_sha256=sha(PROTOCOL),
        phase=0,
        dataset=str(source),
        dates=len(frame),
        municipal_cells=len(cells),
        rule=dict(
            window_minutes=60,
            max_distance_m=MAX_DISTANCE_M,
            min_cell_coverage=MIN_CELL_COVERAGE,
            min_dates=MIN_DATES,
        ),
        dates_with_any_slstr=int((frame.candidate_granules > 0).sum()),
        dates_meeting_coverage=qualifying,
        decision=decision,
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scipy", "psycopg"]
        },
    )
    save_json(out / "report.json", report)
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
    log(f"Dates meeting coverage: {qualifying}/{len(frame)} -> {decision}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
