"""Sensitivity of SUHI to the rural reference definition (inside the municipality only).

Variants (all from the original QGIS rasters, all clipped to the municipal
boundary; the exterior preparation margin is never used):

    V1 cropland            WorldCover 40
    V2 cropland_500m       WorldCover 40 and distance to built-up >= 500 m
    V3 adopted             V2 and DTM in [230, 270] m (the adopted reference)
    V4 nonurban_nonwater   any WorldCover class except 50 (built-up) and 80 (water)
    V5 nonurban_500m_230_270  V4 and distance to built-up >= 500 m and DTM in [230, 270] m
                           (intermediate: any non-urban surface in the urban elevation band)

Each variant is aggregated with the adopted rule on the native 30 m Landsat
pixels (>= 80% of the pixel inside the mask, valid pixels covering >= 80% of
the mask area) using both an area-weighted mean and an area-weighted median.
Mask fractions come from the 10 m rasters, so V3/mean is checked against the
official polygon-based reference.

Component A does not depend on the reference, so only B(t) and SUHI change.
For every variant: observed B and urban-polygon SUHII per scene, a
leave-one-block-out Ridge model of B (Sentinel-2 descriptors of that variant's
mask) and the recomposed SUHI error on the out-of-fold cells of component A.
Read-only on the database.

    models/.venv/bin/python -m models.ab.reference_sensitivity --project-dir "<Vault>/UHAI/Arezzo" \
        --a-dataset data/reports/suhi-a-dataset-20261110-run02 --a-model data/reports/suhi-a-model-20261110-run02 \
        --b-dataset data/reports/suhi-b-dataset-20261110-run02 --output data/reports/suhi-reference-sensitivity-NEW
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import shutil
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import connection, log, readonly, save_json, sha
from models.ab.spatial_common import (
    POLICY,
    Grid,
    average_to_grid,
    normalized_difference,
)
from models.ab.spatial_dataset import (
    INVENTORY_SQL,
    LANDSAT_SQL,
    composite,
    s2_cells,
    s2_footprint_check,
)
from models.ab import intensity_train as it

VARIANTS = [
    "cropland",
    "cropland_500m",
    "adopted",
    "nonurban_nonwater",
    "nonurban_500m_230_270",
]
STATISTICS = ["mean", "median"]
PIXEL_PURITY = 0.8
MASK_COVERAGE = 0.8
S2_SUPPORT = 0.8
SOURCE_KEYS = {
    "dtm": "aligned_v3",
    "landcover": "worldcover_arezzo_3003",
    "distance": "distance_to_builtup",
}


def variant_masks(land, dtm, distance, inside):
    """Boolean 10 m masks of the four reference variants (inside the municipality)."""
    has_land = land != 0
    crop = (land == 40) & has_land & inside
    far = np.isfinite(distance) & (distance >= 500)
    elevation_ok = np.isfinite(dtm) & (dtm >= 230) & (dtm <= 270)
    nonurban = has_land & inside & (land != 50) & (land != 80)
    return {
        "cropland": crop,
        "cropland_500m": crop & far,
        "adopted": crop & far & elevation_ok,
        "nonurban_nonwater": nonurban,
        "nonurban_500m_230_270": nonurban & far & elevation_ok,
    }


def weighted_median(values, weights):
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cumulative = np.cumsum(w)
    return float(v[np.searchsorted(cumulative, cumulative[-1] / 2)])


def reference_temperature(temperature, valid, fraction, mask_area, pixel_area):
    """Adopted aggregation rule applied to one variant on the native Landsat grid."""
    pure = fraction >= PIXEL_PURITY
    use = pure & valid
    coverage = float(fraction[use].sum() * pixel_area / mask_area)
    if coverage < MASK_COVERAGE:
        return None, None, coverage
    t, w = temperature[use], fraction[use]
    return float(np.sum(w * t) / np.sum(w)), weighted_median(t, w), coverage


def main(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")
    for directory, manifest in [
        (args.a_model, "manifest.json"),
        (args.b_dataset, "manifest.json"),
    ]:
        m = json.loads((directory / manifest).read_text())
        for name, digest in m["artifacts"].items():
            if sha(directory / name) != digest:
                raise ValueError(f"Hash mismatch: {directory / name}")
    a_report = json.loads((args.a_dataset / "extraction.json").read_text())
    static_dir = Path(a_report["static_dir"])
    static_info = json.loads((static_dir / "static_sources.json").read_text())
    grid = Grid.from_layer_metadata(
        static_info["grid"]["bounds"], static_info["grid"]["shape"]
    )
    cells = pd.read_parquet(static_dir / "cells.parquet")
    iy, ix = cells.iy.to_numpy(), cells.ix.to_numpy()
    b_scenes = pd.read_parquet(args.b_dataset / "scenes.parquet")
    b_scenes = b_scenes[b_scenes.municipal_median.notna()].reset_index(drop=True)

    import rasterio
    from rasterio.features import rasterize

    with connection() as conn:
        readonly(conn)
        sources = conn.execute(
            "SELECT metadata FROM uhai.territorial_layer "
            "WHERE code = 'AREZZO_RURAL_MASK_QGIS'"
        ).fetchone()[0]["verified_rule_sources"]
        boundary = json.loads(
            conn.execute(
                "SELECT ST_AsGeoJSON(f.geom) FROM uhai.territorial_feature f JOIN uhai.territorial_layer l "
                "ON l.pkid = f.fk_territorial_layer WHERE l.code = 'AREZZO_MUNICIPAL_BOUNDARY_QGIS'"
            ).fetchone()[0]
        )
        official_area = conn.execute(
            "SELECT sum(ST_Area(geom)) FROM uhai.suhi_rural_reference"
        ).fetchone()[0]
        paths = {}
        for key, fragment in SOURCE_KEYS.items():
            (rel,) = [r for r in sources if fragment in r]
            if sha(args.project_dir / rel) != sources[rel]:
                raise ValueError(f"Source hash changed: {rel}")
            paths[key] = args.project_dir / rel
        with rasterio.open(paths["landcover"]) as ds:
            land, transform10 = ds.read(1), ds.transform
        with rasterio.open(paths["dtm"]) as ds:
            dtm = ds.read(1).astype("float64")
            dtm[dtm == ds.nodata] = np.nan
        with rasterio.open(paths["distance"]) as ds:
            distance = ds.read(1).astype("float64")
        inside = rasterize(
            [boundary], out_shape=land.shape, transform=transform10
        ).astype(bool)
        masks = variant_masks(land, dtm, distance, inside)
        mask_area = {k: float(m.sum() * 100.0) for k, m in masks.items()}
        log(
            "Mask areas (km2): "
            + ", ".join(f"{k} {v / 1e6:.2f}" for k, v in mask_area.items())
        )

        # 100 m mask fractions for Sentinel-2 descriptors.
        fraction100 = {
            k: np.nan_to_num(
                average_to_grid(m.astype(float), transform10, 3003, grid)[0]
            )[iy, ix]
            for k, m in masks.items()
        }

        # Native-grid mask fractions and reference temperatures per Landsat scene.
        inventory = conn.execute(INVENTORY_SQL).fetchall()
        by_extraction = {e[0]: e for e in inventory}
        from rasterio.crs import CRS
        from rasterio.transform import from_origin
        from rasterio.warp import Resampling, reproject

        references = []
        for n, ex in enumerate(b_scenes.landsat_extraction_id):
            e = by_extraction[ex]
            srid, ox, oy, res = e[6], e[7], e[8], e[9]
            rows = conn.execute(LANDSAT_SQL, (ex,)).fetchall()
            r = np.array([x[0] for x in rows])
            c = np.array([x[1] for x in rows])
            t = np.array([x[2] for x in rows], float)
            u = np.array([x[3] for x in rows], float)
            good = (
                np.array([x[4] for x in rows], bool)
                & np.isfinite(t)
                & np.isfinite(u)
                & (u <= 3.0)
            )
            shape = (r.max() - r.min() + 1, c.max() - c.min() + 1)
            temperature = np.full(shape, np.nan)
            valid = np.zeros(shape, bool)
            temperature[r - r.min(), c - c.min()] = t
            valid[r - r.min(), c - c.min()] = good
            native = from_origin(ox + c.min() * res, oy - r.min() * res, res, res)
            record = dict(landsat_extraction_id=ex)
            for key, mask in masks.items():
                fraction = np.zeros(shape, dtype="float32")
                reproject(
                    mask.astype("float32"),
                    fraction,
                    src_transform=transform10,
                    src_crs=CRS.from_epsg(3003),
                    dst_transform=native,
                    dst_crs=CRS.from_epsg(srid),
                    resampling=Resampling.average,
                )
                mean, median, coverage = reference_temperature(
                    temperature, valid, fraction, mask_area[key], res * res
                )
                record.update(
                    {
                        f"{key}_mean": mean,
                        f"{key}_median": median,
                        f"{key}_coverage": coverage,
                    }
                )
            if n == 0:
                # Structural ceiling of the coverage rule: every pixel valid (no clouds).
                structural = {}
                for key, mask in masks.items():
                    fraction = np.zeros(shape, dtype="float32")
                    reproject(
                        mask.astype("float32"),
                        fraction,
                        src_transform=transform10,
                        src_crs=CRS.from_epsg(3003),
                        dst_transform=native,
                        dst_crs=CRS.from_epsg(srid),
                        resampling=Resampling.average,
                    )
                    structural[key] = float(
                        fraction[fraction >= PIXEL_PURITY].sum()
                        * res
                        * res
                        / mask_area[key]
                    )
                log(
                    "Structural max coverage: "
                    + ", ".join(f"{k} {v:.3f}" for k, v in structural.items())
                )
            references.append(record)
            log(f"Scene {n + 1}/{len(b_scenes)}: adopted mean {record['adopted_mean']}")

        # Sentinel-2 composites for variant-specific rural descriptors.
        landsat_times = dict(
            zip(
                b_scenes.landsat_extraction_id,
                pd.to_datetime(b_scenes.observed_at, utc=True),
            )
        )
        s2_by_acq = defaultdict(dict)
        for e in inventory:
            if e[4] == "SENTINEL_2":
                s2_by_acq[e[1]][int(e[9])] = e
        s2_acqs = sorted(
            ((acq, d[10][3]) for acq, d in s2_by_acq.items() if set(d) == {10, 20}),
            key=lambda a: (a[1], a[0]),
        )
        window = timedelta(days=POLICY["s2_window_days"])
        cache = {}
        for acq, t in s2_acqs:
            if any(abs(t - w) <= window for w in landsat_times.values()):
                s10, v10 = s2_cells(conn, s2_by_acq[acq][10], grid)
                s20, v20 = s2_cells(conn, s2_by_acq[acq][20], grid)
                cache[acq] = (np.minimum(s10, s20), np.concatenate([v10, v20]))
        footprint = s2_footprint_check(cache, iy, ix)
        descriptors = []
        for ex, when in landsat_times.items():
            bands, _, _ = composite(
                s2_acqs,
                cache,
                when.to_pydatetime(),
                POLICY["s2_window_days"],
                POLICY["s2_cell_support"],
            )
            if bands is None:
                descriptors.append(dict(landsat_extraction_id=ex))
                continue
            b03, b04, b08, b11, b12 = (b[iy, ix] for b in bands)
            ndvi, ndbi = normalized_difference(b08, b04), normalized_difference(
                b11, b08
            )
            ok = np.isfinite(ndvi) & np.isfinite(ndbi)
            record = dict(landsat_extraction_id=ex)
            for key, f in fraction100.items():
                w = f * ok
                if w.sum() >= S2_SUPPORT * f.sum():
                    record[f"{key}_ndvi"] = float(
                        np.sum(w * np.where(ok, ndvi, 0)) / w.sum()
                    )
                    record[f"{key}_ndbi"] = float(
                        np.sum(w * np.where(ok, ndbi, 0)) / w.sum()
                    )
            descriptors.append(record)

    scenes = b_scenes.merge(pd.DataFrame(references), on="landsat_extraction_id").merge(
        pd.DataFrame(descriptors), on="landsat_extraction_id"
    )
    scenes["observed_at"] = pd.to_datetime(scenes.observed_at, utc=True)
    anchor = scenes.observed_at.min().date()
    scenes["block"] = [
        (t.date() - anchor).days // it.BLOCK_DAYS for t in scenes.observed_at
    ]
    check = scenes[scenes.rural_temperature.notna() & scenes.adopted_mean.notna()]
    official_check = dict(
        scenes=len(check),
        max_abs_difference=float(
            (check.adopted_mean - check.rural_temperature).abs().max()
        ),
        mean_abs_difference=float(
            (check.adopted_mean - check.rural_temperature).abs().mean()
        ),
        adopted_mask_area_km2=mask_area["adopted"] / 1e6,
        official_area_km2=official_area / 1e6,
    )
    log(
        f"Adopted/mean vs official: max |diff| {official_check['max_abs_difference']:.3f} C"
    )

    # Urban-polygon mean LST per scene (component A labels, independent of the reference).
    urban_lst = {}
    for s in a_report["scenes"]:
        if s["status"] == "complete":
            d = pd.read_parquet(
                args.a_dataset / s["path"],
                columns=["landsat_temperature", "urban_eval"],
            )
            urban_lst[s["extraction_id"]] = float(
                d.landsat_temperature[d.urban_eval].mean()
            )
    scenes["urban_lst"] = scenes.landsat_extraction_id.map(urban_lst)

    a_oof = pd.read_parquet(args.a_model / "oof_predictions.parquet")
    summary = []
    per_scene = scenes[
        ["date", "municipal_median", "urban_lst", "rural_temperature"]
        + [f"{v}_coverage" for v in VARIANTS]
    ].copy()
    for variant in VARIANTS:
        for stat in STATISTICS:
            name = f"{variant}_{stat}"
            ref = scenes[name]
            b_obs = scenes.municipal_median - ref
            suhii = scenes.urban_lst - ref
            per_scene[f"B_{name}"] = b_obs
            per_scene[f"SUHII_urban_{name}"] = suhii
            frame = scenes.assign(
                target_b=b_obs,
                ndvi_rural=scenes.get(f"{variant}_ndvi"),
                ndbi_rural=scenes.get(f"{variant}_ndbi"),
            )
            frame = frame[
                np.isfinite(frame[["target_b"] + it.S2_FEATURES].to_numpy(float)).all(
                    axis=1
                )
            ]
            frame = frame.reset_index(drop=True)
            row = dict(
                variant=variant,
                statistic=stat,
                mask_area_km2=mask_area[variant] / 1e6,
                structural_max_coverage=structural[variant],
                scenes_with_reference=int(ref.notna().sum()),
                scenes_modelled=len(frame),
            )
            months = pd.to_datetime(scenes.date).dt.month
            for label, sel in [
                ("all", slice(None)),
                ("summer", months.isin([6, 7, 8])),
                ("spring", months.isin([3, 4, 5])),
            ]:
                row[f"B_mean_{label}"] = float(b_obs[sel].mean())
                row[f"SUHII_urban_mean_{label}"] = float(suhii[sel].mean())
            row["SUHII_urban_positive_share"] = float((suhii.dropna() > 0).mean())
            row["corr_B_ndvi_rural"] = (
                float(frame[["target_b", "ndvi_rural"]].corr().iloc[0, 1])
                if len(frame) > 2
                else None
            )
            if len(frame) >= 10:
                pred = {k: it.lobo_predictions(frame, k) for k in ["mean", "ridge_s2"]}
                for k, p in pred.items():
                    row[f"B_lobo_mae_{k}"] = float(np.abs(p - frame.target_b).mean())
                b_hat = dict(zip(frame.date, pred["ridge_s2"]))
                b_true = dict(zip(frame.date, frame.target_b))
                cells = a_oof[a_oof.date.isin(b_hat)]
                suhi_obs = cells.target_a + cells.date.map(b_true)
                suhi_hat = cells[f"pred_{it.A_MODEL}"] + cells.date.map(b_hat)
                err = (suhi_hat - suhi_obs).abs()
                row["SUHI_recomposed_mae"] = float(err.mean())
                row["SUHI_recomposed_date_mae"] = float(
                    err.groupby(cells.date).mean().mean()
                )
                row["SUHI_recomposed_urban_mae"] = float(
                    err[cells.urban_eval.to_numpy(bool)].mean()
                )
            summary.append(row)
            log(
                f"{name}: {row['scenes_with_reference']} scenes, summer urban SUHII {row['SUHII_urban_mean_summer']:.2f} C"
            )

    out.mkdir(parents=True)
    shutil.copy2(Path(__file__), out / Path(__file__).name)
    table = pd.DataFrame(summary)
    table.to_csv(out / "sensitivity.csv", index=False)
    per_scene.to_csv(out / "per_scene.csv", index=False)
    report = dict(
        variants=VARIANTS,
        statistics=STATISTICS,
        rules=dict(
            pixel_purity=PIXEL_PURITY,
            mask_coverage=MASK_COVERAGE,
            s2_support=S2_SUPPORT,
            scope="municipality only",
        ),
        official_check=official_check,
        s2_municipal_footprint=footprint,
        structural_max_coverage=structural,
        sources={
            str(paths[k]): sources[str(paths[k].relative_to(args.project_dir))]
            for k in paths
        },
        summary=it.json_safe(table.to_dict("records")),
        environment={
            p: importlib.metadata.version(p)
            for p in [
                "numpy",
                "pandas",
                "rasterio",
                "pyproj",
                "scikit-learn",
                "psycopg",
                "matplotlib",
            ]
        },
    )
    save_json(out / "report.json", it.json_safe(report))
    figure(out, per_scene)
    (out / "RISULTATI.md").write_text(card(table, official_check))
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
    log("Reference sensitivity complete")


def figure(out, per_scene):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t = pd.to_datetime(per_scene.date)
    colors = dict(
        cropland="#c58b2b",
        cropland_500m="#8a6d3b",
        adopted="#196e59",
        nonurban_nonwater="#4b6fa8",
        nonurban_500m_230_270="#9b4f96",
    )
    fig, ax = plt.subplots(1, 2, figsize=(14, 5), layout="constrained")
    for variant, color in colors.items():
        ax[0].plot(
            t, per_scene[f"B_{variant}_mean"], "o-", ms=3, color=color, label=variant
        )
        ax[1].plot(
            t,
            per_scene[f"SUHII_urban_{variant}_mean"],
            "o-",
            ms=3,
            color=color,
            label=variant,
        )
    for a, title, label in [
        (ax[0], "Scene intensity B by reference (mean)", "B (°C)"),
        (ax[1], "Urban-polygon SUHII by reference (mean)", "SUHII (°C)"),
    ]:
        a.axhline(0, color="k", lw=0.6)
        a.set(title=title, ylabel=label)
        a.legend(fontsize=8)
    fig.savefig(out / "reference_sensitivity.png", dpi=160)
    plt.close(fig)


def card(table, official):
    lines = [
        "# Sensibilità del riferimento rurale",
        "",
        f"Controllo: variante adottata (media) contro riferimento ufficiale su {official['scenes']} scene, "
        f"differenza massima {official['max_abs_difference']:.3f} °C, media {official['mean_abs_difference']:.3f} °C.",
        "",
        "| Variante | Statistica | Area km² | Copertura max | Scene | B medio estate | SUHII urbano estate | SUHII urbano primavera | "
        "Quota SUHII>0 | MAE B (LOBO) | MAE SUHI ricomposto per data |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    fmt = lambda v: (
        "—"
        if v is None or (isinstance(v, float) and not np.isfinite(v))
        else f"{v:.2f}"
    )
    for r in table.to_dict("records"):
        lines.append(
            f"| {r['variant']} | {r['statistic']} | {r['mask_area_km2']:.2f} | {r['structural_max_coverage']:.3f} | {r['scenes_with_reference']} | "
            f"{fmt(r['B_mean_summer'])} | {fmt(r['SUHII_urban_mean_summer'])} | "
            f"{fmt(r['SUHII_urban_mean_spring'])} | {fmt(r['SUHII_urban_positive_share'])} | "
            f"{fmt(r.get('B_lobo_mae_ridge_s2'))} | {fmt(r.get('SUHI_recomposed_date_mae'))} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--a-dataset", type=Path, required=True)
    parser.add_argument("--a-model", type=Path, required=True)
    parser.add_argument("--b-dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    main(parser.parse_args())
