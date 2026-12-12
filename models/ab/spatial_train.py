"""Train and interpret component A with spatio-temporal cross-validation.

Validation design (fixed before any score was computed):

* Time: whole 8-day acquisition blocks (anchored at the first Landsat
  acquisition) are assigned to 5 balanced folds by SHA-256 ranking.
* Space: 3 km x 3 km blocks of the 100 m grid are assigned to 5 balanced folds.
* Fold k tests rows whose time fold AND space fold are k ("diagonal" design).
  Its training set excludes every row of time fold k, every cell within 500 m
  (Chebyshev) of a space-fold-k block, and acquisitions within 24 hours of a
  test acquisition. Each tested row therefore comes from unseen dates and from
  places at least 500 m away from any training cell.

Candidates have fixed hyperparameters (no tuning): Ridge, Random Forest and
XGBoost; plus a zero-anomaly baseline (= municipal median). Each acquisition
has equal total training weight. The lowest equal-date out-of-fold MAE is
reported as best; interpretation uses SHAP on the XGBoost model (decided in
advance because exact TreeSHAP is tractable for it) and grouped permutation
importance on the out-of-fold sets of every tree model.

    models/.venv/bin/python -m models.ab.spatial_train \
        --dataset data/reports/suhi-a-dataset-20261110 --output data/reports/suhi-a-model-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha, source_file
from models.ab.spatial_common import (
    FEATURES,
    FORBIDDEN_PREDICTORS,
    GROUPS,
    LANDCOVER_CLASSES,
    POLICY,
    Grid,
    balanced_folds,
    dilate,
)

SEED = 20261110
FOLDS = 5
BLOCK_DAYS = 8
SPACE_BLOCK_M = 3000
BUFFER_CELLS = 5  # 500 m
EMBARGO_SECONDS = 86400
MAX_CELLS_PER_DATE = 20000
SHAP_ROWS_PER_DATE = 800
CANDIDATES = ["ridge", "random_forest", "xgboost"]
INTERPRETATION_MODEL = "xgboost"


def make_model(key: str):
    if key == "ridge":
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        return make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    if key == "random_forest":
        from sklearn.ensemble import RandomForestRegressor

        return RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=20,
            max_features=0.33,
            max_samples=0.3,
            n_jobs=8,
            random_state=SEED,
        )
    if key == "xgboost":
        from xgboost import XGBRegressor

        return XGBRegressor(
            n_estimators=600,
            learning_rate=0.05,
            max_depth=6,
            min_child_weight=20,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            tree_method="hist",
            n_jobs=8,
            random_state=SEED,
        )
    raise ValueError(key)


def fit(key, frame, weights):
    model = make_model(key)
    if key == "ridge":
        model.fit(
            frame[FEATURES],
            frame.target_a,
            ridge__sample_weight=weights,
            standardscaler__sample_weight=weights,
        )
    else:
        model.fit(frame[FEATURES], frame.target_a, sample_weight=weights)
    return model


def date_weights(frame):
    """Equal total weight per acquisition date, normalised to mean 1."""
    w = 1.0 / frame.groupby("date").date.transform("size").to_numpy()
    return w / w.mean()


def scores(y, p, dates):
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = p - y
    per_date = []
    for date in sorted(set(dates)):
        m = dates == date
        den = float(((y[m] - y[m].mean()) ** 2).sum())
        per_date.append(
            dict(
                date=date,
                rows=int(m.sum()),
                mae=float(np.abs(err[m]).mean()),
                bias=float(err[m].mean()),
                r2=float(1 - (err[m] ** 2).sum() / den) if den else None,
            )
        )
    den = float(((y - y.mean()) ** 2).sum())
    return dict(
        rows=len(y),
        mae=float(np.abs(err).mean()),
        rmse=float(np.sqrt((err**2).mean())),
        bias=float(err.mean()),
        r2=float(1 - (err**2).sum() / den) if den else None,
        date_macro_mae=float(np.mean([d["mae"] for d in per_date])),
        date_median_r2=float(
            np.median([d["r2"] for d in per_date if d["r2"] is not None])
        ),
        dates=per_date,
    )


def assign_folds(data, grid: Grid, anchor):
    data["time_block"] = [
        (pd.Timestamp(d).date() - anchor).days // BLOCK_DAYS for d in data.date
    ]
    time_fold = balanced_folds(data.time_block, FOLDS, f"A-time:{SEED}")
    data["time_fold"] = data.time_block.map(time_fold)
    by = ((data.iy.to_numpy() * 100) // SPACE_BLOCK_M).astype(int)
    bx = ((data.ix.to_numpy() * 100) // SPACE_BLOCK_M).astype(int)
    data["space_block"] = [f"{a}:{b}" for a, b in zip(by, bx)]
    space_fold = balanced_folds(data.space_block, FOLDS, f"A-space:{SEED}")
    data["space_fold"] = data.space_block.map(space_fold)
    # Space folds on the full grid, for the buffer around test blocks.
    gy, gx = np.mgrid[0 : grid.rows, 0 : grid.cols]
    keys = np.char.add(
        np.char.add(((gy * 100) // SPACE_BLOCK_M).astype(str), ":"),
        ((gx * 100) // SPACE_BLOCK_M).astype(str),
    )
    grid_fold = np.vectorize(lambda k: space_fold.get(k, -1))(keys)
    return data, grid_fold


def fold_sets(data, grid_fold, k):
    test = ((data.time_fold == k) & (data.space_fold == k)).to_numpy()
    near_test_space = dilate(grid_fold == k, BUFFER_CELLS)[
        data.iy.to_numpy(), data.ix.to_numpy()
    ]
    seconds = (
        (data.observed_at - pd.Timestamp("1970-01-01", tz="UTC"))
        .dt.total_seconds()
        .to_numpy()
    )
    embargo = np.zeros(len(data), bool)
    for t in np.unique(seconds[test]):
        embargo |= np.abs(seconds - t) <= EMBARGO_SECONDS
    train = (data.time_fold != k).to_numpy() & ~near_test_space & ~embargo
    return train, test


def subsample(frame, rng):
    parts = [
        (
            g
            if len(g) <= MAX_CELLS_PER_DATE
            else g.sample(MAX_CELLS_PER_DATE, random_state=rng.integers(2**31))
        )
        for _, g in frame.groupby("date")
    ]
    return pd.concat(parts, ignore_index=True)


def grouped_permutation(model, frame, rng, baseline_mae):
    """Increase of equal-date MAE when a feature group is shuffled within each date."""
    out = {}
    for group, columns in GROUPS.items():
        shuffled = frame.copy()
        for _, idx in shuffled.groupby("date").indices.items():
            perm = rng.permutation(idx)
            shuffled.iloc[idx, [shuffled.columns.get_loc(c) for c in columns]] = (
                frame.iloc[perm][columns].to_numpy()
            )
        p = model.predict(shuffled[FEATURES])
        out[group] = (
            scores(frame.target_a, p, frame.date.to_numpy())["date_macro_mae"]
            - baseline_mae
        )
    return out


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
    if set(FEATURES) & FORBIDDEN_PREDICTORS:
        raise ValueError("A forbidden column is declared as a predictor")
    static_info = json.loads(
        (Path(extraction["static_dir"]) / "static_sources.json").read_text()
    )
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )

    scenes = [s for s in extraction["scenes"] if s["status"] == "complete"]
    data = pd.concat(
        [pd.read_parquet(source / s["path"]) for s in scenes], ignore_index=True
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    if not np.isfinite(data[FEATURES + ["target_a"]].to_numpy(float)).all():
        raise ValueError("Non-finite predictor or target")
    if not np.allclose(
        data.target_a, data.landsat_temperature - data.municipal_median, atol=1e-5
    ):
        raise ValueError("Target is not LST minus municipal median")
    if data.duplicated(["landsat_extraction_id", "cell_row", "cell_col"]).any():
        raise ValueError("Duplicate cell in one acquisition")
    landsat_times = [pd.Timestamp(s["observed_at"]) for s in extraction["scenes"]]
    anchor = min(landsat_times).date()
    data, grid_fold = assign_folds(data, grid, anchor)
    dates = data.date.to_numpy()

    out.mkdir(parents=True)
    for f in Path(__file__).parent.glob("spatial_*.py"):
        shutil.copy2(f, out / f.name)
    shutil.copy2(source_file("common.py"), out / "common.py")
    plan = dict(
        version=POLICY["version"],
        dataset=str(source.resolve()),
        dataset_manifest_sha256=sha(source / "extraction.json"),
        seed=SEED,
        folds=FOLDS,
        block_days=BLOCK_DAYS,
        space_block_m=SPACE_BLOCK_M,
        buffer_m=BUFFER_CELLS * 100,
        embargo_seconds=EMBARGO_SECONDS,
        max_cells_per_date=MAX_CELLS_PER_DATE,
        candidates=CANDIDATES,
        interpretation_model=INTERPRETATION_MODEL,
        features=FEATURES,
        groups=GROUPS,
        frozen_at=pd.Timestamp.now(tz="UTC"),
    )
    save_json(out / "training_plan.json", plan)

    oof = {key: np.full(len(data), np.nan) for key in CANDIDATES}
    fold_info, permutation = [], {key: [] for key in CANDIDATES if key != "ridge"}
    rng = np.random.default_rng(SEED)
    for k in range(FOLDS):
        train_mask, test_mask = fold_sets(data, grid_fold, k)
        train = subsample(data[train_mask], rng)
        test = data[test_mask].reset_index(drop=True)
        weights = date_weights(train)
        fold_info.append(
            dict(
                fold=k,
                train_rows=len(train),
                train_dates=int(train.date.nunique()),
                test_rows=int(test_mask.sum()),
                test_dates=int(test.date.nunique()),
                test_blocks=int(test.space_block.nunique()),
            )
        )
        log(
            f"Fold {k}: train {len(train)} rows / {train.date.nunique()} dates, "
            f"test {len(test)} rows / {test.date.nunique()} dates"
        )
        for key in CANDIDATES:
            start = time.monotonic()
            model = fit(key, train, weights)
            p = model.predict(test[FEATURES])
            oof[key][test_mask] = p
            if key != "ridge":
                base = scores(test.target_a, p, test.date.to_numpy())["date_macro_mae"]
                permutation[key].append(grouped_permutation(model, test, rng, base))
            log(f"  {key}: {time.monotonic() - start:.0f} s")

    tested = np.isfinite(oof["xgboost"])
    evaluated = data[tested].reset_index(drop=True)
    results = {}
    for key in CANDIDATES:
        results[key] = scores(
            evaluated.target_a, oof[key][tested], evaluated.date.to_numpy()
        )
    results["zero_baseline"] = scores(
        evaluated.target_a, np.zeros(tested.sum()), evaluated.date.to_numpy()
    )
    best = min(CANDIDATES, key=lambda key: results[key]["date_macro_mae"])
    urban = evaluated.urban_eval.to_numpy(bool)
    urban_results = {
        key: scores(
            evaluated.target_a[urban],
            oof[key][tested][urban],
            evaluated.date.to_numpy()[urban],
        )
        for key in CANDIDATES
    }
    dominant = np.array(LANDCOVER_CLASSES)[
        evaluated[[f"landcover_{c}" for c in LANDCOVER_CLASSES]]
        .to_numpy()
        .argmax(axis=1)
    ]
    by_landcover = {}
    for cls in LANDCOVER_CLASSES:
        m = dominant == cls
        if m.sum() >= 200:
            err = oof[best][tested][m] - evaluated.target_a.to_numpy()[m]
            by_landcover[str(cls)] = dict(
                rows=int(m.sum()), mae=float(np.abs(err).mean()), bias=float(err.mean())
            )
    permutation_mean = {
        key: {g: float(np.mean([f[g] for f in folds])) for g in GROUPS}
        for key, folds in permutation.items()
    }

    predictions = evaluated[
        [
            "landsat_extraction_id",
            "date",
            "cell_row",
            "cell_col",
            "iy",
            "ix",
            "x",
            "y",
            "urban_eval",
            "time_fold",
            "space_fold",
            "target_a",
        ]
    ].copy()
    for key in CANDIDATES:
        predictions[f"pred_{key}"] = oof[key][tested]
    predictions.to_parquet(
        out / "oof_predictions.parquet", index=False, compression="zstd"
    )

    log("Final interpretation model on all rows")
    final_train = subsample(data, rng)
    final = fit(INTERPRETATION_MODEL, final_train, date_weights(final_train))
    joblib.dump(
        dict(
            version=POLICY["version"],
            features=FEATURES,
            model=final,
            target="A = LST - municipal median",
            policy_sha256=sha(source / "policy.json"),
            missing_policy="reject",
        ),
        out / f"component_a_{INTERPRETATION_MODEL}.joblib",
        compress=3,
    )
    import shap

    sample = pd.concat(
        [
            g.sample(min(len(g), SHAP_ROWS_PER_DATE), random_state=SEED)
            for _, g in data.groupby("date")
        ],
        ignore_index=True,
    )
    explainer = shap.TreeExplainer(final)
    values = explainer.shap_values(sample[FEATURES])
    shap_frame = pd.DataFrame(values, columns=FEATURES)
    shap_frame[["date", "cell_row", "cell_col", "iy", "ix", "urban_eval"]] = sample[
        ["date", "cell_row", "cell_col", "iy", "ix", "urban_eval"]
    ]
    shap_frame.to_parquet(out / "shap_sample.parquet", index=False, compression="zstd")
    shap_importance = {
        f: float(np.abs(values[:, i]).mean()) for i, f in enumerate(FEATURES)
    }
    group_values = {
        g: values[:, [FEATURES.index(c) for c in cols]].sum(axis=1)
        for g, cols in GROUPS.items()
    }
    shap_groups = {g: float(np.abs(v).mean()) for g, v in group_values.items()}
    shap_groups_urban = {
        g: float(np.abs(v[sample.urban_eval.to_numpy(bool)]).mean())
        for g, v in group_values.items()
    }

    # Representative map: the summer acquisition with the most complete cells.
    summer = data[pd.to_datetime(data.date).dt.month.isin([6, 7, 8])]
    map_date = summer.groupby("date").size().idxmax()
    scene = data[data.date == map_date].reset_index(drop=True)
    scene_values = explainer.shap_values(scene[FEATURES])
    scene_prediction = final.predict(scene[FEATURES])

    report = dict(
        version=POLICY["version"],
        rows=len(data),
        scenes=len(scenes),
        dates=int(data.date.nunique()),
        evaluated_rows=int(tested.sum()),
        evaluated_dates=int(evaluated.date.nunique()),
        folds=fold_info,
        results=results,
        best_by_cv=best,
        urban_results=urban_results,
        by_dominant_landcover=by_landcover,
        grouped_permutation=permutation_mean,
        shap_expected_value=float(np.ravel(explainer.expected_value)[0]),
        shap_mean_abs=shap_importance,
        shap_groups_mean_abs=shap_groups,
        shap_groups_mean_abs_urban=shap_groups_urban,
        shap_rows=len(sample),
        map_date=map_date,
        target_std_within_date=float(data.groupby("date").target_a.std().mean()),
        environment={
            p: importlib.metadata.version(p)
            for p in [
                "numpy",
                "pandas",
                "scikit-learn",
                "xgboost",
                "shap",
                "matplotlib",
            ]
        },
    )
    save_json(out / "report.json", report)
    figures(
        out,
        report,
        evaluated,
        oof,
        best,
        shap_frame,
        sample,
        scene,
        scene_values,
        scene_prediction,
        grid,
    )
    (out / "RISULTATI.md").write_text(card(report))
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
        f"Component A complete: best by CV {best}, equal-date MAE {results[best]['date_macro_mae']:.3f} C"
    )


def figures(
    out,
    report,
    evaluated,
    oof,
    best,
    shap_frame,
    sample,
    scene,
    scene_values,
    scene_prediction,
    grid,
):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # 1. Out-of-fold predicted vs observed anomaly.
    fig, ax = plt.subplots(1, 2, figsize=(12, 5), layout="constrained")
    y = evaluated.target_a.to_numpy()
    p = oof[INTERPRETATION_MODEL][np.isfinite(oof[INTERPRETATION_MODEL])]
    h = ax[0].hexbin(y, p, gridsize=70, mincnt=1, bins="log", cmap="viridis")
    lo, hi = np.percentile(np.r_[y, p], [0.2, 99.8])
    ax[0].plot([lo, hi], [lo, hi], "k--", lw=1)
    ax[0].set(
        xlim=(lo, hi),
        ylim=(lo, hi),
        xlabel="Observed anomaly A (°C)",
        ylabel="Predicted A, out of fold (°C)",
        title="XGBoost, unseen dates and places",
    )
    fig.colorbar(h, ax=ax[0], label="Cells (log)")
    labels = ["Zero (municipal median)"] + CANDIDATES
    values = [report["results"]["zero_baseline"]["date_macro_mae"]] + [
        report["results"][k]["date_macro_mae"] for k in CANDIDATES
    ]
    ax[1].bar(labels, values, color=["#9aa4b0", "#7f9cc0", "#3f7f6a", "#196e59"])
    ax[1].set(ylabel="Equal-date MAE (°C)", title="Spatio-temporal cross-validation")
    fig.savefig(out / "cv_scores.png", dpi=160)
    plt.close(fig)

    # 2. SHAP: grouped importance and beeswarm.
    import shap

    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    groups = sorted(
        report["shap_groups_mean_abs"], key=report["shap_groups_mean_abs"].get
    )
    ax.barh(
        groups,
        [report["shap_groups_mean_abs"][g] for g in groups],
        color="#196e59",
        label="All cells",
    )
    ax.barh(
        groups,
        [report["shap_groups_mean_abs_urban"][g] for g in groups],
        color="none",
        edgecolor="#b8433a",
        lw=1.5,
        label="Urban polygon cells",
    )
    ax.set(
        xlabel="Mean |SHAP| of the group (°C)",
        title="Contribution of feature groups to anomaly A",
    )
    ax.legend(loc="lower right")
    fig.savefig(out / "shap_groups.png", dpi=160)
    plt.close(fig)
    plt.figure()
    shap.summary_plot(
        shap_frame[FEATURES].to_numpy(), sample[FEATURES], show=False, max_display=18
    )
    plt.gcf().savefig(out / "shap_beeswarm.png", dpi=160, bbox_inches="tight")
    plt.close("all")

    # 3. Dependence of the six most important features.
    top = sorted(
        report["shap_mean_abs"], key=report["shap_mean_abs"].get, reverse=True
    )[:6]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout="constrained")
    for a, f in zip(axes.ravel(), top):
        a.scatter(sample[f], shap_frame[f], s=2, alpha=0.25, color="#196e59")
        a.axhline(0, color="k", lw=0.6)
        a.set(xlabel=f, ylabel="SHAP (°C)")
    fig.suptitle("SHAP dependence, most important features")
    fig.savefig(out / "shap_dependence.png", dpi=160)
    plt.close(fig)

    # 4. Maps for the representative summer date.
    def to_grid(v):
        a = np.full(grid.shape, np.nan)
        a[scene.iy.to_numpy(), scene.ix.to_numpy()] = v
        return a

    extent = [grid.xmin, grid.xmax, grid.ymin, grid.ymax]
    panels = [
        ("Observed A", scene.target_a.to_numpy(), "RdBu_r"),
        ("Predicted A (in-sample)", scene_prediction, "RdBu_r"),
    ]
    for g in ["vegetation", "built-up", "terrain", "cropland/bare soil"]:
        cols = [FEATURES.index(c) for c in GROUPS[g]]
        panels.append((f"SHAP {g}", scene_values[:, cols].sum(axis=1), "PuOr_r"))
    fig, axes = plt.subplots(2, 3, figsize=(15, 9), layout="constrained")
    limit = np.nanpercentile(np.abs(scene.target_a), 98)
    for a, (title, v, cmap) in zip(axes.ravel(), panels):
        im = a.imshow(
            to_grid(v),
            extent=extent,
            cmap=cmap,
            vmin=-limit,
            vmax=limit,
            interpolation="nearest",
        )
        a.set(title=title, xticks=[], yticks=[])
        fig.colorbar(im, ax=a, shrink=0.8, label="°C")
    fig.suptitle(f"Component A, {report['map_date']} (EPSG:32632, 100 m)")
    fig.savefig(out / "maps.png", dpi=150)
    plt.close(fig)

    # 5. Per-date out-of-fold error.
    fig, ax = plt.subplots(figsize=(12, 4.5), layout="constrained")
    d = report["results"][INTERPRETATION_MODEL]["dates"]
    ax.bar([x["date"] for x in d], [x["mae"] for x in d], color="#196e59")
    ax.tick_params(axis="x", rotation=60)
    ax.set(ylabel="MAE (°C)", title="Out-of-fold error per acquisition date (XGBoost)")
    fig.savefig(out / "cv_dates.png", dpi=160)
    plt.close(fig)


def card(report):
    r = report["results"]
    lines = [
        "# Componente A — anomalia spaziale entro la scena",
        "",
        "Target: `A(x,t) = LST(x,t) − mediana comunale LST(t)` (Landsat, celle da 100 m, EPSG:32632).",
        "Predittori: solo superficie e terreno (Sentinel-2, WorldCover, DTM, geometria solare).",
        "Nessuna temperatura Landsat, stazione meteo o riferimento rurale è usata come predittore.",
        "",
        f"Dataset: {report['rows']} celle-data, {report['dates']} date; valutate fuori fold "
        f"{report['evaluated_rows']} celle su {report['evaluated_dates']} date.",
        f"Deviazione standard media di A entro la data: {report['target_std_within_date']:.2f} °C.",
        "",
        "## Validazione incrociata spazio-temporale (5 fold diagonali, buffer 500 m, embargo 24 h)",
        "",
        "| Modello | MAE | MAE per data | RMSE | R² | R² mediano per data | MAE urbano |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key in ["zero_baseline"] + CANDIDATES:
        u = report["urban_results"].get(key)
        lines.append(
            f"| {key} | {r[key]['mae']:.3f} | {r[key]['date_macro_mae']:.3f} | {r[key]['rmse']:.3f} | "
            f"{r[key]['r2']:.3f} | {r[key]['date_median_r2']:.3f} | "
            f"{u['mae']:.3f} |"
            if u
            else f"| {key} | {r[key]['mae']:.3f} | {r[key]['date_macro_mae']:.3f} | {r[key]['rmse']:.3f} | "
            f"{r[key]['r2']:.3f} | {r[key]['date_median_r2']:.3f} | — |"
        )
    lines += [
        "",
        f"Migliore per MAE per data: **{report['best_by_cv']}**. Iperparametri fissati a priori.",
        "",
        "## Contributo dei gruppi di feature (SHAP, XGBoost, media |SHAP| in °C)",
        "",
        "| Gruppo | Tutte le celle | Celle urbane |",
        "|---|---:|---:|",
    ]
    for g in sorted(
        report["shap_groups_mean_abs"],
        key=report["shap_groups_mean_abs"].get,
        reverse=True,
    ):
        lines.append(
            f"| {g} | {report['shap_groups_mean_abs'][g]:.3f} | {report['shap_groups_mean_abs_urban'][g]:.3f} |"
        )
    lines += [
        "",
        "## Importanza per permutazione raggruppata (aumento MAE per data fuori fold, °C)",
        "",
        "| Gruppo | " + " | ".join(report["grouped_permutation"]) + " |",
        "|---|" + "---:|" * len(report["grouped_permutation"]),
    ]
    for g in GROUPS:
        lines.append(
            f"| {g} | "
            + " | ".join(
                f"{report['grouped_permutation'][k][g]:.3f}"
                for k in report["grouped_permutation"]
            )
            + " |"
        )
    lines += [
        "",
        "Figure: `cv_scores.png`, `cv_dates.png`, `shap_groups.png`, `shap_beeswarm.png`, "
        "`shap_dependence.png`, `maps.png`.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
