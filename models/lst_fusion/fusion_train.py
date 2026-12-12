"""Hypothesis 2 experiment (models/lst_fusion/PROTOCOLLO_IPOTESI_2.md): LST at 100 m from Sentinel-3 and fine covariates.

Model ladder, fixed a priori (protocol sections 6 and 12):
  M0  inter-sensor calibration: support mean of Landsat LST = alpha + beta * s3_lst (Hypothesis 1, baseline)
  M1  Ridge, M2 Random Forest, M3 XGBoost on s3_lst, s3_distance, s3_offset_s + the 28 component-A covariates
  M4  XGBoost on the residuals of M0 (secondary)
Validation: the component-A diagonal spatio-temporal 5-fold CV with identical folds, seed and hyperparameters.
Decision rules: date-macro LST MAE; M1 vs M0, M2 vs M1, M3 vs M1 with an 8-day block bootstrap (10,000 draws)
and Holm step-down correction at 0.05. Secondary: derived SUHI with the adopted rural reference.
Target: observed Landsat LST (degrees C). No Landsat temperature, rural reference or air temperature is an input.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_train --dataset data/reports/lst-fusion-dataset-20261112 \
       --output data/reports/lst-fusion-model-20261112
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha, source_file  # noqa: E402
from models.ab.spatial_common import (
    FEATURES,
    GROUPS,
    LANDCOVER_CLASSES,
    Grid,
)  # noqa: E402
from models.ab.spatial_train import (
    FOLDS,
    SEED,
    SHAP_ROWS_PER_DATE,
    assign_folds,
    date_weights,
    fold_sets,  # noqa: E402
    make_model,
    scores,
    subsample,
)

PROTOCOL = Path(__file__).resolve().parent / "PROTOCOLLO_IPOTESI_2.md"
S3_FEATURES = ["s3_lst", "s3_distance", "s3_offset_s"]
INPUTS = S3_FEATURES + FEATURES
TARGET = "landsat_temperature"
FORBIDDEN = {
    "landsat_temperature",
    "target_a",
    "municipal_median",
    "rural_temperature",
    "target_coverage",
    "s3_uncertainty",
    "air_temperature",
    "relative_humidity",
}
ML_MODELS = {"M1": "ridge", "M2": "random_forest", "M3": "xgboost"}
PRIMARY = [("M1", "M0"), ("M2", "M1"), ("M3", "M1")]  # (more complex, simpler)
ALPHA = 0.05
BOOTSTRAP = 10_000
PERMUTATION_MODELS = ["M2", "M3"]
FUSION_GROUPS = dict(GROUPS, sentinel3=S3_FEATURES)
SEASONS = {
    12: "winter",
    1: "winter",
    2: "winter",
    3: "spring",
    4: "spring",
    5: "spring",
    6: "summer",
    7: "summer",
    8: "summer",
    9: "autumn",
    10: "autumn",
    11: "autumn",
}


# ---------------------------------------------------------------- models
def fit_m0(train_full: pd.DataFrame):
    """Weighted least squares of support-mean Landsat LST on s3_lst; equal total weight per date."""
    supports = (
        train_full.groupby(["date", "s3_observation_id"])
        .agg(y=(TARGET, "mean"), s3=("s3_lst", "first"))
        .reset_index()
    )
    w = 1.0 / supports.groupby("date").date.transform("size").to_numpy()
    x, y = supports.s3.to_numpy(float), supports.y.to_numpy(float)
    xm, ym = np.average(x, weights=w), np.average(y, weights=w)
    beta = float(np.sum(w * (x - xm) * (y - ym)) / np.sum(w * (x - xm) ** 2))
    return dict(alpha=float(ym - beta * xm), beta=beta, supports=int(len(supports)))


def predict_m0(m0, frame):
    return m0["alpha"] + m0["beta"] * frame.s3_lst.to_numpy(float)


def fit_ml(key, frame, target, weights):
    model = make_model(key)
    if key == "ridge":
        model.fit(
            frame[INPUTS],
            target,
            ridge__sample_weight=weights,
            standardscaler__sample_weight=weights,
        )
    else:
        model.fit(frame[INPUTS], target, sample_weight=weights)
    return model


# ---------------------------------------------------------------- statistics
def per_date_mae(frame, prediction):
    err = np.abs(np.asarray(prediction, float) - frame[TARGET].to_numpy(float))
    return pd.Series(err).groupby(frame.date.to_numpy()).mean()


def block_bootstrap(
    simple: pd.Series, complex_: pd.Series, blocks: pd.Series, rng, draws=BOOTSTRAP
):
    """Delta = equal-date MAE(simple) - MAE(complex), resampling whole 8-day blocks; returns delta, draws."""
    diff = (simple - complex_).rename("diff").to_frame()
    diff["block"] = blocks.loc[diff.index].to_numpy()
    groups = [g["diff"].to_numpy() for _, g in diff.groupby("block")]
    sample = np.array(
        [
            np.concatenate(
                [groups[i] for i in rng.integers(len(groups), size=len(groups))]
            ).mean()
            for _ in range(draws)
        ]
    )
    return float(diff["diff"].mean()), sample


def bootstrap_p(sample: np.ndarray) -> float:
    p = 2 * min(np.mean(sample <= 0), np.mean(sample >= 0))
    return float(min(1.0, max(p, 1.0 / len(sample))))


def holm(pvalues: dict, alpha=ALPHA) -> dict:
    """Holm step-down: per comparison its level, significance and step."""
    order = sorted(pvalues, key=lambda k: pvalues[k])
    out, still = {}, True
    for i, key in enumerate(order):
        level = alpha / (len(order) - i)
        significant = still and pvalues[key] <= level
        still = significant
        out[key] = dict(step=i + 1, level=level, significant=bool(significant))
    return out


def verdict(delta: float, significant: bool) -> str:
    if not significant:
        return "non conclusivo"
    return "conferma" if delta > 0 else "smentita"


def rural_estimate(frame: pd.DataFrame, values, weights: pd.DataFrame) -> pd.Series:
    """Per date, mean of values weighted by each cell's area of intersection with the rural reference."""
    w = (
        frame[["date", "cell_row", "cell_col"]]
        .merge(weights, on=["cell_row", "cell_col"], how="left")
        .rural_area
    )
    w = w.fillna(0.0).to_numpy()
    v = np.asarray(values, float)
    num = pd.Series(w * v).groupby(frame.date.to_numpy()).sum()
    den = pd.Series(w).groupby(frame.date.to_numpy()).sum()
    return num / den.where(den > 0)


def permutation(model_predict, frame, rng, baseline):
    out = {}
    for group, columns in FUSION_GROUPS.items():
        shuffled = frame.copy()
        for _, idx in shuffled.groupby("date").indices.items():
            perm = rng.permutation(idx)
            shuffled.iloc[idx, [shuffled.columns.get_loc(c) for c in columns]] = (
                frame.iloc[perm][columns].to_numpy()
            )
        out[group] = float(
            per_date_mae(frame, model_predict(shuffled)).mean() - baseline
        )
    return out


# ---------------------------------------------------------------- main
def main(args):
    source, out = args.dataset, args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    meta = json.loads((source / "dataset.json").read_text())
    if meta["status"] != "complete":
        raise ValueError("Dataset incomplete")
    for name, digest in meta["artifacts"].items():
        if sha(source / name) != digest:
            raise ValueError(f"Dataset hash mismatch: {name}")
    if meta["protocol_sha256"] != sha(source / PROTOCOL.name):
        raise ValueError("Dataset protocol copy altered")
    if set(INPUTS) & FORBIDDEN:
        raise ValueError("A forbidden column is declared as an input")

    # Folds assigned on the full component-A dataset (protocol 12.2), then mapped to rows with S3.
    a_dir = Path(meta["a_dataset"])
    a_ex = json.loads((a_dir / "extraction.json").read_text())
    if sha(a_dir / "extraction.json") != meta["a_extraction_sha256"]:
        raise ValueError("A dataset changed since the fusion dataset was built")
    static_info = json.loads(
        (Path(a_ex["static_dir"]) / "static_sources.json").read_text()
    )
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    keys = ["landsat_extraction_id", "cell_row", "cell_col"]
    full = pd.concat(
        [
            pd.read_parquet(
                a_dir / s["path"], columns=keys + ["date", "iy", "ix", "observed_at"]
            )
            for s in a_ex["scenes"]
            if s["status"] == "complete"
        ],
        ignore_index=True,
    )
    full["observed_at"] = pd.to_datetime(full.observed_at, utc=True)
    anchor = min(pd.Timestamp(t) for t in meta["all_landsat_times"]).date()
    full, grid_fold = assign_folds(full, grid, anchor)

    data = pd.concat(
        [pd.read_parquet(source / s["path"]) for s in meta["scenes"]], ignore_index=True
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    data = data.merge(
        full[keys + ["time_block", "time_fold", "space_block", "space_fold"]],
        on=keys,
        how="left",
        validate="one_to_one",
    )
    if (
        data.time_fold.isna().any()
        or not np.isfinite(data[INPUTS + [TARGET]].to_numpy(float)).all()
    ):
        raise ValueError("Missing fold or non-finite input/target")
    weights_rural = pd.read_parquet(source / "rural_weights.parquet")
    blocks = data.groupby("date").time_block.first()

    out.mkdir(parents=True)
    for f in [
        "fusion_train.py",
        "fusion_dataset.py",
        "fusion_phase0.py",
        "spatial_train.py",
        "spatial_common.py",
        "common.py",
    ]:
        shutil.copy2(source_file(f), out / f)
    shutil.copy2(PROTOCOL, out / PROTOCOL.name)
    save_json(
        out / "training_plan.json",
        dict(
            protocol_sha256=sha(PROTOCOL),
            dataset=str(source),
            dataset_sha256=sha(source / "dataset.json"),
            seed=SEED,
            folds=FOLDS,
            inputs=INPUTS,
            target=TARGET,
            ml_models=ML_MODELS,
            primary=PRIMARY,
            alpha=ALPHA,
            bootstrap=BOOTSTRAP,
            groups=FUSION_GROUPS,
            frozen_at=pd.Timestamp.now(tz="UTC"),
        ),
    )

    names = ["M0", "M1", "M2", "M3", "M4", "s3_raw", "train_mean"]
    oof = {k: np.full(len(data), np.nan) for k in names}  # diagonal test rows
    datefold = {
        k: np.full(len(data), np.nan) for k in names
    }  # every row of the unseen dates
    rng = np.random.default_rng(SEED)
    fold_info, perm, m0_params = [], {k: [] for k in PERMUTATION_MODELS}, []
    for k in range(FOLDS):
        train_mask, test_mask = fold_sets(data, grid_fold, k)
        date_mask = (data.time_fold == k).to_numpy()
        train_full = data[train_mask]
        train = subsample(train_full, rng)
        w = date_weights(train)
        test, dated = data[test_mask].reset_index(drop=True), data[
            date_mask
        ].reset_index(drop=True)
        fold_info.append(
            dict(
                fold=k,
                train_rows=len(train),
                train_dates=int(train.date.nunique()),
                test_rows=int(test_mask.sum()),
                test_dates=int(test.date.nunique()),
                unseen_date_rows=int(date_mask.sum()),
            )
        )
        log(
            f"Fold {k}: train {len(train)} rows / {train.date.nunique()} dates, test {len(test)} rows"
        )
        m0 = fit_m0(train_full)
        m0_params.append(dict(fold=k, **m0))
        predictors = {
            "M0": lambda f, m0=m0: predict_m0(m0, f),
            "s3_raw": lambda f: f.s3_lst.to_numpy(float),
            "train_mean": lambda f, c=float(
                np.average(train[TARGET], weights=w)
            ): np.full(len(f), c),
        }
        for name, key in ML_MODELS.items():
            start = time.monotonic()
            model = fit_ml(key, train, train[TARGET].to_numpy(float), w)
            predictors[name] = lambda f, m=model: m.predict(f[INPUTS])
            log(f"  {name} ({key}): {time.monotonic() - start:.0f} s")
        start = time.monotonic()
        residual_model = fit_ml(
            "xgboost", train, train[TARGET].to_numpy(float) - predict_m0(m0, train), w
        )
        predictors["M4"] = lambda f, m=residual_model, m0=m0: predict_m0(
            m0, f
        ) + m.predict(f[INPUTS])
        log(f"  M4 (xgboost on M0 residuals): {time.monotonic() - start:.0f} s")
        for name, predict in predictors.items():
            oof[name][test_mask] = predict(test)
            datefold[name][date_mask] = predict(dated)
        for name in PERMUTATION_MODELS:
            base = per_date_mae(test, oof[name][test_mask]).mean()
            perm[name].append(permutation(predictors[name], test, rng, base))

    tested = np.isfinite(oof["M3"])
    ev = data[tested].reset_index(drop=True)
    pred = {k: oof[k][tested] for k in names}
    dates = ev.date.to_numpy()
    y = ev[TARGET].to_numpy(float)
    results = {k: scores(y, pred[k], dates) for k in names}
    urban = ev.urban_eval.to_numpy(bool)
    urban_results = {k: scores(y[urban], pred[k][urban], dates[urban]) for k in names}

    # Primary decisions (protocol 8 and 12.4).
    date_mae = {k: per_date_mae(ev, pred[k]) for k in names}
    boot_rng = np.random.default_rng(SEED)
    comparisons = {}
    for complex_, simple in PRIMARY:
        delta, sample = block_bootstrap(
            date_mae[simple], date_mae[complex_], blocks, boot_rng
        )
        comparisons[f"{complex_}_vs_{simple}"] = dict(
            complex=complex_,
            simple=simple,
            delta=delta,
            p=bootstrap_p(sample),
            sample=sample,
        )
    adjusted = holm({k: v["p"] for k, v in comparisons.items()})
    decisions = {}
    for key, c in comparisons.items():
        a = adjusted[key]
        lo, hi = np.percentile(
            c["sample"], [100 * a["level"] / 2, 100 * (1 - a["level"] / 2)]
        )
        decisions[key] = dict(
            complex=c["complex"],
            simple=c["simple"],
            mae_simple=float(date_mae[c["simple"]].mean()),
            mae_complex=float(date_mae[c["complex"]].mean()),
            delta=c["delta"],
            interval=[float(lo), float(hi)],
            interval_level=1 - a["level"],
            p_bootstrap=c["p"],
            holm_step=a["step"],
            holm_level=a["level"],
            significant=a["significant"],
            verdict=verdict(c["delta"], a["significant"]),
        )
    delta, sample = block_bootstrap(date_mae["M3"], date_mae["M4"], blocks, boot_rng)
    secondary_m4 = dict(
        delta_m3_minus_m4=delta,
        interval95=[float(v) for v in np.percentile(sample, [2.5, 97.5])],
    )

    # Secondary descriptive metrics.
    dominant = np.array(LANDCOVER_CLASSES)[
        ev[[f"landcover_{c}" for c in LANDCOVER_CLASSES]].to_numpy().argmax(1)
    ]
    by_landcover = {
        str(c): {
            k: float(np.abs(pred[k][dominant == c] - y[dominant == c]).mean())
            for k in names
        }
        for c in LANDCOVER_CLASSES
        if (dominant == c).sum() >= 200
    }
    season = pd.to_datetime(ev.date).dt.month.map(SEASONS).to_numpy()
    by_season = {
        s: {
            k: float(date_mae[k][sorted(set(dates[season == s]))].mean()) for k in names
        }
        for s in ["winter", "spring", "summer", "autumn"]
        if (season == s).any()
    }
    unseen_date = {
        k: scores(data[TARGET].to_numpy(float), datefold[k], data.date.to_numpy())
        for k in names
    }

    # Derived SUHI (protocol 8 secondary and 12.5).
    official = data.groupby("date").rural_temperature.first()
    rural_obs_cells = rural_estimate(data, data[TARGET], weights_rural)
    rural_hat = {k: rural_estimate(data, datefold[k], weights_rural) for k in names}
    if rural_obs_cells.isna().any() or any(v.isna().any() for v in rural_hat.values()):
        raise ValueError("A date has no labelled cell inside the rural reference")
    suhi_obs = y - official.loc[dates].to_numpy()
    suhi = {}
    for k in names:
        p = pred[k] - rural_hat[k].loc[dates].to_numpy()
        s = scores(suhi_obs, p, dates)
        suhi[k] = dict(
            date_macro_mae=s["date_macro_mae"],
            mae=s["mae"],
            rmse=s["rmse"],
            bias=s["bias"],
            urban_date_macro_mae=scores(suhi_obs[urban], p[urban], dates[urban])[
                "date_macro_mae"
            ],
            rural_reference_mae=float((rural_hat[k] - official).abs().mean()),
        )
    estimator_gap = rural_obs_cells - official
    rural_table = pd.DataFrame(
        dict(
            official=official,
            cell_weighted_observed=rural_obs_cells,
            **{f"cell_weighted_{k}": v for k, v in rural_hat.items()},
        )
    )
    rural_table.to_csv(out / "rural_reference_by_date.csv")

    predictions = ev[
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
            TARGET,
            "s3_lst",
        ]
    ].copy()
    for k in names:
        predictions[f"pred_{k}"] = pred[k]
    predictions.to_parquet(
        out / "oof_predictions.parquet", index=False, compression="zstd"
    )

    # Interpretation (protocol 9): TreeSHAP on the final XGBoost (M3) trained on every date.
    log("Final M3 for interpretation")
    final_train = subsample(data, rng)
    final = fit_ml(
        "xgboost",
        final_train,
        final_train[TARGET].to_numpy(float),
        date_weights(final_train),
    )
    joblib.dump(
        dict(
            model=final,
            inputs=INPUTS,
            target="Landsat LST (degrees C)",
            missing_policy="reject",
            protocol_sha256=sha(PROTOCOL),
        ),
        out / "m3_xgboost_final.joblib",
        compress=3,
    )
    import shap

    sample_rows = pd.concat(
        [
            g.sample(min(len(g), SHAP_ROWS_PER_DATE), random_state=SEED)
            for _, g in data.groupby("date")
        ],
        ignore_index=True,
    )
    values = shap.TreeExplainer(final).shap_values(sample_rows[INPUTS])
    shap_groups = {
        g: float(np.abs(values[:, [INPUTS.index(c) for c in cols]].sum(1)).mean())
        for g, cols in FUSION_GROUPS.items()
    }
    urban_sample = sample_rows.urban_eval.to_numpy(bool)
    shap_groups_urban = {
        g: float(
            np.abs(
                values[urban_sample][:, [INPUTS.index(c) for c in cols]].sum(1)
            ).mean()
        )
        for g, cols in FUSION_GROUPS.items()
    }
    shap_features = {
        f: float(np.abs(values[:, i]).mean()) for i, f in enumerate(INPUTS)
    }

    report = dict(
        protocol_sha256=sha(PROTOCOL),
        rows=len(data),
        dates=int(data.date.nunique()),
        evaluated_rows=int(tested.sum()),
        evaluated_dates=int(ev.date.nunique()),
        folds=fold_info,
        m0_parameters=m0_params,
        results={
            k: {kk: vv for kk, vv in v.items() if kk != "dates"}
            for k, v in results.items()
        },
        per_date={k: v["dates"] for k, v in results.items()},
        urban_results={
            k: {kk: vv for kk, vv in v.items() if kk != "dates"}
            for k, v in urban_results.items()
        },
        decisions=decisions,
        secondary_m4_vs_m3=secondary_m4,
        by_dominant_landcover=by_landcover,
        by_season=by_season,
        unseen_date_all_cells={
            k: {kk: vv for kk, vv in v.items() if kk != "dates"}
            for k, v in unseen_date.items()
        },
        derived_suhi=suhi,
        rural_estimator_gap=dict(
            mean=float(estimator_gap.mean()),
            mean_abs=float(estimator_gap.abs().mean()),
            max_abs=float(estimator_gap.abs().max()),
        ),
        grouped_permutation={
            k: {g: float(np.mean([f[g] for f in v])) for g in FUSION_GROUPS}
            for k, v in perm.items()
        },
        shap_groups_mean_abs=shap_groups,
        shap_groups_mean_abs_urban=shap_groups_urban,
        shap_features_mean_abs=shap_features,
        shap_rows=len(sample_rows),
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scikit-learn", "xgboost", "shap", "scipy"]
        },
    )
    save_json(out / "report.json", report)
    (out / "RISULTATI.md").write_text(card(report))
    save_json(
        out / "manifest.json",
        dict(
            status="complete",
            artifacts={
                f.name: sha(f)
                for f in sorted(out.iterdir())
                if f.is_file() and f.name != "manifest.json"
            },
        ),
    )
    for key, d in decisions.items():
        log(
            f"{key}: delta {d['delta']:+.3f} C, interval {d['interval']}, {d['verdict']}"
        )


def fmt(v, digits=2):
    return "—" if v is None else f"{v:.{digits}f}".replace(".", ",").replace("-", "−")


def card(r) -> str:
    lines = [
        "# Ipotesi 2 — stima della LST a 100 m da Sentinel-3 e covariate",
        "",
        f"Protocollo SHA-256 `{r['protocol_sha256'][:16]}…`. {r['rows']} celle-data, {r['dates']} date; "
        f"valutate fuori fold {r['evaluated_rows']} su {r['evaluated_dates']} date (CV diagonale del modello A).",
        "",
        "## Decisioni principali (MAE per data della LST, Holm a 0,05)",
        "",
        "| Confronto | MAE semplice | MAE complesso | Δ (°C) | Intervallo | Livello | Esito |",
        "|---|---|---|---|---|---|---|",
    ]
    for key, d in r["decisions"].items():
        lines.append(
            f"| {d['complex']} contro {d['simple']} | {fmt(d['mae_simple'], 3)} | {fmt(d['mae_complex'], 3)}"
            f" | {fmt(d['delta'], 3)} | [{fmt(d['interval'][0], 3)}, {fmt(d['interval'][1], 3)}]"
            f" | {fmt(100 * d['interval_level'], 1)}% | {d['verdict']} |"
        )
    lines += [
        "",
        "## LST fuori fold (righe diagonali)",
        "",
        "| Modello | MAE per data | MAE | RMSE | Bias | R² | R² mediano per data | MAE urbano per data |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for k, v in r["results"].items():
        lines.append(
            f"| {k} | {fmt(v['date_macro_mae'])} | {fmt(v['mae'])} | {fmt(v['rmse'])} | {fmt(v['bias'])} | "
            f"{fmt(v['r2'], 3)} | {fmt(v['date_median_r2'], 3)} | "
            f"{fmt(r['urban_results'][k]['date_macro_mae'])} |"
        )
    lines += [
        "",
        "## SUHI ricavata (secondaria)",
        "",
        "| Modello | MAE per data | MAE urbano per data | Errore del riferimento rurale |",
        "|---|---|---|---|",
    ]
    for k, v in r["derived_suhi"].items():
        lines.append(
            f"| {k} | {fmt(v['date_macro_mae'])} | {fmt(v['urban_date_macro_mae'])} | "
            f"{fmt(v['rural_reference_mae'])} |"
        )
    gap = r["rural_estimator_gap"]
    lines += [
        "",
        f"Scarto tra riferimento pesato per celle (LST osservata) e ufficiale: medio {fmt(gap['mean'])} °C, "
        f"assoluto medio {fmt(gap['mean_abs'])} °C.",
        "",
        f"M4 contro M3 (secondario): Δ {fmt(r['secondary_m4_vs_m3']['delta_m3_minus_m4'], 3)} °C, IC 95% "
        f"[{fmt(r['secondary_m4_vs_m3']['interval95'][0], 3)}, {fmt(r['secondary_m4_vs_m3']['interval95'][1], 3)}].",
        "",
        "Valori SHAP e permutazione: associazioni descritte dal modello, non effetti causali.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
