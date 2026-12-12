"""External test of Hypothesis 2 (models/lst_fusion/PROTOCOLLO_IPOTESI_2.md, section 13).

Trains M0-M4 and the plausibility controls once on every row of the 33 cohort dates (fold procedure: at most
20,000 cells per date, equal weight per date, seed 20261110, unchanged hyperparameters) and evaluates them,
without any change, on the partially cloudy Landsat scenes built by fusion_external_dataset.py.
Decision rules identical to section 8/12.4: date-macro LST MAE; M1 vs M0, M2 vs M1, M3 vs M1; 8-day block
bootstrap (10,000 draws, same time origin) with Holm step-down at 0.05. SUHI is not evaluated.

Run: models/.venv/bin/python -m models.lst_fusion.fusion_external_test --train data/reports/lst-fusion-dataset-20261112 \
       --test data/reports/lst-fusion-external-dataset-20261112 --cv data/reports/lst-fusion-model-20261112 \
       --output data/reports/lst-fusion-external-test-20261112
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
from scipy.stats import spearmanr

from models.shared.common import log, save_json, sha, source_file  # noqa: E402
from models.lst_fusion.fusion_train import (
    INPUTS,
    ML_MODELS,
    PRIMARY,
    PROTOCOL,
    SEASONS,
    TARGET,
    block_bootstrap,  # noqa: E402
    bootstrap_p,
    fit_m0,
    fit_ml,
    holm,
    per_date_mae,
    predict_m0,
    verdict,
)
from models.ab.spatial_train import SEED, date_weights, scores, subsample  # noqa: E402

BLOCK_DAYS = 8
NEAR_INVALID_M = 300.0
NAMES = ["M0", "M1", "M2", "M3", "M4", "s3_raw", "train_mean"]


def load(directory: Path) -> tuple[dict, pd.DataFrame]:
    meta = json.loads((directory / "dataset.json").read_text())
    if meta["status"] != "complete":
        raise ValueError(f"{directory} incomplete")
    for name, digest in meta["artifacts"].items():
        if sha(directory / name) != digest:
            raise ValueError(f"Hash mismatch: {directory / name}")
    scenes = [
        s
        for s in meta["scenes"]
        if s.get("path") and s.get("status", "complete") == "complete"
    ]
    data = pd.concat(
        [pd.read_parquet(directory / s["path"]) for s in scenes], ignore_index=True
    )
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    if not np.isfinite(data[INPUTS + [TARGET]].to_numpy(float)).all():
        raise ValueError(f"Non-finite input or target in {directory}")
    return meta, data


def train_final(train: pd.DataFrame):
    """One training on all cohort rows with the fold procedure; returns name -> predict(frame)."""
    rng = np.random.default_rng(SEED)
    sample = subsample(train, rng)
    w = date_weights(sample)
    m0 = fit_m0(train)
    models = {
        "M0": lambda f: predict_m0(m0, f),
        "s3_raw": lambda f: f.s3_lst.to_numpy(float),
        "train_mean": lambda f, c=float(np.average(sample[TARGET], weights=w)): np.full(
            len(f), c
        ),
    }
    for name, key in ML_MODELS.items():
        model = fit_ml(key, sample, sample[TARGET].to_numpy(float), w)
        models[name] = lambda f, m=model: m.predict(f[INPUTS])
        log(f"  {name} trained")
    residual = fit_ml(
        "xgboost", sample, sample[TARGET].to_numpy(float) - predict_m0(m0, sample), w
    )
    models["M4"] = lambda f, m=residual: predict_m0(m0, f) + m.predict(f[INPUTS])
    return models, dict(
        m0=m0, train_rows=len(sample), train_dates=int(sample.date.nunique())
    )


def main(args):
    out = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    train_meta, train = load(args.train)
    test_meta, test = load(args.test)
    if set(train.date) & set(test.date):
        raise ValueError("A test date is also a training date")
    cv = json.loads((args.cv / "report.json").read_text())
    anchor = min(pd.Timestamp(t) for t in train_meta["all_landsat_times"]).date()
    test["time_block"] = [
        (pd.Timestamp(d).date() - anchor).days // BLOCK_DAYS for d in test.date
    ]
    blocks = test.groupby("date").time_block.first()

    out.mkdir(parents=True)
    for f in [
        "fusion_external_test.py",
        "fusion_external_dataset.py",
        "fusion_train.py",
        "common.py",
    ]:
        shutil.copy2(source_file(f), out / f)
    shutil.copy2(PROTOCOL, out / PROTOCOL.name)
    save_json(
        out / "test_plan.json",
        dict(
            protocol_sha256=sha(PROTOCOL),
            train=str(args.train),
            test=str(args.test),
            test_dates=sorted(set(test.date)),
            seed=SEED,
            frozen_at=pd.Timestamp.now(tz="UTC"),
        ),
    )

    log(f"Training final models on {train.date.nunique()} cohort dates")
    models, info = train_final(train)
    pred = {k: models[k](test) for k in NAMES}
    y, dates = test[TARGET].to_numpy(float), test.date.to_numpy()
    results = {k: scores(y, pred[k], dates) for k in NAMES}
    date_mae = {k: per_date_mae(test, pred[k]) for k in NAMES}

    rng = np.random.default_rng(SEED)
    comparisons = {}
    for complex_, simple in PRIMARY:
        delta, sample = block_bootstrap(
            date_mae[simple], date_mae[complex_], blocks, rng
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
            significant=a["significant"],
            verdict=verdict(c["delta"], a["significant"]),
            cv_verdict=cv["decisions"][key]["verdict"],
        )

    coverage = test.groupby("date").size() / 38479
    near = test.distance_to_invalid.to_numpy() <= NEAR_INVALID_M
    season = pd.to_datetime(test.date).dt.month.map(SEASONS).to_numpy()
    descriptive = dict(
        cv_date_macro_mae={k: cv["results"][k]["date_macro_mae"] for k in NAMES},
        spearman_mae_vs_coverage={
            k: float(spearmanr(coverage.loc[date_mae[k].index], date_mae[k]).statistic)
            for k in NAMES
        },
        near_invalid_mae={
            k: dict(
                within_300m=float(np.abs(pred[k][near] - y[near]).mean()),
                beyond_300m=float(np.abs(pred[k][~near] - y[~near]).mean()),
                rows_within=int(near.sum()),
                rows_beyond=int((~near).sum()),
            )
            for k in NAMES
        },
        by_season={
            s: {
                k: float(date_mae[k][sorted(set(dates[season == s]))].mean())
                for k in NAMES
            }
            for s in ["winter", "spring", "summer", "autumn"]
            if (season == s).any()
        },
        per_date={k: {d: float(v) for d, v in date_mae[k].items()} for k in NAMES},
        per_date_bias={
            k: {
                d: float(v)
                for d, v in pd.Series(pred[k] - y).groupby(dates).mean().items()
            }
            for k in NAMES
        },
    )
    report = dict(
        protocol_sha256=sha(PROTOCOL),
        test_rows=len(test),
        test_dates=int(test.date.nunique()),
        selection=test_meta["selection"],
        training=info,
        results={
            k: {kk: vv for kk, vv in v.items() if kk != "dates"}
            for k, v in results.items()
        },
        decisions=decisions,
        descriptive=descriptive,
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scikit-learn", "xgboost", "scipy"]
        },
    )
    save_json(out / "report.json", report)
    out_pred = test[
        [
            "landsat_extraction_id",
            "date",
            "cell_row",
            "cell_col",
            "x",
            "y",
            "urban_eval",
            "distance_to_invalid",
            TARGET,
            "s3_lst",
        ]
    ].copy()
    for k in NAMES:
        out_pred[f"pred_{k}"] = pred[k]
    out_pred.to_parquet(out / "predictions.parquet", index=False, compression="zstd")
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
            f"{key}: delta {d['delta']:+.3f} C {d['interval']} -> {d['verdict']} (CV: {d['cv_verdict']})"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--test", type=Path, required=True)
    parser.add_argument("--cv", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
