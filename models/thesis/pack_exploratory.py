"""Consolidated, reproducible results pack for the thesis (figures and tables in Italian).

Reads only the final, hash-verified runs returned by runs(tag) and writes a new
directory with numbered figures (PNG 300 dpi + PDF), tables (CSV + Markdown),
an index with captions and provenance (INDICE.md) and a manifest. Nothing is
recomputed: every number comes from the stored run artifacts.

    models/.venv/bin/python -m models.thesis.pack_exploratory --reports data/reports --output data/reports/tesi-esplorative-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha

# Final runs (see README.md, "Scomposizione della SUHI in due componenti (A + B)"). Key -> (directory, manifest file).
# Runs written by models/run_all.sh with the same tag (directory suffix).
TAG = "20261212"


def runs(tag):
    return {
        "a_dataset": (f"suhi-a-dataset-{tag}", "extraction.json"),
        "a_model": (f"suhi-a-model-{tag}", "manifest.json"),
        "b_dataset": (f"suhi-b-dataset-{tag}", "manifest.json"),
        "ab_model": (f"suhi-ab-model-{tag}", "manifest.json"),
        "sensitivity": (f"suhi-reference-sensitivity-{tag}", "manifest.json"),
        "ablation_ispra": (f"suhi-a-ablation-ispra-{tag}", "manifest.json"),
        "ablation_heights": (f"suhi-a-ablation-heights-{tag}", "manifest.json"),
        "maps": (f"suhi-maps-{tag}", "manifest.json"),
        "static": (f"suhi-a-static-heights-{tag}", "manifest.json"),
    }


MAP_DATE = "2026-08-15"
MODEL_IT = {
    "zero_baseline": "Anomalia zero",
    "ridge": "Ridge",
    "random_forest": "Random Forest",
    "xgboost": "XGBoost",
}
GROUP_IT = {
    "vegetation": "Vegetazione",
    "built-up": "Edificato",
    "terrain": "Terreno",
    "solar geometry": "Geometria solare",
    "water": "Acqua",
    "cropland/bare soil": "Agricolo/suolo nudo",
    "optical brightness": "Luminosità ottica",
    "soil sealing (ISPRA)": "Consumo di suolo (ISPRA)",
    "heights (DSM 2021)": "Altezze (DSM 2021)",
}
VARIANT_IT = {
    "cropland": "Tutti i campi",
    "cropland_500m": "Campi ≥500 m dall'edificato",
    "adopted": "Adottato (campi ≥500 m, 230–270 m)",
    "nonurban_nonwater": "Non urbano e non acqua",
    "nonurban_500m_230_270": "Intermedio (non urbano, ≥500 m, 230–270 m)",
}
FEATURE_IT = {
    "elevation": "Quota",
    "slope": "Pendenza",
    "northness": "Esposizione nord",
    "eastness": "Esposizione est",
    "builtup_distance": "Distanza dall'edificato",
    "solar_elevation": "Elevazione solare",
    "cos_incidence": "Incidenza solare",
    "ndvi": "NDVI",
    "ndbi": "NDBI",
    "mndwi": "MNDWI",
    "brightness": "Luminosità ottica",
    "tree_ctx300": "Copertura arborea (300 m)",
    "tree_ctx900": "Copertura arborea (900 m)",
    "builtup_ctx300": "Edificato (300 m)",
    "builtup_ctx900": "Edificato (900 m)",
    "ndvi_ctx300": "NDVI (300 m)",
    "ndvi_ctx900": "NDVI (900 m)",
    "ndbi_ctx300": "NDBI (300 m)",
    "ndbi_ctx900": "NDBI (900 m)",
    "water_ctx900": "Acqua (900 m)",
    "landcover_10": "Frazione alberi",
    "landcover_40": "Frazione agricola",
    "landcover_50": "Frazione edificata",
}
COLORS = {
    "green": "#196e59",
    "grey": "#9aa4b0",
    "blue": "#4b6fa8",
    "red": "#b8433a",
    "ochre": "#c58b2b",
}


def it(value, digits=2, signed=False):
    """Italian decimal formatting for Markdown tables ('—' for missing)."""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "—"
    text = f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"
    return text.replace(".", ",").replace("-", "−")


def thousands(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def markdown_table(frame: pd.DataFrame) -> str:
    lines = ["| " + " | ".join(frame.columns) + " |", "|" + "---|" * len(frame.columns)]
    lines += [
        "| " + " | ".join(str(v) for v in row) + " |"
        for row in frame.itertuples(index=False)
    ]
    return "\n".join(lines) + "\n"


class Pack:
    def __init__(self, out: Path):
        self.out = out
        (out / "figure").mkdir(parents=True)
        (out / "tabelle").mkdir()
        self.items = []

    def figure(self, fig, number, slug, title, caption, sources):
        stem = f"figura_{number:02d}_{slug}"
        for ext in ["png", "pdf"]:
            fig.savefig(
                self.out / "figure" / f"{stem}.{ext}", dpi=300, bbox_inches="tight"
            )
        import matplotlib.pyplot as plt

        plt.close(fig)
        self.items.append(
            dict(
                kind="Figura",
                number=number,
                file=f"figure/{stem}.png",
                title=title,
                caption=caption,
                sources=sources,
            )
        )

    def table(self, frame_csv, frame_md, number, slug, title, caption, sources):
        stem = f"tabella_{number:02d}_{slug}"
        frame_csv.to_csv(self.out / "tabelle" / f"{stem}.csv", index=False)
        (self.out / "tabelle" / f"{stem}.md").write_text(
            f"# Tabella {number}. {title}\n\n"
            + markdown_table(frame_md)
            + f"\n{caption}\n"
        )
        self.items.append(
            dict(
                kind="Tabella",
                number=number,
                file=f"tabelle/{stem}.md",
                title=title,
                caption=caption,
                sources=sources,
            )
        )


def setup_matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titleweight": "bold",
            "figure.dpi": 100,
        }
    )
    return plt


def load_map(maps_dir: Path, date: str, layer: str, grid: dict):
    payload = json.loads((maps_dir / "dates" / f"{date}.json").read_text())
    values = np.array(
        [
            np.nan if v is None else v * payload["scale"]
            for v in payload["layers"][layer]
        ]
    )
    rows, cols = grid["shape"]
    image = np.full((rows, cols), np.nan)
    image[np.array(grid["iy"]), np.array(grid["ix"])] = values
    return image


def main(args):
    reports, out = args.reports, args.output
    RUNS = runs(args.tag)
    if out.exists():
        raise ValueError("Output directory must be new")
    sources = {}
    for key, (name, manifest) in RUNS.items():
        directory = reports / name
        if (directory / "INVALIDATO.md").exists():
            raise ValueError(f"{name} is marked invalid")
        m = json.loads((directory / manifest).read_text())
        for f, digest in m["artifacts"].items():
            if sha(directory / f) != digest:
                raise ValueError(f"Hash mismatch: {directory / f}")
        sources[key] = dict(run=name, manifest_sha256=sha(directory / manifest))
    R = {k: reports / v[0] for k, v in RUNS.items()}
    plt = setup_matplotlib()
    pack = Pack(out)

    a_ext = json.loads((R["a_dataset"] / "extraction.json").read_text())
    a = json.loads((R["a_model"] / "report.json").read_text())
    ab = json.loads((R["ab_model"] / "report.json").read_text())
    maps_index = json.loads((R["maps"] / "index.json").read_text())
    grid = json.loads((R["maps"] / "grid.json").read_text())
    static_info = json.loads((R["static"] / "static_sources.json").read_text())

    # --- Figura 1: disponibilità delle scene Landsat -------------------------------------------
    scenes = pd.DataFrame(a_ext["scenes"])
    scenes["mese"] = pd.to_datetime(scenes.observed_at).dt.strftime("%Y-%m")
    monthly = scenes.groupby("mese").agg(
        consegnate=("status", "size"),
        usate=("status", lambda s: int((s == "complete").sum())),
    )
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.2), layout="constrained")
    x = np.arange(len(monthly))
    ax[0].bar(
        x - 0.2, monthly.consegnate, 0.4, color=COLORS["grey"], label="Consegnate"
    )
    ax[0].bar(
        x + 0.2,
        monthly.usate,
        0.4,
        color=COLORS["green"],
        label="Usate (≥80% celle valide)",
    )
    ax[0].set_xticks(x, monthly.index, rotation=60)
    ax[0].set(ylabel="Scene Landsat", title="Scene per mese")
    ax[0].legend(frameon=False)
    t = pd.to_datetime(scenes.observed_at)
    ax[1].scatter(
        t,
        100 * scenes.municipal_coverage,
        s=14,
        c=np.where(scenes.status == "complete", COLORS["green"], COLORS["grey"]),
    )
    ax[1].axhline(80, color="k", lw=0.8, ls="--")
    ax[1].set(
        ylabel="Celle comunali con LST valida (%)",
        title="Copertura del comune per scena",
    )
    pack.figure(
        fig,
        1,
        "disponibilita_scene",
        "Disponibilità delle scene Landsat",
        f"Scene Landsat 8/9 consegnate (ottobre 2025 – ottobre 2026) e usate dal modello: "
        f"{int((scenes.status == 'complete').sum())} su {len(scenes)} hanno almeno l'80% delle celle comunali "
        "con LST valida (QA clear, incertezza ≤3 K, supporto ≥80% della cella da 100 m).",
        ["a_dataset"],
    )

    # --- Figura 2: scomposizione su una data estiva -----------------------------------------
    d = next(x for x in maps_index["dates"] if x["date"] == MAP_DATE)
    extent = [
        grid["bounds"][0] / 1000,
        grid["bounds"][2] / 1000,
        grid["bounds"][1] / 1000,
        grid["bounds"][3] / 1000,
    ]
    lst = load_map(R["maps"], MAP_DATE, "lst", grid)
    a_obs = load_map(R["maps"], MAP_DATE, "a_observed", grid)
    suhi_obs = load_map(R["maps"], MAP_DATE, "suhi_observed", grid)
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.8), layout="constrained")
    lim_a = np.nanpercentile(np.abs(a_obs), 98)
    lim_s = np.nanpercentile(np.abs(suhi_obs), 98)
    for axis, image, title, cmap, vmin, vmax in [
        (
            ax[0],
            lst,
            "LST osservata (°C)",
            "inferno",
            np.nanpercentile(lst, 2),
            np.nanpercentile(lst, 98),
        ),
        (
            ax[1],
            a_obs,
            f"A = LST − mediana comunale\n(mediana {it(d['municipal_median'], 1)} °C)",
            "RdBu_r",
            -lim_a,
            lim_a,
        ),
        (
            ax[2],
            suhi_obs,
            f"SUHI = LST − riferimento rurale\n(riferimento {it(d['rural_temperature'], 1)} °C)",
            "RdBu_r",
            -lim_s,
            lim_s,
        ),
    ]:
        im = axis.imshow(
            image,
            extent=extent,
            cmap=cmap,
            vmin=vmin,
            vmax=vmax,
            interpolation="nearest",
        )
        axis.set(title=title, xlabel="Est (km, EPSG:32632)", ylabel="Nord (km)")
        fig.colorbar(im, ax=axis, shrink=0.8, label="°C")
    pack.figure(
        fig,
        2,
        "scomposizione",
        f"Scomposizione SUHI = A + B, {MAP_DATE}",
        f"Acquisizione Landsat del {MAP_DATE}. A destra la SUHI rispetto al riferimento rurale adottato: "
        f"B = mediana comunale − riferimento = {it(d['b_observed'], 2, True)} °C, costante sulla scena, per cui "
        "SUHI = A + B. Celle da 100 m, EPSG:32632; celle vuote: LST non valida.",
        ["maps", "a_dataset"],
    )

    # --- Tabella 1 / Figura 3: componente A ------------------------------------------------
    rows = []
    for key in ["zero_baseline", "ridge", "random_forest", "xgboost"]:
        r, u = a["results"][key], a["urban_results"].get(key)
        rows.append(
            dict(
                modello=MODEL_IT[key],
                mae=r["mae"],
                mae_per_data=r["date_macro_mae"],
                rmse=r["rmse"],
                r2=r["r2"],
                r2_mediano_per_data=r["date_median_r2"],
                mae_urbano=u["mae"] if u else None,
            )
        )
    t1 = pd.DataFrame(rows)
    pack.table(
        t1,
        pd.DataFrame(
            {
                "Modello": t1.modello,
                "MAE (°C)": t1.mae.map(it),
                "MAE per data (°C)": t1.mae_per_data.map(it),
                "RMSE (°C)": t1.rmse.map(it),
                "R²": t1.r2.map(lambda v: it(v, 3)),
                "R² mediano per data": t1.r2_mediano_per_data.map(lambda v: it(v, 3)),
                "MAE celle urbane (°C)": t1.mae_urbano.map(it),
            }
        ),
        1,
        "componente_a",
        "Componente A: validazione incrociata spazio-temporale",
        f"Previsioni fuori fold su {thousands(a['evaluated_rows'])} celle-data e {a['evaluated_dates']} date: ogni "
        "previsione riguarda date non viste e luoghi a più di 500 m dal training (5 fold diagonali, blocchi di "
        "8 giorni e 3 km, embargo 24 h). Iperparametri fissati a priori.",
        ["a_model"],
    )
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.2), layout="constrained")
    ax[0].bar(
        t1.modello,
        t1.mae_per_data,
        color=[COLORS["grey"], COLORS["blue"], COLORS["green"], COLORS["ochre"]],
    )
    ax[0].set(ylabel="MAE per data (°C)", title="Errore della componente A")
    dates = pd.DataFrame(a["results"]["random_forest"]["dates"])
    ax[1].bar(
        pd.to_datetime(dates.date).dt.strftime("%d/%m/%y"),
        dates.mae,
        color=COLORS["green"],
    )
    ax[1].tick_params(axis="x", rotation=70, labelsize=8)
    ax[1].set(ylabel="MAE (°C)", title="Random Forest: errore per data")
    pack.figure(
        fig,
        3,
        "componente_a",
        "Errore della componente A",
        "A sinistra l'errore medio per data dei modelli (fuori fold); a destra l'errore del modello migliore "
        "(Random Forest) per ciascuna delle 33 date.",
        ["a_model"],
    )

    # --- Figura 4 / Tabella 2: interpretazione -----------------------------------------------
    groups = sorted(a["shap_groups_mean_abs"], key=a["shap_groups_mean_abs"].get)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4), layout="constrained")
    y = np.arange(len(groups))
    ax[0].barh(
        y - 0.2,
        [a["shap_groups_mean_abs"][g] for g in groups],
        0.4,
        color=COLORS["green"],
        label="Tutte le celle",
    )
    ax[0].barh(
        y + 0.2,
        [a["shap_groups_mean_abs_urban"][g] for g in groups],
        0.4,
        color=COLORS["red"],
        label="Poligono urbano",
    )
    ax[0].set_yticks(y, [GROUP_IT[g] for g in groups])
    ax[0].set(xlabel="Media |SHAP| del gruppo (°C)", title="SHAP per gruppo (XGBoost)")
    ax[0].legend(frameon=False)
    shap = pd.read_parquet(R["a_model"] / "shap_sample.parquet")
    top = sorted(a["shap_mean_abs"], key=a["shap_mean_abs"].get, reverse=True)[:8]
    ax[1].barh(
        [FEATURE_IT.get(f, f) for f in top[::-1]],
        [a["shap_mean_abs"][f] for f in top[::-1]],
        color=COLORS["blue"],
    )
    ax[1].set(xlabel="Media |SHAP| (°C)", title="Le 8 feature più importanti")
    pack.figure(
        fig,
        4,
        "interpretazione",
        "Contributo delle variabili alla componente A",
        f"Valori SHAP esatti (TreeSHAP) del modello XGBoost finale su {thousands(len(shap))} celle-data campionate in "
        "modo uniforme per data. Si tratta di associazioni descritte dal modello, non di effetti causali.",
        ["a_model"],
    )
    perm = a["grouped_permutation"]
    t2 = pd.DataFrame(
        [
            dict(
                gruppo=GROUP_IT[g],
                shap_tutte=a["shap_groups_mean_abs"][g],
                shap_urbane=a["shap_groups_mean_abs_urban"][g],
                permutazione_rf=perm["random_forest"][g],
                permutazione_xgb=perm["xgboost"][g],
            )
            for g in sorted(
                a["shap_groups_mean_abs"],
                key=a["shap_groups_mean_abs"].get,
                reverse=True,
            )
        ]
    )
    pack.table(
        t2,
        pd.DataFrame(
            {
                "Gruppo": t2.gruppo,
                "|SHAP| tutte (°C)": t2.shap_tutte.map(it),
                "|SHAP| urbane (°C)": t2.shap_urbane.map(it),
                "Permutazione RF (Δ MAE, °C)": t2.permutazione_rf.map(
                    lambda v: it(v, 3)
                ),
                "Permutazione XGBoost (Δ MAE, °C)": t2.permutazione_xgb.map(
                    lambda v: it(v, 3)
                ),
            }
        ),
        2,
        "interpretazione",
        "Importanza dei gruppi di variabili",
        "SHAP sul modello XGBoost finale e aumento dell'errore fuori fold quando un gruppo viene permutato entro "
        "ciascuna data (le variabili costanti entro la data, come l'elevazione solare, non sono misurabili con la "
        "permutazione).",
        ["a_model"],
    )

    # --- Figura 5 / Tabella 3: componente B --------------------------------------------------
    ps = pd.DataFrame(ab["per_scene"])
    t = pd.to_datetime(ps.date)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.4), layout="constrained")
    ax[0].plot(t, ps.target_b, "o-", color="#222", label="B osservato")
    ax[0].plot(
        t,
        ps.pred_ridge_s2,
        "s--",
        color=COLORS["green"],
        label="B previsto (Ridge S2, LOBO)",
    )
    ax[0].axhline(0, color="k", lw=0.6)
    ax[0].set(
        ylabel="B = mediana comunale − riferimento (°C)", title="Intensità di scena B"
    )
    ax[0].legend(frameon=False)
    ax[1].scatter(ps.ndvi_rural, ps.target_b, color=COLORS["green"])
    ax[1].set(
        xlabel="NDVI medio del riferimento rurale (Sentinel-2)",
        ylabel="B osservato (°C)",
        title=f"B e stato dei campi (r = {it(ab['b_correlations']['ndvi_rural'])})",
    )
    pack.figure(
        fig,
        5,
        "componente_b",
        "Componente B: intensità di scena",
        "B è negativo quasi sempre: la mediana del comune è più fredda dei campi di riferimento, soprattutto "
        "d'estate dopo la mietitura. Le previsioni sono leave-one-block-out (blocchi di 8 giorni, embargo 24 h).",
        ["ab_model", "b_dataset"],
    )
    rows = []
    for cohort, label in [("s2_cohort", "Sentinel-2"), ("weather_cohort", "Con meteo")]:
        for key, r in ab["b_results"][cohort].items():
            rows.append(
                dict(
                    coorte=label,
                    modello=key,
                    scene=r["scenes"],
                    mae=r["mae"],
                    rmse=r["rmse"],
                    r2=r["r2"],
                )
            )
    t3 = pd.DataFrame(rows)
    names = {
        "mean": "Media",
        "ndvi_contrast": "OLS contrasto NDVI",
        "ridge_s2": "Ridge S2",
        "ridge_s2_weather": "Ridge S2 + meteo",
    }
    pack.table(
        t3,
        pd.DataFrame(
            {
                "Coorte": t3.coorte,
                "Modello": t3.modello.map(names),
                "Scene": t3.scene,
                "MAE (°C)": t3.mae.map(it),
                "RMSE (°C)": t3.rmse.map(it),
                "R²": t3.r2.map(lambda v: it(v, 3)),
            }
        ),
        3,
        "componente_b",
        "Componente B: errore leave-one-block-out",
        "Il modello primario (Ridge S2) è scelto sulla coorte Sentinel-2; il meteo urbano (ITIS, SkyTel) è "
        "valutato solo come ablazione e non migliora la previsione.",
        ["ab_model"],
    )

    # --- Figura 6 / Tabella 4: ricomposizione e confronto --------------------------------------
    rec = ab["recomposition"]
    rec_it = {
        "A_hat + B_hat": "A previsto + B previsto",
        "A_hat + B_mean": "A previsto + B medio",
        "A_hat + B_obs (oracle B)": "A previsto + B osservato",
        "A_obs + B_hat (oracle A)": "A osservato + B previsto",
        "zero SUHI": "SUHI = 0",
    }
    t4 = pd.DataFrame(
        [
            dict(
                variante=rec_it[k],
                righe=v["rows"],
                mae=v["mae"],
                mae_per_data=v["date_macro_mae"],
                mae_urbano=v.get("urban_mae"),
            )
            for k, v in rec.items()
        ]
    )
    comp = ab["direct_comparison"]
    t4b = pd.DataFrame(
        [
            dict(
                variante="Modello diretto (stesse celle)",
                righe=comp["direct"]["rows"],
                mae=comp["direct"]["mae"],
                mae_per_data=comp["direct"]["date_macro_mae"],
                mae_urbano=comp["direct"].get("urban_mae"),
            ),
            dict(
                variante="A + B (stesse celle)",
                righe=comp["a_plus_b"]["rows"],
                mae=comp["a_plus_b"]["mae"],
                mae_per_data=comp["a_plus_b"]["date_macro_mae"],
                mae_urbano=comp["a_plus_b"].get("urban_mae"),
            ),
        ]
    )
    t4 = pd.concat([t4, t4b], ignore_index=True)
    pack.table(
        t4,
        pd.DataFrame(
            {
                "Variante": t4.variante,
                "Righe": t4.righe.map(thousands),
                "MAE (°C)": t4.mae.map(it),
                "MAE per data (°C)": t4.mae_per_data.map(it),
                "MAE urbano (°C)": t4.mae_urbano.map(it),
            }
        ),
        4,
        "ricomposizione",
        "SUHI ricomposto e confronto con il modello diretto",
        "Le righe con B o A osservati isolano le due fonti d'errore. Il confronto con il modello diretto usa le "
        f"stesse {thousands(comp['direct']['rows'])} celle e {comp['direct']['dates']} date (target identici). Cautela: "
        + "quelle date erano già state esaminate e A + B usa Sentinel-2 successivo alla scena (stima retrospettiva).",
        ["ab_model"],
    )
    pd_ = pd.DataFrame(comp["per_date"])
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    xx = np.arange(len(pd_))
    ax.bar(xx - 0.2, pd_.direct_mae, 0.4, color=COLORS["grey"], label="Modello diretto")
    ax.bar(xx + 0.2, pd_.a_plus_b_mae, 0.4, color=COLORS["green"], label="A + B")
    ax.set_xticks(xx, pd.to_datetime(pd_.date).dt.strftime("%d/%m/%Y"))
    ax.set(ylabel="MAE SUHI (°C)", title="Stesse celle e date: modello diretto e A + B")
    ax.legend(frameon=False)
    pack.figure(
        fig,
        6,
        "confronto_diretto",
        "Confronto con il modello diretto",
        "Errore del SUHI sulle date di test del modello diretto, sulle stesse celle. Il 4 giugno 2026 nessuno "
        "dei due modelli prevede il riferimento rurale insolitamente fresco.",
        ["ab_model"],
    )

    # --- Figura 7 / Tabella 5: sensibilità del riferimento rurale ------------------------------
    sens = pd.read_csv(R["sensitivity"] / "sensitivity.csv")
    per = pd.read_csv(R["sensitivity"] / "per_scene.csv")
    fig, ax = plt.subplots(figsize=(11, 4.4), layout="constrained")
    colors = dict(
        adopted=COLORS["green"],
        cropland_500m=COLORS["ochre"],
        nonurban_nonwater=COLORS["blue"],
        nonurban_500m_230_270="#9b4f96",
    )
    for variant, color in colors.items():
        ax.plot(
            pd.to_datetime(per.date),
            per[f"SUHII_urban_{variant}_mean"],
            "o-",
            ms=3,
            color=color,
            label=VARIANT_IT[variant],
        )
    ax.axhline(0, color="k", lw=0.6)
    ax.set(
        ylabel="SUHII urbana (°C)",
        title="SUHI del poligono urbano secondo il riferimento rurale",
    )
    ax.legend(frameon=False, fontsize=8)
    pack.figure(
        fig,
        7,
        "sensibilita_riferimento",
        "Sensibilità al riferimento rurale",
        "LST media del poligono urbano meno il riferimento rurale (media pesata per area), per varianti interne al "
        "comune. In estate il segno dipende dal tipo di superficie usata come riferimento.",
        ["sensitivity"],
    )
    s = sens[sens.scenes_with_reference > 0]
    pack.table(
        s,
        pd.DataFrame(
            {
                "Variante": s.variant.map(VARIANT_IT),
                "Statistica": s.statistic.map({"mean": "media", "median": "mediana"}),
                "Area (km²)": s.mask_area_km2.map(it),
                "Scene": s.scenes_with_reference,
                "SUHII estate (°C)": s.SUHII_urban_mean_summer.map(
                    lambda v: it(v, 2, True)
                ),
                "SUHII primavera (°C)": s.SUHII_urban_mean_spring.map(
                    lambda v: it(v, 2, True)
                ),
                "MAE B (°C)": s.B_lobo_mae_ridge_s2.map(it),
                "MAE SUHI per data (°C)": s.SUHI_recomposed_date_mae.map(it),
            }
        ),
        5,
        "sensibilita_riferimento",
        "Sensibilità del riferimento rurale",
        "La variante \"tutti i campi\" non raggiunge la copertura dell'80% per frammentazione (massimo 76,8%) ed "
        "è esclusa. Riferimento operativo: adottato, media (decisione del maintainer).",
        ["sensitivity"],
    )

    # --- Figura 8 / Tabella 6: ablazioni ------------------------------------------------------
    rows = []
    for key, label in [
        ("ablation_ispra", "Consumo di suolo ISPRA"),
        ("ablation_heights", "Altezze DSM 2021"),
    ]:
        rep = json.loads((R[key] / "report.json").read_text())
        last = rep["comparison"]["last"]
        for model, c in rep["comparison"]["by_model"].items():
            rows.append(
                dict(
                    aggiunta=label,
                    modello=MODEL_IT[model],
                    base=rep["results"][f"base/{model}"]["date_macro_mae"],
                    con_aggiunta=rep["results"][f"{last}/{model}"]["date_macro_mae"],
                    differenza=c["difference"],
                    ic_basso=c["interval"][0],
                    ic_alto=c["interval"][1],
                    differenza_urbana=c["urban_difference"],
                    ic_urbano_basso=c["urban_interval"][0],
                    ic_urbano_alto=c["urban_interval"][1],
                )
            )
    t6 = pd.DataFrame(rows)
    pack.table(
        t6,
        pd.DataFrame(
            {
                "Aggiunta": t6.aggiunta,
                "Modello": t6.modello,
                "Base (°C)": t6.base.map(lambda v: it(v, 3)),
                "Con aggiunta (°C)": t6.con_aggiunta.map(lambda v: it(v, 3)),
                "Differenza [IC 95%]": [
                    f"{it(r.differenza, 3, True)} [{it(r.ic_basso, 3, True)}, {it(r.ic_alto, 3, True)}]"
                    for r in t6.itertuples()
                ],
                "Celle urbane [IC 95%]": [
                    f"{it(r.differenza_urbana, 3, True)} [{it(r.ic_urbano_basso, 3, True)}, {it(r.ic_urbano_alto, 3, True)}]"
                    for r in t6.itertuples()
                ],
            }
        ),
        6,
        "ablazioni",
        "Ablazioni: consumo di suolo e altezze",
        "MAE per data fuori fold sulle stesse 1.187.114 righe e con la stessa validazione; intervalli bootstrap a "
        "blocchi di 8 giorni. Valori negativi = miglioramento.",
        ["ablation_ispra", "ablation_heights"],
    )
    fig, ax = plt.subplots(figsize=(9, 4), layout="constrained")
    yy = np.arange(len(t6))
    ax.errorbar(
        t6.differenza,
        yy,
        xerr=[t6.differenza - t6.ic_basso, t6.ic_alto - t6.differenza],
        fmt="o",
        color=COLORS["green"],
        capsize=3,
    )
    ax.axvline(0, color="k", lw=0.8)
    ax.set_yticks(yy, [f"{r.aggiunta} – {r.modello}" for r in t6.itertuples()])
    ax.set(
        xlabel="Differenza del MAE per data rispetto al modello base (°C)",
        title="Effetto delle variabili aggiunte",
    )
    pack.figure(
        fig,
        8,
        "ablazioni",
        "Effetto delle variabili urbanistiche aggiunte",
        "Differenza dell'errore con intervallo al 95%. Nessuna aggiunta migliora il Random Forest; le altezze "
        "migliorano XGBoost di circa 0,02 °C, soprattutto tramite il volume arboreo.",
        ["ablation_ispra", "ablation_heights"],
    )

    # --- Figura 9: mappe di modello e spiegazione -----------------------------------------------
    panels = [
        ("a_observed", "A osservato"),
        ("a_predicted", "A previsto (data esclusa dal training)"),
        ("shap_vegetation", "SHAP vegetazione"),
        ("shap_built_up", "SHAP edificato"),
    ]
    fig, ax = plt.subplots(2, 2, figsize=(12, 9.5), layout="constrained")
    lim = np.nanpercentile(
        np.abs(load_map(R["maps"], MAP_DATE, "a_observed", grid)), 98
    )
    for axis, (layer, title) in zip(ax.ravel(), panels):
        im = axis.imshow(
            load_map(R["maps"], MAP_DATE, layer, grid),
            extent=extent,
            cmap="RdBu_r" if "shap" not in layer else "PuOr_r",
            vmin=-lim,
            vmax=lim,
            interpolation="nearest",
        )
        axis.set(title=title, xlabel="Est (km, EPSG:32632)", ylabel="Nord (km)")
        fig.colorbar(im, ax=axis, shrink=0.8, label="°C")
    pack.figure(
        fig,
        9,
        "mappe_modello",
        f"Mappe della componente A, {MAP_DATE}",
        f"Anomalia osservata e prevista (XGBoost in cross-fitting temporale: la data non è nel training; MAE "
        f"della data {it(d['a_mae'])} °C) e contributi SHAP di due gruppi, sulla stessa scala. Mappe disponibili "
        "nel Web GIS per tutte le 33 date.",
        ["maps"],
    )

    # --- Tabella 7: dati e fonti ------------------------------------------------------------
    t7 = pd.DataFrame(
        [
            dict(
                dato="Landsat 8/9 C2 L2 ST",
                uso="LST, target",
                risoluzione="30 m (termico 100 m)",
                periodo="ott 2025 – ott 2026",
                licenza="USGS, pubblico dominio",
                note="consegna SIGEO, 96 scene",
            ),
            dict(
                dato="Sentinel-2 L2A",
                uso="Indici spettrali, B",
                risoluzione="10/20 m",
                periodo="ott 2025 – ott 2026",
                licenza="Copernicus, libera",
                note="consegna SIGEO, 224 acquisizioni",
            ),
            dict(
                dato="ESA WorldCover 2021 v200",
                uso="Copertura del suolo, riferimento rurale",
                risoluzione="10 m",
                periodo="2021",
                licenza="CC BY 4.0",
                note="progetto QGIS",
            ),
            dict(
                dato="DTM Regione Toscana",
                uso="Quota, pendenza, esposizione",
                risoluzione="10 m",
                periodo="—",
                licenza="CC BY 3.0 IT",
                note="progetto QGIS",
            ),
            dict(
                dato="ISPRA consumo di suolo",
                uso="Ablazione",
                risoluzione="10 m",
                periodo="2025",
                licenza="CC BY 4.0 IT",
                note=f"SHA-256 {static_info['ispra']['sha256'][:12]}…",
            ),
            dict(
                dato="Regione Toscana DSM 2021",
                uso="Ablazione (altezze)",
                risoluzione="1 m",
                periodo="lug–ago 2021",
                licenza="CC BY 4.0",
                note=f"{static_info['heights']['tiles_used']} fogli",
            ),
            dict(
                dato="Stazioni ITIS, SkyTel, AirQino, SIR",
                uso="Ablazione di B (meteo)",
                risoluzione="puntuale",
                periodo="vari",
                licenza="fornitori",
                note="temperatura dell'aria ≠ LST",
            ),
        ]
    )
    pack.table(
        t7,
        t7.rename(columns=str.capitalize),
        7,
        "dati_fonti",
        "Dati e fonti",
        "Fonti usate dal modello finale e dalle analisi; citazione richiesta: \"Fonte dei dati: Regione Toscana – "
        "DSM 2021\" e attribuzioni CC BY.",
        ["static", "a_dataset"],
    )

    # --- Indice e manifest -----------------------------------------------------------------
    lines = [
        "# Risultati per la tesi — modello SUHI A + B (Arezzo)",
        "",
        "Pacchetto generato da `models/thesis/pack_exploratory.py` a partire dai run definitivi, verificati con SHA-256. "
        "Nessun numero è ricalcolato: tutto proviene dagli artefatti dei run.",
        "",
        "## Run sorgenti",
        "",
        "| Chiave | Run | SHA-256 del manifest |",
        "|---|---|---|",
    ]
    lines += [
        f"| {k} | `{v['run']}` | `{v['manifest_sha256'][:16]}…` |"
        for k, v in sources.items()
    ]
    for kind in ["Figura", "Tabella"]:
        lines += ["", f"## {kind}e" if kind == "Tabella" else "## Figure", ""]
        for item in [i for i in pack.items if i["kind"] == kind]:
            lines += [
                f"**{kind} {item['number']}. {item['title']}** — [`{item['file']}`]({item['file']})",
                "",
                item["caption"],
                "",
                f"Fonti: {', '.join(sources[s]['run'] for s in item['sources'])}.",
                "",
            ]
    (out / "INDICE.md").write_text("\n".join(lines))
    save_json(
        out / "manifest.json",
        dict(
            status="complete",
            sources=sources,
            environment={
                p: importlib.metadata.version(p)
                for p in ["numpy", "pandas", "matplotlib"]
            },
            artifacts={
                str(f.relative_to(out)): sha(f)
                for f in sorted(out.rglob("*"))
                if f.is_file() and f.name != "manifest.json"
            },
        ),
    )
    log(
        f"Thesis pack: {sum(i['kind'] == 'Figura' for i in pack.items)} figures, "
        f"{sum(i['kind'] == 'Tabella' for i in pack.items)} tables"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--reports", type=Path, default=Path("data/reports"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tag", default=TAG, help="suffix of the run directories")
    main(parser.parse_args())
