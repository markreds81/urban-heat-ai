"""Train component B (scene intensity), recompose A + B and compare with the direct model.

B(t) has one value per acquisition, so only a few dozen samples exist. Design
fixed before any score:

* Candidates with fixed settings: training mean; OLS on the NDVI contrast
  (municipal median minus rural reference); Ridge (alpha 1, standardised) on
  Sentinel-2 scene descriptors and solar/seasonal phase; the same Ridge plus
  urban air temperature and humidity (ablation, evaluated on the scenes with
  weather).
* Leave-one-block-out cross-validation over 8-day blocks, with a 24-hour
  embargo around test acquisitions.
* The primary B model is the lowest-MAE candidate without weather on the
  Sentinel-2 cohort; the weather variant is reported as an ablation only.

Recomposition: SUHI_hat(x,t) = A_hat(x,t) + B_hat(t) on the out-of-fold cells
of component A (random forest, its best model by CV). A_hat never saw date t
and B_hat never saw the 8-day block of t.

    models/.venv/bin/python -m models.ab.intensity_train --b-dataset data/reports/suhi-b-dataset-20261110 \
        --a-model data/reports/suhi-a-model-20261110 \
        --direct-model data/reports/suhi-model-20261108 --output data/reports/suhi-ab-model-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha, source_file

BLOCK_DAYS = 8
EMBARGO_SECONDS = 86400
A_MODEL = "random_forest"
S2_FEATURES = [
    "ndvi_rural",
    "ndbi_rural",
    "ndvi_municipal",
    "ndbi_municipal",
    "solar_elevation",
    "doy_sin",
    "doy_cos",
]
WEATHER_FEATURES = ["air_temperature", "relative_humidity"]
CANDIDATES = {
    "mean": [],
    "ndvi_contrast": ["ndvi_contrast"],
    "ridge_s2": S2_FEATURES,
    "ridge_s2_weather": S2_FEATURES + WEATHER_FEATURES,
}
PRIMARY_POOL = ["mean", "ndvi_contrast", "ridge_s2"]


def make_model(key):
    from sklearn.linear_model import LinearRegression, Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if key == "ndvi_contrast":
        return LinearRegression()
    return make_pipeline(StandardScaler(), Ridge(alpha=1.0))


class MeanModel:
    def fit(self, x, y):
        self.value = float(np.mean(y))
        return self

    def predict(self, x):
        return np.full(len(x), self.value)


def fit(key, frame):
    model = MeanModel() if key == "mean" else make_model(key)
    features = CANDIDATES[key]
    return (
        model.fit(frame[features] if features else frame[[]], frame.target_b),
        features,
    )


def lobo_predictions(frame, key):
    """Leave-one-8-day-block-out predictions with a 24-hour embargo."""
    seconds = (
        (frame.observed_at - pd.Timestamp("1970-01-01", tz="UTC"))
        .dt.total_seconds()
        .to_numpy()
    )
    out = np.full(len(frame), np.nan)
    for block in sorted(frame.block.unique()):
        test = (frame.block == block).to_numpy()
        near = np.zeros(len(frame), bool)
        for t in seconds[test]:
            near |= np.abs(seconds - t) <= EMBARGO_SECONDS
        train = ~test & ~near
        model, features = fit(key, frame[train])
        out[test] = model.predict(
            frame.loc[test, features] if features else frame.loc[test, []]
        )
    return out


def b_scores(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = p - y
    den = float(((y - y.mean()) ** 2).sum())
    return dict(
        scenes=len(y),
        mae=float(np.abs(err).mean()),
        rmse=float(np.sqrt((err**2).mean())),
        bias=float(err.mean()),
        r2=float(1 - (err**2).sum() / den) if den else None,
    )


def cell_scores(y, p, dates, urban=None):
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = np.abs(p - y)
    out = dict(
        rows=len(y),
        dates=int(len(set(dates))),
        mae=float(err.mean()),
        date_macro_mae=float(pd.Series(err).groupby(np.asarray(dates)).mean().mean()),
    )
    if urban is not None and urban.any():
        out["urban_mae"] = float(err[urban].mean())
    return out


def json_safe(value):
    """Replace non-finite floats with None so the report is strict JSON."""
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def main(args):
    out = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    for directory in [args.b_dataset, args.a_model, args.direct_model]:
        manifest = json.loads((directory / "manifest.json").read_text())
        for name, digest in manifest["artifacts"].items():
            if sha(directory / name) != digest:
                raise ValueError(f"Hash mismatch: {directory / name}")

    scenes = pd.read_parquet(args.b_dataset / "scenes.parquet")
    scenes["observed_at"] = pd.to_datetime(scenes.observed_at, utc=True)
    anchor = scenes.observed_at.min().date()
    scenes["block"] = [
        (t.date() - anchor).days // BLOCK_DAYS for t in scenes.observed_at
    ]
    labelled = scenes[scenes.target_b.notna()].reset_index(drop=True)
    s2_cohort = labelled[
        np.isfinite(labelled[S2_FEATURES + ["ndvi_contrast"]].to_numpy(float)).all(
            axis=1
        )
    ]
    s2_cohort = s2_cohort.reset_index(drop=True)
    weather_cohort = s2_cohort[
        np.isfinite(s2_cohort[WEATHER_FEATURES].to_numpy(float)).all(axis=1)
    ]
    weather_cohort = weather_cohort.reset_index(drop=True)
    log(
        f"Scenes: {len(scenes)}, with B: {len(labelled)}, S2 cohort {len(s2_cohort)}, "
        f"weather cohort {len(weather_cohort)}"
    )

    out.mkdir(parents=True)
    for f in [
        "intensity_train.py",
        "intensity_dataset.py",
        "common.py",
        "spatial_common.py",
    ]:
        shutil.copy2(source_file(f), out / f)
    save_json(
        out / "training_plan.json",
        dict(
            block_days=BLOCK_DAYS,
            embargo_seconds=EMBARGO_SECONDS,
            candidates=CANDIDATES,
            primary_pool=PRIMARY_POOL,
            a_model=A_MODEL,
            frozen_at=pd.Timestamp.now(tz="UTC"),
        ),
    )

    results = {"s2_cohort": {}, "weather_cohort": {}}
    for key in PRIMARY_POOL:
        s2_cohort[f"pred_{key}"] = lobo_predictions(s2_cohort, key)
        results["s2_cohort"][key] = b_scores(
            s2_cohort.target_b, s2_cohort[f"pred_{key}"]
        )
    for key in CANDIDATES:
        p = lobo_predictions(weather_cohort, key)
        results["weather_cohort"][key] = b_scores(weather_cohort.target_b, p)
    primary = min(PRIMARY_POOL, key=lambda k: results["s2_cohort"][k]["mae"])
    final, _ = fit(primary, s2_cohort)
    coefficients = None
    if primary == "ridge_s2":
        ridge = final.named_steps["ridge"]
        coefficients = dict(
            zip(S2_FEATURES, map(float, ridge.coef_))
        )  # per standard deviation
    elif primary == "ndvi_contrast":
        coefficients = dict(
            ndvi_contrast=float(final.coef_[0]), intercept=float(final.intercept_)
        )
    log(
        f"Primary B model: {primary}, LOBO MAE {results['s2_cohort'][primary]['mae']:.3f} C"
    )

    # Recomposition on component A out-of-fold cells.
    a = pd.read_parquet(args.a_model / "oof_predictions.parquet")
    b = s2_cohort[["date", "target_b", f"pred_{primary}", "pred_mean"]].rename(
        columns={f"pred_{primary}": "b_hat", "pred_mean": "b_mean"}
    )
    cells = a.merge(b, on="date", how="inner")
    cells["suhi_obs"] = cells.target_a + cells.target_b
    a_hat = cells[f"pred_{A_MODEL}"].to_numpy()
    dates = cells.date.to_numpy()
    urban = cells.urban_eval.to_numpy(bool)
    recomposition = {
        "A_hat + B_hat": cell_scores(cells.suhi_obs, a_hat + cells.b_hat, dates, urban),
        "A_hat + B_mean": cell_scores(
            cells.suhi_obs, a_hat + cells.b_mean, dates, urban
        ),
        "A_hat + B_obs (oracle B)": cell_scores(
            cells.suhi_obs, a_hat + cells.target_b, dates, urban
        ),
        "A_obs + B_hat (oracle A)": cell_scores(
            cells.suhi_obs, cells.target_a + cells.b_hat, dates, urban
        ),
        "zero SUHI": cell_scores(cells.suhi_obs, np.zeros(len(cells)), dates, urban),
    }
    cells["suhi_hat"] = a_hat + cells.b_hat
    cells.to_parquet(
        out / "recomposed_predictions.parquet", index=False, compression="zstd"
    )

    # Comparison with the direct model on identical cells and dates.
    direct = pd.read_parquet(args.direct_model / "core_test_predictions.parquet")
    joined = cells.merge(
        direct[["date", "cell_row", "cell_col", "predicted_suhi", "target_suhi"]],
        on=["date", "cell_row", "cell_col"],
        how="inner",
    )
    comparison = None
    if not joined.empty:
        jd, ju = joined.date.to_numpy(), joined.urban_eval.to_numpy(bool)
        comparison = dict(
            target_max_abs_difference=float(
                np.abs(joined.target_suhi - joined.suhi_obs).max()
            ),
            direct=cell_scores(joined.suhi_obs, joined.predicted_suhi, jd, ju),
            a_plus_b=cell_scores(joined.suhi_obs, joined.suhi_hat, jd, ju),
            per_date=[
                dict(
                    date=d,
                    rows=len(g),
                    direct_mae=float((g.predicted_suhi - g.suhi_obs).abs().mean()),
                    a_plus_b_mae=float((g.suhi_hat - g.suhi_obs).abs().mean()),
                )
                for d, g in joined.groupby("date")
            ],
        )

    per_scene = s2_cohort[
        [
            "date",
            "product_id",
            "rural_temperature",
            "municipal_median",
            "target_b",
            "ndvi_rural",
            "ndvi_municipal",
            "ndvi_contrast",
            "air_temperature",
        ]
        + [f"pred_{k}" for k in PRIMARY_POOL]
    ]
    per_scene.to_parquet(out / "b_predictions.parquet", index=False, compression="zstd")
    report = dict(
        scenes=len(scenes),
        labelled=len(labelled),
        s2_cohort=len(s2_cohort),
        weather_cohort=len(weather_cohort),
        excluded_labelled_without_s2=len(labelled) - len(s2_cohort),
        rural_reference_available=int(scenes.rural_temperature.notna().sum()),
        b_results=results,
        primary=primary,
        primary_coefficients=coefficients,
        b_correlations={
            f: float(s2_cohort[[f, "target_b"]].corr().iloc[0, 1])
            for f in S2_FEATURES + ["ndvi_contrast", "ndbi_contrast"]
        },
        recomposition=recomposition,
        direct_comparison=comparison,
        per_scene=per_scene.astype(object)
        .where(per_scene.notna(), None)
        .to_dict("records"),
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "pandas", "scikit-learn", "matplotlib"]
        },
    )
    save_json(out / "report.json", json_safe(report))
    figures(out, s2_cohort, primary, recomposition, comparison)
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
    log("Component B and recomposition complete")


def figures(out, s2_cohort, primary, recomposition, comparison):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(13, 5), layout="constrained")
    t = pd.to_datetime(s2_cohort.date)
    ax[0].plot(t, s2_cohort.target_b, "o-", color="#222", label="Observed B")
    ax[0].plot(
        t,
        s2_cohort[f"pred_{primary}"],
        "s--",
        color="#196e59",
        label=f"Predicted B ({primary}, LOBO)",
    )
    ax[0].axhline(0, color="k", lw=0.6)
    ax[0].set(
        ylabel="B = municipal median − rural (°C)",
        title="Scene intensity per acquisition",
    )
    ax[0].legend()
    ax[1].scatter(s2_cohort.ndvi_contrast, s2_cohort.target_b, color="#196e59")
    for _, r in s2_cohort.iterrows():
        ax[1].annotate(r.date[5:], (r.ndvi_contrast, r.target_b), fontsize=7, alpha=0.7)
    ax[1].set(
        xlabel="NDVI municipal median − NDVI rural reference",
        ylabel="Observed B (°C)",
        title="Vegetation contrast and scene intensity",
    )
    fig.savefig(out / "b_scenes.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.5), layout="constrained")
    labels = list(recomposition)
    ax.barh(
        labels, [recomposition[k]["date_macro_mae"] for k in labels], color="#196e59"
    )
    if comparison:
        ax.barh(
            ["Direct model (same cells)", "A_hat + B_hat (same cells)"],
            [
                comparison["direct"]["date_macro_mae"],
                comparison["a_plus_b"]["date_macro_mae"],
            ],
            color="#b8433a",
        )
    ax.set(xlabel="Equal-date MAE of SUHI (°C)", title="Recomposed SUHI, out of fold")
    fig.savefig(out / "recomposition.png", dpi=160)
    plt.close(fig)


def card(report):
    lines = [
        "# Componente B e ricomposizione A + B",
        "",
        f"Scene: {report['scenes']}; con riferimento rurale {report['rural_reference_available']}; "
        f"con B osservato {report['labelled']}; coorte Sentinel-2 {report['s2_cohort']}; "
        f"coorte con meteo {report['weather_cohort']}.",
        "",
        "## B per scena (leave-one-block-out, °C)",
        "",
        "| Coorte | Modello | Scene | MAE | RMSE | Bias | R² |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for cohort, models in report["b_results"].items():
        for key, r in models.items():
            r2 = "—" if r["r2"] is None else f"{r['r2']:.3f}"
            lines.append(
                f"| {cohort} | {key} | {r['scenes']} | {r['mae']:.3f} | {r['rmse']:.3f} | "
                f"{r['bias']:.3f} | {r2} |"
            )
    lines += [
        "",
        f"Modello B primario: **{report['primary']}**.",
        "",
        "## SUHI ricomposto sulle celle fuori fold della componente A",
        "",
        "| Variante | Righe | Date | MAE | MAE per data | MAE urbano |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, r in report["recomposition"].items():
        lines.append(
            f"| {key} | {r['rows']} | {r['dates']} | {r['mae']:.3f} | {r['date_macro_mae']:.3f} | "
            f"{r.get('urban_mae', float('nan')):.3f} |"
        )
    c = report["direct_comparison"]
    if c:
        lines += [
            "",
            "## Confronto con il modello diretto (stesse celle e date)",
            "",
            f"Differenza massima tra i target: {c['target_max_abs_difference']:.4f} °C.",
            "",
            "| Modello | Righe | Date | MAE | MAE per data | MAE urbano |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for key in ["direct", "a_plus_b"]:
            r = c[key]
            lines.append(
                f"| {key} | {r['rows']} | {r['dates']} | {r['mae']:.3f} | {r['date_macro_mae']:.3f} | "
                f"{r.get('urban_mae', float('nan')):.3f} |"
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--b-dataset", type=Path, required=True)
    parser.add_argument("--a-model", type=Path, required=True)
    parser.add_argument("--direct-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
