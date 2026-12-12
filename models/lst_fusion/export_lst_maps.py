"""Export Hypothesis 2 maps (LST and SUHI estimated by M1) for the Web GIS. File based, read-only on the database.

Model: M1 (Ridge on Sentinel-3 inputs and the 28 covariates), the reference model of the Hypothesis 2 protocol
(models/lst_fusion/PROTOCOLLO_IPOTESI_2.md). Nothing about the model is changed or tuned here.

Two kinds of days, on the fixed 100 m EPSG:32632 grid:

* Cohort dates (33 Landsat dates): LST estimated by a Ridge trained without the date's time fold and without
  acquisitions within 24 h (date held out; the same places on other dates were seen). Observed LST and SUHI are
  exported next to the estimates, with the per-date errors.
* Days without a usable Landsat scene: LST estimated by M1 trained once on all 33 cohort dates (the training of
  the external test). The maps refer to the nominal Landsat overpass time NOMINAL_UTC (median of the cohort
  acquisition times): solar geometry and the Sentinel-3 time offset are computed for that time, and only daytime
  Sentinel-3 granules within +/-60 minutes are used, as in training. A day is exported when the chosen granule
  covers >= 80% of the municipal cells.

Estimated SUHI = estimated LST minus the estimated rural reference (estimated LST averaged with weights equal to
each cell's area of intersection with uhai.suhi_rural_reference); exported only when cells with an estimate cover
>= 80% of the rural reference area. No value is imputed: cells without a complete input stay empty.

    models/.venv/bin/python -m models.lst_fusion.export_lst_maps --fusion-dataset data/reports/lst-fusion-dataset-20261112 \
        --cv data/reports/lst-fusion-model-20261112 --external-test data/reports/lst-fusion-external-test-20261112 \
        --output data/reports/lst-maps-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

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
from models.lst_fusion.fusion_train import INPUTS, SEASONS, TARGET, fit_ml  # noqa: E402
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
from models.ab.spatial_dataset import INVENTORY_SQL, composite, s2_cells  # noqa: E402
from models.ab.spatial_train import (
    EMBARGO_SECONDS,
    FOLDS,
    SEED,
    assign_folds,
    date_weights,
    subsample,
)  # noqa: E402

SCALE = 100  # integer hundredths of a degree Celsius
NOMINAL_UTC = time(9, 53, 18)  # median acquisition time of the 33 cohort scenes
MIN_RURAL_COVERAGE = 0.80
COLLECTION = "lst-sentinel3"
LAYERS = [
    dict(
        id="lst_model",
        label="Land surface temperature (model M1)",
        kind="model",
        palette="sequential",
        description="LST at 100 m estimated by M1 (Ridge on Sentinel-3 LST and surface covariates).",
    ),
    dict(
        id="suhi_model",
        label="SUHI (model M1)",
        kind="model",
        palette="diverging",
        description="Estimated LST minus the estimated adopted rural reference of the same day.",
    ),
    dict(
        id="s3_lst",
        label="Sentinel-3 LST (model input, about 1 km)",
        kind="observed",
        palette="sequential",
        description="Daytime Sentinel-3 SLSTR LST of the nearest valid pixel centre, assigned to each 100 m cell.",
    ),
    dict(
        id="lst_observed",
        label="Land surface temperature (Landsat)",
        kind="observed",
        palette="sequential",
        description="Area mean of quality-screened Landsat LST on the 100 m cell (Landsat dates only).",
    ),
    dict(
        id="suhi_observed",
        label="SUHI (observed)",
        kind="derived",
        palette="diverging",
        description="Landsat LST minus the adopted rural reference of the same acquisition (Landsat dates only).",
    ),
]


def encode(values: np.ndarray) -> list:
    return [
        None if not np.isfinite(v) else int(round(float(v) * SCALE)) for v in values
    ]


def rural_estimate(
    cells: pd.DataFrame, values: np.ndarray, weights: pd.DataFrame
) -> tuple[float | None, float]:
    """Area-weighted mean of `values` on the rural reference and the share of the reference covered."""
    w = (
        cells[["cell_row", "cell_col"]]
        .merge(weights, on=["cell_row", "cell_col"], how="left")
        .rural_area
    )
    w = w.fillna(0.0).to_numpy()
    ok = np.isfinite(values) & (w > 0)
    coverage = float(w[ok].sum() / weights.rural_area.sum())
    if coverage < MIN_RURAL_COVERAGE:
        return None, coverage
    return float(np.sum(w[ok] * values[ok]) / w[ok].sum()), coverage


def verified(directory: Path, listing: str) -> dict:
    meta = json.loads((directory / listing).read_text())
    for name, digest in meta["artifacts"].items():
        if sha(directory / name) != digest:
            raise ValueError(f"Hash mismatch: {directory / name}")
    return meta


def main(args):
    out = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    meta = verified(args.fusion_dataset, "dataset.json")
    cv = json.loads((args.cv / "report.json").read_text())
    verified(args.cv, "manifest.json")
    ext = json.loads((args.external_test / "report.json").read_text())
    verified(args.external_test, "manifest.json")
    a_dir = Path(meta["a_dataset"])
    a_ext = verified(a_dir, "extraction.json")
    static_dir = Path(a_ext["static_dir"])
    verified(static_dir, "manifest.json")
    static_info = json.loads((static_dir / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    lon, lat = static_info["grid_centre_lonlat"]
    fields = dict(np.load(static_dir / "static_grid.npz"))
    cells = pd.read_parquet(static_dir / "cells.parquet")
    iy, ix = cells.iy.to_numpy(), cells.ix.to_numpy()
    municipal_xy = cells[["x", "y"]].to_numpy(float)
    bbox = dict(
        xmin=cells.x.min() - MAX_DISTANCE_M,
        ymin=cells.y.min() - MAX_DISTANCE_M,
        xmax=cells.x.max() + MAX_DISTANCE_M,
        ymax=cells.y.max() + MAX_DISTANCE_M,
    )
    weights = pd.read_parquet(args.fusion_dataset / "rural_weights.parquet")
    position = {
        (int(r), int(c)): i
        for i, (r, c) in enumerate(zip(cells.cell_row, cells.cell_col))
    }

    # ---- cohort: same folds as the Hypothesis 2 validation (time folds only, 24 h embargo) --------------
    keys = ["landsat_extraction_id", "cell_row", "cell_col"]
    full = pd.concat(
        [
            pd.read_parquet(
                a_dir / s["path"], columns=keys + ["date", "iy", "ix", "observed_at"]
            )
            for s in a_ext["scenes"]
            if s["status"] == "complete"
        ],
        ignore_index=True,
    )
    full["observed_at"] = pd.to_datetime(full.observed_at, utc=True)
    anchor = min(pd.Timestamp(t) for t in meta["all_landsat_times"]).date()
    full, _ = assign_folds(full, grid, anchor)
    data = pd.concat(
        [pd.read_parquet(args.fusion_dataset / s["path"]) for s in meta["scenes"]],
        ignore_index=True,
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    data = data.merge(
        full[keys + ["time_fold"]], on=keys, how="left", validate="one_to_one"
    )
    if (
        data.time_fold.isna().any()
        or not np.isfinite(data[INPUTS + [TARGET]].to_numpy(float)).all()
    ):
        raise ValueError("Missing fold or non-finite input in the cohort")
    seconds = (
        (data.observed_at - pd.Timestamp("1970-01-01", tz="UTC"))
        .dt.total_seconds()
        .to_numpy()
    )
    cohort_pred = np.full(len(data), np.nan)
    rng = np.random.default_rng(SEED)
    for k in range(FOLDS):
        held = (data.time_fold == k).to_numpy()
        embargo = np.zeros(len(data), bool)
        for t in np.unique(seconds[held]):
            embargo |= np.abs(seconds - t) <= EMBARGO_SECONDS
        train = subsample(data[~held & ~embargo], rng)
        model = fit_ml(
            "ridge", train, train[TARGET].to_numpy(float), date_weights(train)
        )
        cohort_pred[held] = model.predict(data.loc[held, INPUTS])
        log(
            f"Time fold {k}: {data.date[held].nunique()} dates estimated with the date held out"
        )

    # ---- final M1: identical to the external-test training (first draw of a fresh SEED generator) ------
    sample = subsample(data, np.random.default_rng(SEED))
    final = fit_ml(
        "ridge", sample, sample[TARGET].to_numpy(float), date_weights(sample)
    )

    out.mkdir(parents=True)
    (out / "dates").mkdir()
    for f in [
        Path(__file__),
        source_file("fusion_train.py"),
        source_file("fusion_dataset.py"),
        PROTOCOL,
    ]:
        shutil.copy2(f, out / f.name)
    entries, ranges, skipped = [], defaultdict(list), defaultdict(list)

    def write_day(
        day: str,
        observed_at: str,
        landsat: bool,
        frame: pd.DataFrame,
        layer_values: dict,
        values: list,
        granule: dict,
    ):
        index = np.array(
            [position[(int(r), int(c))] for r, c in zip(frame.cell_row, frame.cell_col)]
        )
        payload = {}
        for lid, v in layer_values.items():
            if v is None:
                continue
            full_values = np.full(len(cells), np.nan)
            full_values[index] = v
            payload[lid] = encode(full_values)
            ranges[lid].append(np.asarray(v)[np.isfinite(v)])
        path = out / "dates" / f"{day}.json"
        path.write_text(
            json.dumps(
                dict(date=day, scale=1 / SCALE, layers=payload), separators=(",", ":")
            )
        )
        season = SEASONS[int(day[5:7])]
        warnings = []
        if season == "winter":
            warnings.append(
                "Winter day: training contains a single winter date; expect larger errors."
            )
        if not landsat:
            warnings.append(
                "No Landsat observation on this day: every LST and SUHI value is a model estimate."
            )
        if "suhi_model" not in payload:
            warnings.append(
                "Estimated SUHI not available: estimates cover less than 80% of the rural reference."
            )
        entries.append(
            dict(
                date=day,
                observed_at=observed_at,
                landsat_observed=landsat,
                season=season,
                cells=int(len(frame)),
                layers=sorted(payload),
                warnings=warnings,
                values=values,
                sentinel3_extraction_id=granule["extraction_id"],
                file=str(path.relative_to(out)),
            )
        )

    # ---- cohort dates ---------------------------------------------------------------------------------
    for day, rows in data.groupby("date").indices.items():
        frame = data.iloc[rows]
        lst_hat, lst_obs = cohort_pred[rows], frame[TARGET].to_numpy(float)
        official = float(frame.rural_temperature.iloc[0])
        rural_hat, rural_cov = rural_estimate(frame, lst_hat, weights)
        suhi_hat = lst_hat - rural_hat if rural_hat is not None else None
        suhi_obs = lst_obs - official
        urban = frame.urban_eval.to_numpy(bool)
        values = [
            dict(
                id="lst_mae",
                label="LST error of the model on this date (MAE)",
                unit="°C",
                value=float(np.abs(lst_hat - lst_obs).mean()),
                signed=False,
            ),
            dict(
                id="suhi_mae",
                label="SUHI error of the model on this date (MAE)",
                unit="°C",
                value=(
                    float(np.abs(suhi_hat - suhi_obs).mean())
                    if suhi_hat is not None
                    else None
                ),
                signed=False,
            ),
            dict(
                id="rural_observed",
                label="Rural reference LST (observed)",
                unit="°C",
                value=official,
                signed=False,
            ),
            dict(
                id="rural_model",
                label="Rural reference LST (model)",
                unit="°C",
                value=rural_hat,
                signed=False,
            ),
            dict(
                id="urban_suhi_observed",
                label="Urban-polygon SUHI (observed)",
                unit="°C",
                value=float(suhi_obs[urban].mean()) if urban.any() else None,
                signed=True,
            ),
            dict(
                id="urban_suhi_model",
                label="Urban-polygon SUHI (model)",
                unit="°C",
                value=(
                    float(suhi_hat[urban].mean())
                    if suhi_hat is not None and urban.any()
                    else None
                ),
                signed=True,
            ),
            dict(
                id="s3_offset_min",
                label="Sentinel-3 minus Landsat time",
                unit="min",
                value=float(np.median(frame.s3_offset_s) / 60),
                signed=True,
            ),
        ]
        write_day(
            day,
            frame.observed_at.iloc[0].isoformat(),
            True,
            frame,
            dict(
                lst_model=lst_hat,
                suhi_model=suhi_hat,
                s3_lst=frame.s3_lst.to_numpy(float),
                lst_observed=lst_obs,
                suhi_observed=suhi_obs,
            ),
            values,
            dict(extraction_id=int(frame.s3_extraction_id.iloc[0])),
        )
    cohort_days = set(data.date)
    log(f"Cohort: {len(cohort_days)} dates written")

    # ---- days without a usable Landsat scene ------------------------------------------------------------
    with connection() as conn:
        readonly(conn)
        inventory = conn.execute(INVENTORY_SQL).fetchall()
        s2_by_acq = defaultdict(dict)
        for e in inventory:
            if e[4] == "SENTINEL_2":
                s2_by_acq[e[1]][int(e[9])] = e
        s2_acqs = sorted(
            ((acq, d[10][3]) for acq, d in s2_by_acq.items() if set(d) == {10, 20}),
            key=lambda a: (a[1], a[0]),
        )
        days = sorted(
            {
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT (row_reference_at AT TIME ZONE 'UTC')::date FROM uhai.sentinel3_observation "
                    "WHERE flag_day"
                ).fetchall()
            }
        )
        cache = {}
        window = timedelta(days=POLICY["s2_window_days"])
        for d in days:
            day = d.isoformat()
            if day in cohort_days:
                continue
            nominal = datetime.combine(d, NOMINAL_UTC, tzinfo=timezone.utc)
            rows = pd.DataFrame(
                conn.execute(
                    S3_SQL, dict(start=nominal - WINDOW, end=nominal + WINDOW, **bbox)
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
            chosen = select_granule(
                candidate_granules(rows, pd.Timestamp(nominal), municipal_xy)
            )
            if chosen is None or chosen["cell_coverage"] < MIN_CELL_COVERAGE:
                skipped["insufficient_sentinel3_coverage"].append(day)
                continue
            for acq, t in s2_acqs:
                if abs(t - nominal) <= window and acq not in cache:
                    s10, v10 = s2_cells(conn, s2_by_acq[acq][10], grid)
                    s20, v20 = s2_cells(conn, s2_by_acq[acq][20], grid)
                    cache[acq] = (np.minimum(s10, s20), np.concatenate([v10, v20]))
            bands, _, _ = composite(
                s2_acqs,
                cache,
                nominal,
                POLICY["s2_window_days"],
                POLICY["s2_cell_support"],
            )
            if bands is None:
                skipped["no_sentinel2_in_window"].append(day)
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
            elevation, azimuth = solar_position(nominal, lon, lat)
            incidence = cos_incidence(
                fields["eastness"],
                fields["northness"],
                fields["normal_up"],
                elevation,
                azimuth,
            )
            frame = cells.copy()
            frame["solar_elevation"] = elevation
            frame["cos_incidence"] = incidence[iy, ix]
            for key in FEATURES:
                if key in spectral:
                    frame[key] = spectral[key][iy, ix]
                elif key not in frame:
                    frame[key] = fields[key][iy, ix]
            frame = frame[
                np.isfinite(frame[FEATURES].to_numpy(float)).all(axis=1)
            ].reset_index(drop=True)
            frame, _ = attach_s3(frame, rows, pd.Timestamp(nominal), municipal_xy)
            if frame.empty:
                skipped["no_complete_cells"].append(day)
                continue
            lst_hat = final.predict(frame[INPUTS])
            rural_hat, rural_cov = rural_estimate(frame, lst_hat, weights)
            suhi_hat = lst_hat - rural_hat if rural_hat is not None else None
            urban = frame.urban_eval.to_numpy(bool)
            values = [
                dict(
                    id="rural_model",
                    label="Rural reference LST (model)",
                    unit="°C",
                    value=rural_hat,
                    signed=False,
                ),
                dict(
                    id="urban_suhi_model",
                    label="Urban-polygon SUHI (model)",
                    unit="°C",
                    value=(
                        float(suhi_hat[urban].mean())
                        if suhi_hat is not None and urban.any()
                        else None
                    ),
                    signed=True,
                ),
                dict(
                    id="s3_offset_min",
                    label="Sentinel-3 minus nominal overpass time",
                    unit="min",
                    value=float(np.median(frame.s3_offset_s) / 60),
                    signed=True,
                ),
                dict(
                    id="s3_coverage",
                    label="Municipal cells with Sentinel-3",
                    unit="%",
                    value=100 * chosen["cell_coverage"],
                    signed=False,
                ),
            ]
            write_day(
                day,
                nominal.isoformat(),
                False,
                frame,
                dict(
                    lst_model=lst_hat,
                    suhi_model=suhi_hat,
                    s3_lst=frame.s3_lst.to_numpy(float),
                ),
                values,
                chosen,
            )
            log(f"{day}: {len(frame)} cells")

    for layer in LAYERS:
        v = np.concatenate(ranges[layer["id"]])
        if layer["palette"] == "diverging":
            limit = float(np.percentile(np.abs(v), 98))
            layer["range"] = [-round(limit, 2), round(limit, 2)]
        else:
            layer["range"] = [
                round(float(np.percentile(v, 2)), 2),
                round(float(np.percentile(v, 98)), 2),
            ]
        layer["unit"] = "°C"
    entries.sort(key=lambda e: e["date"])
    (out / "grid.json").write_text(
        json.dumps(
            dict(
                srid=32632,
                cell_size=100,
                bounds=[grid.xmin, grid.ymin, grid.xmax, grid.ymax],
                shape=list(grid.shape),
                row_origin="north",
                iy=cells.iy.astype(int).tolist(),
                ix=cells.ix.astype(int).tolist(),
                cell_row=cells.cell_row.astype(int).tolist(),
                cell_col=cells.cell_col.astype(int).tolist(),
            ),
            separators=(",", ":"),
        )
    )
    lst_ext = ext["results"]["M1"]["date_macro_mae"]
    lst_cv = cv["results"]["M1"]["date_macro_mae"]
    suhi_cv = cv["derived_suhi"]["M1"]["date_macro_mae"]
    save_json(
        out / "index.json",
        dict(
            collection=COLLECTION,
            role="main",
            title="Estimated from Sentinel-3 (main model M1)",
            description=(
                f"LST at 100 m estimated by M1 from daytime Sentinel-3 LST and surface covariates, at the nominal "
                f"Landsat overpass time ({NOMINAL_UTC.strftime('%H:%M')} UTC, about 11 local time). Expected "
                f"error per date: LST {lst_ext:.2f} °C on cloudy test scenes never used in training "
                f"({lst_cv:.2f} °C in cross-validation), SUHI {suhi_cv:.2f} °C in cross-validation."
            ),
            created_at=pd.Timestamp.now(tz="UTC").isoformat(),
            value_scale=1 / SCALE,
            layers=LAYERS,
            dates=entries,
            kind_notes=dict(
                observed="Satellite observation (daytime overpass).",
                derived="Computed from Landsat observations; no model involved.",
                model=(
                    "Model estimate. Landsat dates: this date was held out of training (the same places on other "
                    "dates were not). Other days: no observation exists to check the estimate."
                ),
                explanation="Not used in this collection.",
            ),
            expected_error=dict(
                lst_external_test=lst_ext,
                lst_cross_validation=lst_cv,
                suhi_cross_validation=suhi_cv,
            ),
            skipped_days={k: len(v) for k, v in skipped.items()},
            limits=[
                "Daytime only, at the nominal Landsat overpass time.",
                "Land surface temperature, not air temperature.",
                "Training covers one year (October 2025 - October 2026) with a single winter date.",
                "Sentinel-3 pixels have no footprint in the delivery: each 100 m cell takes the nearest valid centre.",
                "Cells without a complete input stay empty; nothing is imputed.",
            ],
            inputs={
                str(p): sha(p / m)
                for p, m in [
                    (args.fusion_dataset, "dataset.json"),
                    (args.cv, "manifest.json"),
                    (args.external_test, "manifest.json"),
                ]
            },
            protocol_sha256=sha(PROTOCOL),
            environment={
                p: importlib.metadata.version(p)
                for p in ["numpy", "pandas", "scikit-learn", "psycopg"]
            },
        ),
    )
    save_json(
        out / "manifest.json",
        dict(
            status="complete",
            artifacts={
                str(f.relative_to(out)): sha(f)
                for f in sorted(out.rglob("*"))
                if f.is_file() and f.name != "manifest.json"
            },
        ),
    )
    log(
        f"Exported {len(entries)} days ({len(cohort_days)} Landsat dates); skipped "
        f"{ {k: len(v) for k, v in skipped.items()} }"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fusion-dataset", type=Path, required=True)
    parser.add_argument("--cv", type=Path, required=True)
    parser.add_argument("--external-test", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
