"""Reproducible thesis pack for Hypothesis 2 (figures and tables in Italian).

Reads only the hash-verified Hypothesis 2 runs returned by runs(tag) and writes a new directory with figures
(PNG 300 dpi + PDF), tables (CSV + Markdown), INDICE.md and a manifest. No model is trained. Values come from
the stored reports; the post hoc level/pattern diagnostic is computed from the stored out-of-fold predictions
and is labelled as post hoc.

    models/.venv/bin/python -m models.thesis.pack_hypothesis2 --reports data/reports --output data/reports/tesi-ipotesi2-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import log, save_json, sha
from models.thesis.pack_exploratory import (
    COLORS,
    Pack,
    it,
    markdown_table,
    setup_matplotlib,
    thousands,
)

# Key -> (directory, file listing the artifacts).
# Runs written by models/run_all.sh with the same tag (directory suffix).
TAG = "20261212"


def runs(tag):
    return {
        "a_dataset": (f"suhi-a-dataset-{tag}", "extraction.json"),
        "phase0": (f"lst-fusion-phase0-{tag}", "manifest.json"),
        "dataset": (f"lst-fusion-dataset-{tag}", "dataset.json"),
        "model": (f"lst-fusion-model-{tag}", "manifest.json"),
        "mappable": (f"lst-fusion-mappable-days-{tag}", "manifest.json"),
        "external_dataset": (f"lst-fusion-external-dataset-{tag}", "dataset.json"),
        "external_test": (f"lst-fusion-external-test-{tag}", "manifest.json"),
    }


MODELS = ["M0", "M1", "M2", "M3", "M4", "s3_raw", "train_mean"]
MODEL_IT = {
    "M0": "M0 Calibrazione",
    "M1": "M1 Ridge",
    "M2": "M2 Random Forest",
    "M3": "M3 XGBoost",
    "M4": "M4 XGBoost sui residui",
    "s3_raw": "LST Sentinel-3 grezza",
    "train_mean": "Media di addestramento",
}
SEASON_IT = {
    "winter": "Inverno",
    "spring": "Primavera",
    "summer": "Estate",
    "autumn": "Autunno",
}
GROUP_IT = {
    "vegetation": "Vegetazione",
    "built-up": "Edificato",
    "terrain": "Terreno",
    "solar geometry": "Geometria solare",
    "water": "Acqua",
    "cropland/bare soil": "Agricolo/suolo nudo",
    "optical brightness": "Luminosità ottica",
    "sentinel3": "Sentinel-3",
}
VERDICT = {
    "conferma": "conferma",
    "smentita": "smentita",
    "non conclusivo": "non conclusivo",
}


def level_pattern(pred: pd.DataFrame, target: str) -> pd.DataFrame:
    """Per date and model: mean error (scene level) and correlation of the demeaned fields (pattern)."""
    rows = []
    for date, g in pred.groupby("date"):
        y = g[target].to_numpy(float)
        for m in ["M0", "M1", "M2", "M3", "M4"]:
            p = g[f"pred_{m}"].to_numpy(float)
            rows.append(
                dict(
                    date=date,
                    model=m,
                    level_error=float((p - y).mean()),
                    pattern_corr=float(np.corrcoef(p - p.mean(), y - y.mean())[0, 1]),
                )
            )
    return pd.DataFrame(rows)


def verdict_table(decisions: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for d in decisions.values():
        rows.append(
            dict(
                confronto=f"{d['complex']} contro {d['simple']}",
                mae_semplice=d["mae_simple"],
                mae_complesso=d["mae_complex"],
                delta=d["delta"],
                ic_basso=d["interval"][0],
                ic_alto=d["interval"][1],
                livello=d["interval_level"],
                p_bootstrap=d["p_bootstrap"],
                esito=d["verdict"],
            )
        )
    csv = pd.DataFrame(rows)
    md = pd.DataFrame(
        {
            "Confronto": csv.confronto,
            "MAE semplice (°C)": csv.mae_semplice.map(lambda v: it(v, 2)),
            "MAE complesso (°C)": csv.mae_complesso.map(lambda v: it(v, 2)),
            "Δ (°C)": csv.delta.map(lambda v: it(v, 2, signed=True)),
            "Intervallo": [
                f"[{it(a, 2, True)}, {it(b, 2, True)}]"
                for a, b in zip(csv.ic_basso, csv.ic_alto)
            ],
            "Livello": csv.livello.map(lambda v: it(100 * v, 1) + "%"),
            "Esito": csv.esito,
        }
    )
    return csv, md


def main(args):
    reports, out = args.reports, args.output
    RUNS = runs(args.tag)
    if out.exists():
        raise ValueError("Output directory must be new")
    sources = {}
    for key, (name, listing) in RUNS.items():
        directory = reports / name
        meta = json.loads((directory / listing).read_text())
        for f, digest in meta["artifacts"].items():
            if sha(directory / f) != digest:
                raise ValueError(f"Hash mismatch: {directory / f}")
        sources[key] = dict(run=name, listing_sha256=sha(directory / listing))
    R = {k: reports / v[0] for k, v in RUNS.items()}
    plt = setup_matplotlib()
    pack = Pack(out)

    a_ext = json.loads((R["a_dataset"] / "extraction.json").read_text())
    phase0 = json.loads((R["phase0"] / "report.json").read_text())
    cv = json.loads((R["model"] / "report.json").read_text())
    ext = json.loads((R["external_test"] / "report.json").read_text())
    ext_ds = json.loads((R["external_dataset"] / "dataset.json").read_text())
    mappable = json.loads((R["mappable"] / "report.json").read_text())
    days = pd.read_csv(R["mappable"] / "days.csv", parse_dates=["day"])
    oof = pd.read_parquet(R["model"] / "oof_predictions.parquet")
    ext_pred = pd.read_parquet(R["external_test"] / "predictions.parquet")
    protocol_hashes = {cv["protocol_sha256"], ext["protocol_sha256"]}

    # --- Figura 1: disponibilità ---------------------------------------------------------------
    external_dates = {s["date"] for s in ext_ds["scenes"] if s["status"] == "complete"}
    scenes = pd.DataFrame(
        [
            dict(
                date=pd.Timestamp(s["observed_at"]).tz_localize(None).normalize(),
                coverage=s.get("municipal_coverage", 0.0) or 0.0,
                status=s["status"],
            )
            for s in a_ext["scenes"]
        ]
    )
    scenes["category"] = np.where(
        scenes.status == "complete",
        "coorte",
        np.where(
            scenes.date.dt.strftime("%Y-%m-%d").isin(external_dates), "test", "altre"
        ),
    )
    fig, ax = plt.subplots(
        2,
        1,
        figsize=(11, 6),
        sharex=True,
        layout="constrained",
        gridspec_kw=dict(height_ratios=[1.3, 1]),
    )
    style = dict(
        coorte=(COLORS["green"], "Coorte (≥80% celle valide, 33)"),
        test=(COLORS["ochre"], f"Test esterno ({len(external_dates)})"),
        altre=(COLORS["grey"], "Altre scene"),
    )
    for cat, (color, label) in style.items():
        s = scenes[scenes.category == cat]
        ax[0].scatter(
            s.date, 100 * s.coverage, color=color, s=28, label=label, zorder=3
        )
    ax[0].axhline(80, color="black", lw=0.8, ls="--")
    ax[0].set(
        ylabel="Celle comunali con LST valida (%)", title="Scene Landsat 8/9 (96)"
    )
    ax[0].legend(frameon=False, fontsize=8, loc="upper left")
    extra = days[(days.best_coverage >= 0.8) & (days.landsat != "cohort")]
    monthly = extra.groupby(extra.day.dt.to_period("M")).size()
    ax[1].bar(
        monthly.index.to_timestamp() + pd.Timedelta(days=14),
        monthly.values,
        width=20,
        color=COLORS["blue"],
    )
    ax[1].set(
        ylabel="Giorni",
        title="Giorni mappabili con Sentinel-3 senza Landsat utilizzabile (≥80% celle)",
    )
    pack.figure(
        fig,
        1,
        "disponibilita",
        "Disponibilità dei dati",
        f"In alto, copertura valida delle 96 scene Landsat 8/9 (ottobre 2025 – ottobre 2026): 33 formano la "
        f"coorte di addestramento e validazione, {len(external_dates)} il test esterno. In basso, i "
        f"{mappable['by_threshold']['0.8']['without_usable_landsat']} giorni senza Landsat utilizzabile in "
        f"cui Sentinel-3 copre almeno l'80% delle celle comunali, per mese.",
        ["a_dataset", "mappable", "external_dataset"],
    )

    # --- Figura 2: schema della validazione diagonale ------------------------------------------
    fig, ax = plt.subplots(figsize=(5.2, 4.6), layout="constrained")
    ax.set_xlim(-0.5, 4.5), ax.set_ylim(4.5, -0.5)
    k = 2
    for t in range(5):
        for s in range(5):
            test_cell = t == k and s == k
            excluded = (
                t == k or s == k
            )  # whole time fold k; space fold k (plus 500 m buffer) in every date
            color = COLORS["red"] if test_cell else ("white" if excluded else "#d9e8e3")
            hatch = "///" if (s == k and t != k) else None
            ax.add_patch(
                plt.Rectangle(
                    (s - 0.5, t - 0.5),
                    1,
                    1,
                    facecolor=color,
                    edgecolor="black",
                    lw=0.6,
                    hatch=hatch,
                )
            )
    ax.set_xticks(range(5), [f"S{s + 1}" for s in range(5)])
    ax.set_yticks(range(5), [f"T{t + 1}" for t in range(5)])
    ax.set(
        xlabel="Fold spaziali (blocchi 3 × 3 km)",
        ylabel="Fold temporali (blocchi di 8 giorni)",
        title=f"Fold {k + 1}",
    )
    ax.tick_params(length=0)
    for side in ["top", "right"]:
        ax.spines[side].set_visible(True)
    pack.figure(
        fig,
        2,
        "schema_validazione",
        "Schema della validazione incrociata diagonale",
        "Fold 3 dei 5. Rosso: righe di test (fold temporale 3 e fold spaziale 3). Bianco: escluso "
        "dall'addestramento, cioè tutto il fold temporale 3 e, tratteggiati, i blocchi del fold spaziale 3 in "
        "tutte le date, insieme a una fascia di 500 m attorno (non rappresentabile nello schema). Sono escluse "
        "anche le acquisizioni entro 24 h da una data di test (embargo). Verde: addestramento. Schema "
        "illustrativo, senza dati.",
        ["model"],
    )

    # --- Figura 3: MAE per data dei modelli, validazione e test esterno ------------------------
    fig, ax = plt.subplots(figsize=(10, 4.6), layout="constrained")
    shown = ["M0", "M1", "M2", "M3", "M4", "s3_raw"]
    x = np.arange(len(shown))
    cv_vals = [cv["results"][m]["date_macro_mae"] for m in shown]
    ext_vals = [ext["results"][m]["date_macro_mae"] for m in shown]
    ax.bar(
        x - 0.2,
        cv_vals,
        0.4,
        color=COLORS["green"],
        label="Validazione incrociata (33 date)",
    )
    ax.bar(
        x + 0.2,
        ext_vals,
        0.4,
        color=COLORS["ochre"],
        label=f"Test esterno ({ext['test_dates']} scene nuvolose)",
    )
    for xi, v in zip(x - 0.2, cv_vals):
        ax.text(xi, v + 0.08, it(v), ha="center", fontsize=8)
    for xi, v in zip(x + 0.2, ext_vals):
        ax.text(xi, v + 0.08, it(v), ha="center", fontsize=8)
    ax.set_xticks(x, [MODEL_IT[m].replace(" ", "\n", 1) for m in shown])
    ax.set(ylabel="MAE per data della LST (°C)")
    ax.legend(frameon=False)
    pack.figure(
        fig,
        3,
        "mae_modelli",
        "Errore dei modelli sulla LST",
        f"MAE per data della LST a 100 m. La media di addestramento (non mostrata) vale "
        f"{it(cv['results']['train_mean']['date_macro_mae'])} °C in validazione e "
        f"{it(ext['results']['train_mean']['date_macro_mae'])} °C nel test esterno.",
        ["model", "external_test"],
    )

    # --- Figura 4: livello e struttura (diagnosi a posteriori) ---------------------------------
    lp = level_pattern(oof, "landsat_temperature")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
    for m, color in [("M1", COLORS["green"]), ("M3", COLORS["red"])]:
        s = lp[lp.model == m]
        ax[0].scatter(
            np.abs(s.level_error), s.pattern_corr, color=color, s=24, label=MODEL_IT[m]
        )
    ax[0].set(
        xlabel="Errore del livello della scena, |errore medio| (°C)",
        ylabel="Correlazione entro la data",
        title="Validazione incrociata, una data per punto",
    )
    ax[0].legend(frameon=False)
    ed = (
        pd.DataFrame(ext["descriptive"]["per_date"])
        .reset_index(names="date")
        .sort_values("date")
    )
    ed["date"] = pd.to_datetime(ed.date)
    for m, color in [
        ("M0", COLORS["grey"]),
        ("M1", COLORS["green"]),
        ("M3", COLORS["red"]),
    ]:
        ax[1].plot(ed.date, ed[m], "o-", color=color, ms=4, lw=1, label=MODEL_IT[m])
    ax[1].set(ylabel="MAE della data (°C)", title="Test esterno, per data")
    ax[1].legend(frameon=False)
    fig.autofmt_xdate()
    pack.figure(
        fig,
        4,
        "diagnosi_livello",
        "Livello della scena e struttura spaziale (diagnosi a posteriori)",
        "A sinistra: gli alberi (M3) descrivono la struttura entro la scena meglio del Ridge (M1), ma "
        "sbagliano molto di più il livello della scena. A destra: nel test esterno l'errore degli alberi "
        "esplode nelle date invernali e primaverili, poco rappresentate in addestramento. Analisi fatta dopo "
        "aver visto i risultati: non modifica i verdetti.",
        ["model", "external_test"],
    )

    # --- Tabella 1: dati e fonti -----------------------------------------------------------------
    t1 = pd.DataFrame(
        [
            dict(
                dato="Landsat 8/9 C2 L2 ST",
                uso="Target (LST)",
                risoluzione="30 m (termico 100 m)",
                periodo="ott 2025 – ott 2026",
                licenza="USGS, pubblico dominio",
                note="96 scene; 33 coorte, 16 test",
            ),
            dict(
                dato="Sentinel-3 SLSTR L2 LST",
                uso="Ingresso termico",
                risoluzione="circa 1 km",
                periodo="ott 2025 – ott 2026",
                licenza="Copernicus, libera",
                note="centri nativi, consegna ritagliata",
            ),
            dict(
                dato="Sentinel-2 L2A",
                uso="Indici spettrali",
                risoluzione="10/20 m",
                periodo="ott 2025 – ott 2026",
                licenza="Copernicus, libera",
                note="224 acquisizioni, composito ±15 giorni",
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
                licenza="CC BY 3.0 IT (da verificare)",
                note="progetto QGIS",
            ),
            dict(
                dato="ISPRA consumo di suolo; DSM 2021",
                uso="Solo ablazioni esplorative",
                risoluzione="10 m; 1 m",
                periodo="2025; 2021",
                licenza="CC BY 4.0 IT; CC BY 4.0",
                note="nessun miglioramento",
            ),
            dict(
                dato="Stazioni ITIS, SkyTel, AirQino, SIR",
                uso="Nessuno nel modello principale",
                risoluzione="puntuale",
                periodo="vari",
                licenza="fornitori",
                note="temperatura dell'aria ≠ LST",
            ),
        ]
    )
    pack.table(
        t1,
        t1.rename(columns=str.capitalize),
        1,
        "dati_fonti",
        "Dati e fonti",
        "Dati usati dall'ipotesi 2 e dalle analisi esplorative.",
        ["dataset", "a_dataset"],
    )

    # --- Tabella 2: disponibilità ---------------------------------------------------------------
    sel = ext_ds["selection"]
    t2 = pd.DataFrame(
        [
            dict(voce="Scene Landsat consegnate", valore=len(a_ext["scenes"])),
            dict(
                voce="Scene della coorte (≥80% celle comunali valide)",
                valore=int((scenes.category == "coorte").sum()),
            ),
            dict(
                voce="Date della coorte con Sentinel-3 su ≥80% delle celle (fase 0)",
                valore=phase0["dates_meeting_coverage"],
            ),
            dict(voce="Celle-data della coorte con Sentinel-3", valore=cv["rows"]),
            dict(voce="Scene del test esterno", valore=sel.get("selected", 0)),
            dict(
                voce="  escluse: copertura Sentinel-3 insufficiente",
                valore=sel.get("insufficient_sentinel3_coverage", 0),
            ),
            dict(
                voce="  escluse: entro 24 h dalla coorte",
                valore=sel.get("within_24h_of_cohort", 0),
            ),
            dict(
                voce="  escluse: usate dal modello diretto",
                valore=sel.get("used_by_direct_model", 0),
            ),
            dict(voce="Celle del test esterno", valore=ext["test_rows"]),
            dict(
                voce="Giorni con Sentinel-3 valido",
                valore=mappable["days_with_valid_s3"],
            ),
            dict(
                voce="Giorni mappabili senza Landsat utilizzabile (≥80% celle)",
                valore=mappable["by_threshold"]["0.8"]["without_usable_landsat"],
            ),
        ]
    )
    pack.table(
        t2,
        t2.assign(valore=t2.valore.map(thousands)).rename(columns=str.capitalize),
        2,
        "disponibilita",
        "Disponibilità dei dati",
        "Conteggi dalle fasi del protocollo; nessun valore di temperatura.",
        ["a_dataset", "phase0", "model", "external_dataset", "mappable"],
    )

    # --- Tabella 3: metriche della validazione incrociata --------------------------------------
    rows = []
    for m in MODELS:
        r, u = cv["results"][m], cv["urban_results"][m]
        rows.append(
            dict(
                modello=MODEL_IT[m],
                mae_data=r["date_macro_mae"],
                mae=r["mae"],
                rmse=r["rmse"],
                bias=r["bias"],
                r2=r["r2"],
                r2_mediano_data=r["date_median_r2"],
                mae_urbano_data=u["date_macro_mae"],
            )
        )
    t3 = pd.DataFrame(rows)
    pack.table(
        t3,
        pd.DataFrame(
            {
                "Modello": t3.modello,
                "MAE per data": t3.mae_data.map(it),
                "MAE": t3.mae.map(it),
                "RMSE": t3.rmse.map(it),
                "Bias": t3.bias.map(lambda v: it(v, 2, True)),
                "R²": t3.r2.map(lambda v: it(v, 3)),
                "R² mediano per data": t3.r2_mediano_data.map(lambda v: it(v, 3)),
                "MAE urbano per data": t3.mae_urbano_data.map(it),
            }
        ),
        3,
        "validazione",
        "LST: validazione incrociata spazio-temporale",
        f"Valori in °C (R² adimensionale) su {thousands(cv['evaluated_rows'])} righe di test e "
        f"{cv['evaluated_dates']} date; 5 fold diagonali identici al modello A.",
        ["model"],
    )

    # --- Tabelle 4 e 5: verdetti ---------------------------------------------------------------
    csv, md = verdict_table(cv["decisions"])
    pack.table(
        csv,
        md,
        4,
        "verdetti_validazione",
        "Verdetti della validazione incrociata",
        "Δ = MAE del modello più semplice meno quello del più complesso (positivo: il più complesso è migliore). "
        "Bootstrap di 10.000 ricampionamenti dei blocchi di 8 giorni; intervalli al livello del passo di Holm "
        "(complessivo 0,05). Regole fissate prima dell'esecuzione.",
        ["model"],
    )
    csv, md = verdict_table(ext["decisions"])
    rows = []
    for m in MODELS:
        r = ext["results"][m]
        rows.append(
            dict(
                modello=MODEL_IT[m],
                mae_data=r["date_macro_mae"],
                mae_data_cv=cv["results"][m]["date_macro_mae"],
                bias=r["bias"],
                mae_entro_300m=ext["descriptive"]["near_invalid_mae"][m]["within_300m"],
                mae_oltre_300m=ext["descriptive"]["near_invalid_mae"][m]["beyond_300m"],
            )
        )
    t5b = pd.DataFrame(rows)
    pack.table(
        csv,
        md,
        5,
        "verdetti_test_esterno",
        "Verdetti del test esterno",
        f"{ext['test_dates']} scene Landsat parzialmente nuvolose mai usate da alcun modello "
        f"({thousands(ext['test_rows'])} celle); modelli addestrati una sola volta sulle 33 date. Stesse regole "
        "della Tabella 4.",
        ["external_test"],
    )
    pack.table(
        t5b,
        pd.DataFrame(
            {
                "Modello": t5b.modello,
                "MAE per data, test": t5b.mae_data.map(it),
                "MAE per data, validazione": t5b.mae_data_cv.map(it),
                "Bias, test": t5b.bias.map(lambda v: it(v, 2, True)),
                "MAE entro 300 m da celle non valide": t5b.mae_entro_300m.map(it),
                "MAE oltre 300 m": t5b.mae_oltre_300m.map(it),
            }
        ),
        6,
        "test_esterno",
        "Test esterno: errori per modello",
        "Valori in °C. Le celle entro 300 m da una cella comunale non valida sono le più esposte a contaminazione "
        "da nubi.",
        ["external_test", "model"],
    )

    # --- Tabella 7: errori per stagione ---------------------------------------------------------
    rows = []
    for source, rep, key in [
        ("Validazione", cv, "by_season"),
        ("Test esterno", ext["descriptive"], "by_season"),
    ]:
        for s, vals in rep[key].items():
            rows.append(
                dict(
                    insieme=source,
                    stagione=SEASON_IT[s],
                    **{m: vals[m] for m in ["M0", "M1", "M2", "M3"]},
                )
            )
    t7 = pd.DataFrame(rows)
    pack.table(
        t7,
        pd.DataFrame(
            {
                "Insieme": t7.insieme,
                "Stagione": t7.stagione,
                **{MODEL_IT[m]: t7[m].map(it) for m in ["M0", "M1", "M2", "M3"]},
            }
        ),
        7,
        "stagioni",
        "MAE per data per stagione",
        "Valori in °C. Inverno dicembre–febbraio, primavera marzo–maggio, estate "
        "giugno–agosto, autunno settembre–novembre.",
        ["model", "external_test"],
    )

    # --- Tabella 8: diagnosi livello/struttura (a posteriori) ----------------------------------
    diag = (
        lp.groupby("model")
        .agg(
            errore_livello=("level_error", lambda v: float(np.abs(v).mean())),
            correlazione_mediana=("pattern_corr", "median"),
        )
        .reset_index()
    )
    pack.table(
        diag,
        pd.DataFrame(
            {
                "Modello": diag.model.map(MODEL_IT),
                "Errore medio assoluto del livello per data (°C)": diag.errore_livello.map(
                    it
                ),
                "Correlazione mediana entro la data": diag.correlazione_mediana.map(
                    lambda v: it(v, 3)
                ),
            }
        ),
        8,
        "livello_struttura",
        "Livello della scena e struttura spaziale (diagnosi a posteriori)",
        "Validazione incrociata. Calcolata dalle previsioni fuori fold dopo aver visto i verdetti.",
        ["model"],
    )

    # --- Tabella 9: SUHI ricavata ------------------------------------------------------------------
    rows = [
        dict(
            modello=MODEL_IT[m],
            mae_data=v["date_macro_mae"],
            mae_urbano_data=v["urban_date_macro_mae"],
            errore_riferimento=v["rural_reference_mae"],
        )
        for m, v in cv["derived_suhi"].items()
    ]
    t9 = pd.DataFrame(rows)
    gap = cv["rural_estimator_gap"]
    pack.table(
        t9,
        pd.DataFrame(
            {
                "Modello": t9.modello,
                "MAE per data": t9.mae_data.map(it),
                "MAE urbano per data": t9.mae_urbano_data.map(it),
                "Errore del riferimento rurale stimato": t9.errore_riferimento.map(it),
            }
        ),
        9,
        "suhi_ricavata",
        "SUHI ricavata dalla LST stimata (secondaria)",
        f"Valori in °C. SUHI stimata = LST stimata meno il riferimento rurale stimato (media pesata per area di "
        f"cella); SUHI osservata con il riferimento ufficiale. Lo stimatore per celle differisce da quello "
        f"ufficiale di {it(gap['mean_abs'])} °C in media assoluta.",
        ["model"],
    )

    # --- Tabella 10: interpretazione ------------------------------------------------------------
    perm = cv["grouped_permutation"]
    rows = [
        dict(
            gruppo=GROUP_IT.get(g, g),
            shap_tutte=v,
            shap_urbane=cv["shap_groups_mean_abs_urban"][g],
            perm_m2=perm["M2"][g],
            perm_m3=perm["M3"][g],
        )
        for g, v in cv["shap_groups_mean_abs"].items()
    ]
    t10 = pd.DataFrame(rows).sort_values("shap_tutte", ascending=False)
    pack.table(
        t10,
        pd.DataFrame(
            {
                "Gruppo": t10.gruppo,
                "SHAP medio assoluto, tutte (°C)": t10.shap_tutte.map(it),
                "SHAP medio assoluto, urbane (°C)": t10.shap_urbane.map(it),
                "Permutazione M2 (Δ MAE, °C)": t10.perm_m2.map(lambda v: it(v, 3)),
                "Permutazione M3 (Δ MAE, °C)": t10.perm_m3.map(lambda v: it(v, 3)),
            }
        ),
        10,
        "interpretazione",
        "Contributo dei gruppi di predittori",
        f"TreeSHAP sul modello M3 finale ({thousands(cv['shap_rows'])} celle-data) e aumento del MAE per data "
        "permutando il gruppo entro ciascuna data. Associazioni descritte dal modello, non effetti causali.",
        ["model"],
    )

    lines = [
        "# Risultati per la tesi — ipotesi 2 (stima della LST da Sentinel-3 e covariate)",
        "",
        "Pacchetto generato da `models/thesis/pack_hypothesis2.py` dai run verificati con SHA-256. Nessun modello è "
        "riaddestrato. Protocollo: `models/lst_fusion/PROTOCOLLO_IPOTESI_2.md`, SHA-256 "
        + ", ".join(f"`{h[:16]}…`" for h in sorted(protocol_hashes))
        + ".",
        "",
        "## Run sorgenti",
        "",
        "| Chiave | Run | SHA-256 dell'elenco artefatti |",
        "|---|---|---|",
    ]
    lines += [
        f"| {k} | `{v['run']}` | `{v['listing_sha256'][:16]}…` |"
        for k, v in sources.items()
    ]
    for kind, heading in [("Figura", "Figure"), ("Tabella", "Tabelle")]:
        lines += ["", f"## {heading}", ""]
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
        f"Pack: {sum(i['kind'] == 'Figura' for i in pack.items)} figures, "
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
