"""Export per-date A, B, SUHI and SHAP maps for the Web GIS (read-only, file based).

The backend serves these JSON files without numerical libraries; nothing is
written to the database.

Model maps are temporally cross-fitted: the 33 acquisition dates are split
into the same 5 time folds as component A's validation, and every date is
predicted (and explained with SHAP) by an XGBoost model trained without its
time fold and without acquisitions within 24 hours of it. Cells of the same
place on other dates were seen in training, so these maps are "date held
out", not spatially independent. B(t) is the leave-one-block-out Ridge
prediction of component B.

Layers per date (values in °C, stored as integer hundredths, null = no value):

    lst              observed     Landsat LST of the cell
    a_observed       derived      LST - municipal median
    suhi_observed    derived      LST - adopted rural reference
    a_predicted      model        XGBoost, date held out
    suhi_predicted   model        a_predicted + B predicted
    shap_<group>     explanation  sum of SHAP values of a feature group

    models/.venv/bin/python -m models.ab.export_maps --a-dataset data/reports/suhi-a-dataset-20261110-run02 \
        --b-dataset data/reports/suhi-b-dataset-20261110-run02 --ab-model data/reports/suhi-ab-model-20261110-run02 \
        --output data/reports/suhi-maps-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha
from models.ab.spatial_common import FEATURES, GROUPS, POLICY, Grid
from models.ab import spatial_train as st

SCALE = 100  # values are stored as integer hundredths of a degree
GROUP_IDS = {
    "vegetation": "shap_vegetation",
    "built-up": "shap_built_up",
    "cropland/bare soil": "shap_cropland",
    "water": "shap_water",
    "optical brightness": "shap_brightness",
    "terrain": "shap_terrain",
    "solar geometry": "shap_solar",
}
LAYERS = [
    dict(
        id="lst",
        label="Land surface temperature (Landsat)",
        kind="observed",
        palette="sequential",
        description="Area mean of quality-screened Landsat LST on the 100 m cell.",
    ),
    dict(
        id="a_observed",
        label="Anomaly A (observed)",
        kind="derived",
        palette="diverging",
        description="LST minus the median LST of valid municipal cells of the same acquisition.",
    ),
    dict(
        id="suhi_observed",
        label="SUHI (observed)",
        kind="derived",
        palette="diverging",
        description="LST minus the adopted rural reference of the same acquisition.",
    ),
    dict(
        id="a_predicted",
        label="Anomaly A (model)",
        kind="model",
        palette="diverging",
        description="XGBoost prediction from surface and terrain predictors; this date was held out of training.",
    ),
    dict(
        id="suhi_predicted",
        label="SUHI (model)",
        kind="model",
        palette="diverging",
        description="Predicted A plus predicted scene intensity B (leave-one-block-out Ridge).",
    ),
] + [
    dict(
        id=GROUP_IDS[g],
        label=f"SHAP: {g}",
        kind="explanation",
        palette="diverging",
        description=f"Sum of SHAP contributions of the {g} feature group to the predicted A ({', '.join(cols)}).",
    )
    for g, cols in GROUPS.items()
]


def verified(directory: Path, manifest: str) -> dict:
    m = json.loads((directory / manifest).read_text())
    for name, digest in m["artifacts"].items():
        if sha(directory / name) != digest:
            raise ValueError(f"Hash mismatch: {directory / name}")
    return m


def encode(values: np.ndarray) -> list:
    return [
        None if not np.isfinite(v) else int(round(float(v) * SCALE)) for v in values
    ]


def main(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    a_report = verified(args.a_dataset, "extraction.json")
    verified(args.b_dataset, "manifest.json")
    verified(args.ab_model, "manifest.json")
    static_dir = Path(a_report["static_dir"])
    static_info = json.loads((static_dir / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    cells = pd.read_parquet(static_dir / "cells.parquet")
    position = {(int(r), int(c)): i for i, (r, c) in enumerate(zip(cells.iy, cells.ix))}

    scenes = [s for s in a_report["scenes"] if s["status"] == "complete"]
    data = pd.concat(
        [pd.read_parquet(args.a_dataset / s["path"]) for s in scenes], ignore_index=True
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    anchor = min(pd.Timestamp(s["observed_at"]) for s in a_report["scenes"]).date()
    data, _ = st.assign_folds(data, grid, anchor)

    b_pred = pd.read_parquet(args.ab_model / "b_predictions.parquet").set_index("date")
    b_scenes = pd.read_parquet(args.b_dataset / "scenes.parquet").set_index("date")

    import shap

    predicted = np.full(len(data), np.nan)
    contributions = np.full((len(data), len(GROUPS)), np.nan)
    rng = np.random.default_rng(st.SEED)
    seconds = (
        (data.observed_at - pd.Timestamp("1970-01-01", tz="UTC"))
        .dt.total_seconds()
        .to_numpy()
    )
    for k in range(st.FOLDS):
        test = (data.time_fold == k).to_numpy()
        embargo = np.zeros(len(data), bool)
        for t in np.unique(seconds[test]):
            embargo |= np.abs(seconds - t) <= st.EMBARGO_SECONDS
        train = st.subsample(data[~test & ~embargo], rng)
        model = st.fit("xgboost", train, st.date_weights(train))
        x = data.loc[test, FEATURES]
        predicted[test] = model.predict(x)
        values = shap.TreeExplainer(model).shap_values(x)
        for j, cols in enumerate(GROUPS.values()):
            contributions[test, j] = values[:, [FEATURES.index(c) for c in cols]].sum(
                axis=1
            )
        log(
            f"Time fold {k}: {int(test.sum())} cells / {data.date[test].nunique()} dates predicted"
        )

    out.mkdir(parents=True)
    (out / "dates").mkdir()
    dates, ranges = [], {layer["id"]: [] for layer in LAYERS}
    for date, rows in data.groupby("date").indices.items():
        frame = data.iloc[rows]
        rural = (
            float(b_scenes.loc[date, "rural_temperature"])
            if pd.notna(b_scenes.loc[date, "rural_temperature"])
            else None
        )
        b_obs = float(b_pred.loc[date, "target_b"]) if date in b_pred.index else None
        b_hat = (
            float(b_pred.loc[date, "pred_ridge_s2"]) if date in b_pred.index else None
        )
        layer_values = {
            "lst": frame.landsat_temperature.to_numpy(),
            "a_observed": frame.target_a.to_numpy(),
            "suhi_observed": (
                (frame.landsat_temperature - rural).to_numpy()
                if rural is not None
                else None
            ),
            "a_predicted": predicted[rows],
            "suhi_predicted": predicted[rows] + b_hat if b_hat is not None else None,
        }
        for j, g in enumerate(GROUPS):
            layer_values[GROUP_IDS[g]] = contributions[rows, j]
        index = np.array(
            [position[(int(a), int(b))] for a, b in zip(frame.iy, frame.ix)]
        )
        payload = {}
        for layer in LAYERS:
            values = layer_values[layer["id"]]
            if values is None:
                continue
            full = np.full(len(cells), np.nan)
            full[index] = values
            payload[layer["id"]] = encode(full)
            ranges[layer["id"]].append(values[np.isfinite(values)])
        path = out / "dates" / f"{date}.json"
        path.write_text(
            json.dumps(
                dict(date=date, scale=1 / SCALE, layers=payload), separators=(",", ":")
            )
        )
        err = np.abs(predicted[rows] - frame.target_a.to_numpy())
        urban = frame.urban_eval.to_numpy(bool)
        dates.append(
            dict(
                date=date,
                observed_at=frame.observed_at.iloc[0].isoformat(),
                landsat_extraction_id=int(frame.landsat_extraction_id.iloc[0]),
                cells=len(frame),
                municipal_median=float(frame.municipal_median.iloc[0]),
                rural_temperature=rural,
                b_observed=b_obs,
                b_predicted=b_hat,
                urban_suhi_observed=(
                    float((frame.landsat_temperature[urban] - rural).mean())
                    if rural is not None
                    else None
                ),
                a_mae=float(err.mean()),
                layers=sorted(payload),
                file=str(path.relative_to(out)),
            )
        )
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
    index = dict(
        version=POLICY["version"],
        created_at=pd.Timestamp.now(tz="UTC").isoformat(),
        target="SUHI(x,t) = A(x,t) + B(t); A = LST - municipal median; B = municipal median - adopted rural reference",
        rural_reference="uhai.suhi_rural_reference, area-weighted mean (adopted, maintainer decision 2026-11-10)",
        model_maps=(
            "XGBoost, temporally cross-fitted: each date predicted by a model trained without its 5-fold "
            "time fold and a 24 h embargo; the same places on other dates were seen in training."
        ),
        b_model="Ridge on Sentinel-2 scene descriptors, leave-one-8-day-block-out",
        value_scale=1 / SCALE,
        layers=LAYERS,
        dates=dates,
        inputs={
            str(p): sha(p / m)
            for p, m in [
                (args.a_dataset, "extraction.json"),
                (args.b_dataset, "manifest.json"),
                (args.ab_model, "manifest.json"),
            ]
        },
        limits=[
            "Daytime Landsat overpass only (about 11-12 local time).",
            "Associations, not causal effects: SHAP explains the model, not interventions.",
            "Only cells with valid Landsat LST and complete predictors have values; no gap filling.",
        ],
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "xgboost", "shap"]
        },
    )
    save_json(out / "index.json", index)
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
        f"Exported {len(dates)} dates, {len(LAYERS)} layers; mean temporal-OOF A MAE "
        f"{np.mean([d['a_mae'] for d in dates]):.3f} C"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--a-dataset", type=Path, required=True)
    parser.add_argument("--b-dataset", type=Path, required=True)
    parser.add_argument("--ab-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
