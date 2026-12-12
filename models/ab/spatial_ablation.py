"""Ablation of component A: base predictors versus base + urban covariates.

Every feature set is evaluated with the same spatio-temporal diagonal
cross-validation as spatial_train.py (same folds, buffer, embargo, fixed
hyperparameters, equal date weights, same training subsamples) and on exactly
the same rows: those complete for every compared set. The paired difference of
equal-date MAE gets a block-bootstrap 95% interval over 8-day time blocks.
Interpretation of the richest set uses SHAP on a final XGBoost model.

Urban covariates are static, so they are joined by grid cell from a static
directory produced by `spatial_static.py --ispra ...` (hash-verified); the
component A dataset itself is reused unchanged.

    models/.venv/bin/python -m models.ab.spatial_ablation --dataset data/reports/suhi-a-dataset-20261110-run02 \
        --static data/reports/suhi-a-static-20261110-run02 --sets base ispra \
        --output data/reports/suhi-a-ablation-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha, source_file
from models.ab.spatial_common import (
    FEATURE_SETS,
    FORBIDDEN_PREDICTORS,
    POLICY,
    Grid,
    groups_for,
)
from models.ab import spatial_train as st

MODELS = ["ridge", "random_forest", "xgboost"]
BOOTSTRAP = 2000


def fit(key, frame, features, weights):
    model = st.make_model(key)
    if key == "ridge":
        model.fit(
            frame[features],
            frame.target_a,
            ridge__sample_weight=weights,
            standardscaler__sample_weight=weights,
        )
    else:
        model.fit(frame[features], frame.target_a, sample_weight=weights)
    return model


def verified(directory: Path, manifest: str) -> dict:
    m = json.loads((directory / manifest).read_text())
    for name, digest in m["artifacts"].items():
        if sha(directory / name) != digest:
            raise ValueError(f"Hash mismatch: {directory / name}")
    return m


def date_mae(frame, prediction):
    err = np.abs(prediction - frame.target_a.to_numpy())
    return pd.Series(err).groupby(frame.date.to_numpy()).mean()


def paired_interval(frame, a, b, rng):
    """Bootstrap over 8-day time blocks of the equal-date MAE difference (b - a)."""
    per_date = (date_mae(frame, b) - date_mae(frame, a)).rename("diff").to_frame()
    block = frame.groupby("date").time_block.first()
    per_date["block"] = block.loc[per_date.index].to_numpy()
    groups = [g["diff"].to_numpy() for _, g in per_date.groupby("block")]
    draws = [
        np.concatenate(
            [groups[i] for i in rng.integers(len(groups), size=len(groups))]
        ).mean()
        for _ in range(BOOTSTRAP)
    ]
    return float(per_date["diff"].mean()), [
        float(np.percentile(draws, 2.5)),
        float(np.percentile(draws, 97.5)),
    ]


def main(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    extraction = verified(args.dataset, "extraction.json")
    verified(args.static, "manifest.json")
    static_info = json.loads((args.static / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    sets = {name: FEATURE_SETS[name] for name in args.sets}
    for features in sets.values():
        if set(features) & FORBIDDEN_PREDICTORS:
            raise ValueError("A forbidden column is declared as a predictor")

    scenes = [s for s in extraction["scenes"] if s["status"] == "complete"]
    data = pd.concat(
        [pd.read_parquet(args.dataset / s["path"]) for s in scenes], ignore_index=True
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    fields = np.load(args.static / "static_grid.npz")
    iy, ix = data.iy.to_numpy(), data.ix.to_numpy()
    needed = sorted(
        {f for features in sets.values() for f in features} - set(data.columns)
    )
    for key in needed:
        data[key] = fields[key][iy, ix]
    union = sorted({f for features in sets.values() for f in features})
    complete = np.isfinite(data[union + ["target_a"]].to_numpy(float)).all(axis=1)
    dropped = int((~complete).sum())
    data = data[complete].reset_index(drop=True)
    anchor = min(pd.Timestamp(s["observed_at"]) for s in extraction["scenes"]).date()
    data, grid_fold = st.assign_folds(data, grid, anchor)
    log(f"{len(data)} rows complete for every set ({dropped} dropped), joined {needed}")

    out.mkdir(parents=True)
    for f in [
        "spatial_ablation.py",
        "spatial_train.py",
        "spatial_common.py",
        "common.py",
    ]:
        shutil.copy2(source_file(f), out / f)
    save_json(
        out / "plan.json",
        dict(
            dataset=str(args.dataset.resolve()),
            static=str(args.static.resolve()),
            sets=sets,
            models=MODELS,
            seed=st.SEED,
            folds=st.FOLDS,
            bootstrap=BOOTSTRAP,
            frozen_at=pd.Timestamp.now(tz="UTC"),
        ),
    )

    oof = {(s, m): np.full(len(data), np.nan) for s in sets for m in MODELS}
    rng = np.random.default_rng(st.SEED)
    for k in range(st.FOLDS):
        train_mask, test_mask = st.fold_sets(data, grid_fold, k)
        train = st.subsample(
            data[train_mask], rng
        )  # one subsample shared by every set and model
        weights = st.date_weights(train)
        test = data[test_mask]
        for s, features in sets.items():
            for m in MODELS:
                start = time.monotonic()
                oof[(s, m)][test_mask] = fit(m, train, features, weights).predict(
                    test[features]
                )
                log(f"Fold {k} {s}/{m}: {time.monotonic() - start:.0f} s")

    tested = np.isfinite(oof[(args.sets[0], MODELS[0])])
    ev = data[tested].reset_index(drop=True)
    urban = ev.urban_eval.to_numpy(bool)
    results = {}
    for (s, m), p in oof.items():
        pt = p[tested]
        results[f"{s}/{m}"] = dict(
            set=s,
            model=m,
            date_macro_mae=float(date_mae(ev, pt).mean()),
            mae=float(np.abs(pt - ev.target_a).mean()),
            urban_mae=float(np.abs(pt[urban] - ev.target_a[urban]).mean()),
            urban_date_macro_mae=float(
                date_mae(ev[urban].reset_index(drop=True), pt[urban]).mean()
            ),
        )
    comparisons = {}
    first, last = args.sets[0], args.sets[-1]
    for m in MODELS:
        a, b = oof[(first, m)][tested], oof[(last, m)][tested]
        diff, interval = paired_interval(ev, a, b, rng)
        u = ev[urban].reset_index(drop=True)
        udiff, uinterval = paired_interval(u, a[urban], b[urban], rng)
        comparisons[m] = dict(
            difference=diff,
            interval=interval,
            urban_difference=udiff,
            urban_interval=uinterval,
        )

    log("Final XGBoost on the richest set for SHAP")
    import shap

    features = sets[last]
    groups = groups_for(features)
    final_train = st.subsample(data, rng)
    final = fit("xgboost", final_train, features, st.date_weights(final_train))
    sample = pd.concat(
        [
            g.sample(min(len(g), st.SHAP_ROWS_PER_DATE), random_state=st.SEED)
            for _, g in data.groupby("date")
        ],
        ignore_index=True,
    )
    values = shap.TreeExplainer(final).shap_values(sample[features])
    su = sample.urban_eval.to_numpy(bool)
    group_values = {
        g: values[:, [features.index(c) for c in cols]].sum(axis=1)
        for g, cols in groups.items()
    }
    shap_groups = {
        g: dict(all=float(np.abs(v).mean()), urban=float(np.abs(v[su]).mean()))
        for g, v in group_values.items()
    }
    shap_features = {
        f: float(np.abs(values[:, i]).mean()) for i, f in enumerate(features)
    }

    report = dict(
        rows=len(data),
        dropped_incomplete=dropped,
        evaluated_rows=int(tested.sum()),
        evaluated_dates=int(ev.date.nunique()),
        urban_rows=int(urban.sum()),
        sets=sets,
        results=results,
        comparison=dict(first=first, last=last, by_model=comparisons),
        shap_groups=shap_groups,
        shap_features=shap_features,
        ispra=static_info.get("ispra"),
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scikit-learn", "xgboost", "shap"]
        },
    )
    save_json(out / "report.json", report)
    lines = [
        "# Ablazione della componente A",
        "",
        f"Righe complete per tutti gli insiemi: {len(data)} ({dropped} escluse); valutate fuori fold "
        f"{int(tested.sum())} su {ev.date.nunique()} date ({int(urban.sum())} nel poligono urbano).",
        "",
        "| Insieme | Modello | MAE per data | MAE | MAE urbano per data |",
        "|---|---|---:|---:|---:|",
    ]
    for r in results.values():
        lines.append(
            f"| {r['set']} | {r['model']} | {r['date_macro_mae']:.3f} | {r['mae']:.3f} | "
            f"{r['urban_date_macro_mae']:.3f} |"
        )
    lines += [
        "",
        f"Differenza {last} − {first} del MAE per data (bootstrap a blocchi, IC 95%):",
        "",
        "| Modello | Tutte le celle | IC 95% | Celle urbane | IC 95% |",
        "|---|---:|---|---:|---|",
    ]
    for m, c in comparisons.items():
        lines.append(
            f"| {m} | {c['difference']:+.3f} | [{c['interval'][0]:+.3f}, {c['interval'][1]:+.3f}] | "
            f"{c['urban_difference']:+.3f} | [{c['urban_interval'][0]:+.3f}, {c['urban_interval'][1]:+.3f}] |"
        )
    lines += [
        "",
        f"SHAP ({last}, XGBoost): media |SHAP| per gruppo (°C)",
        "",
        "| Gruppo | Tutte | Urbane |",
        "|---|---:|---:|",
    ]
    for g, v in sorted(shap_groups.items(), key=lambda kv: -kv[1]["all"]):
        lines.append(f"| {g} | {v['all']:.3f} | {v['urban']:.3f} |")
    (out / "RISULTATI.md").write_text("\n".join(lines) + "\n")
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
    log("Ablation complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--static", type=Path, required=True)
    parser.add_argument(
        "--sets", nargs="+", default=["base", "ispra"], choices=sorted(FEATURE_SETS)
    )
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
