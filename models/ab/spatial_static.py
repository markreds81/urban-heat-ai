"""Build static terrain, land-cover and context covariates for component A.

Reads the hash-verified original QGIS rasters (DTM 10 m, WorldCover 2021 10 m,
distance to built-up, all EPSG:3003) and area-averages them onto the fixed
100 m EPSG:32632 grid of AREZZO_STATIC_COVARIATES_100M. Nothing is written to
the database; outputs go to a new directory with SHA-256 hashes.

    models/.venv/bin/python -m models.ab.spatial_static \
        --project-dir "<Vault>/UHAI/Arezzo" --output data/reports/suhi-a-static-<tag>
"""

from __future__ import annotations

import argparse
import importlib.metadata
from pathlib import Path

import numpy as np
import pandas as pd

from models.shared.common import connection, log, readonly, save_json, sha
from models.ab.spatial_common import (
    ABSENT_LANDCOVER_CLASSES,
    CONTEXT_WINDOWS,
    GRID_SRID,
    ISPRA_BUILDING_CODES,
    ISPRA_CONSUMED_CODES,
    ISPRA_NODATA,
    ISPRA_PAVED_CODES,
    LANDCOVER_CLASSES,
    POLICY,
    Grid,
    average_to_grid,
    class_shares_to_grid,
    focal_mean,
    rotate_to_true_north,
    terrain_normals,
    true_north_grid_azimuth,
)

SOURCE_KEYS = {
    "dtm": "aligned_v3",
    "landcover": "worldcover_arezzo_3003",
    "distance": "distance_to_builtup",
}
URBAN_SQL = """
WITH u AS (
    SELECT ST_UnaryUnion(ST_Collect(f.geom)) AS geom
    FROM uhai.territorial_feature f
    JOIN uhai.territorial_layer l ON l.pkid = f.fk_territorial_layer
    WHERE l.code = 'AREZZO_URBAN_AREA_QGIS'
)
SELECT (f.properties->>'cell_row')::int, (f.properties->>'cell_col')::int,
       ST_Covers(u.geom, ST_Transform(ST_SetSRID(ST_MakePoint((f.properties->>'x')::float8,
                                                              (f.properties->>'y')::float8), 32632), 3003))
FROM uhai.territorial_feature f CROSS JOIN u
WHERE f.fk_territorial_layer = %s
"""


def read_raster(path: Path):
    import rasterio

    with rasterio.open(path) as ds:
        if ds.crs.to_epsg() != 3003:
            raise ValueError(f"Unexpected CRS for {path.name}: {ds.crs}")
        return ds.read(1).astype("float64"), ds.transform, ds.nodata, ds.res


def main(args) -> None:
    out: Path = args.output
    if out.exists():
        raise ValueError("Output directory must be new")

    with connection() as conn:
        readonly(conn)
        mask = conn.execute(
            "SELECT metadata FROM uhai.territorial_layer WHERE code = 'AREZZO_RURAL_MASK_QGIS'"
        ).fetchall()
        static = conn.execute(
            "SELECT pkid, metadata FROM uhai.territorial_layer "
            "WHERE code = 'AREZZO_STATIC_COVARIATES_100M'"
        ).fetchall()
        if len(mask) != 1 or len(static) != 1:
            raise ValueError(
                "Expected exactly one rural mask and one static grid layer"
            )
        sources = mask[0][0]["verified_rule_sources"]
        layer_id, layer_meta = static[0]
        grid = Grid.from_layer_metadata(layer_meta["bounds"], layer_meta["shape"])
        registered = pd.DataFrame(
            [
                r[0]
                for r in conn.execute(
                    "SELECT properties FROM uhai.territorial_feature WHERE fk_territorial_layer = %s",
                    (layer_id,),
                ).fetchall()
            ]
        )
        urban = conn.execute(URBAN_SQL, (layer_id,)).fetchall()

    paths = {}
    for key, fragment in SOURCE_KEYS.items():
        matches = [rel for rel in sources if fragment in rel]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous source for {key}")
        paths[key] = matches[0]
        if sha(args.project_dir / matches[0]) != sources[matches[0]]:
            raise ValueError(f"Source hash changed: {matches[0]}")

    log("Reading original rasters")
    land, land_transform, _, _ = read_raster(args.project_dir / paths["landcover"])
    dtm, dtm_transform, dtm_nodata, dtm_res = read_raster(
        args.project_dir / paths["dtm"]
    )
    distance, distance_transform, _, _ = read_raster(
        args.project_dir / paths["distance"]
    )
    if not (
        land.shape == dtm.shape == distance.shape
        and land_transform == dtm_transform == distance_transform
    ):
        raise ValueError("Static rasters are not on the same 10 m grid")
    has_land = land != 0  # WorldCover 0 = no data
    dtm_valid = np.isfinite(dtm) & has_land
    if dtm_nodata is not None:
        dtm_valid &= dtm != dtm_nodata
    dtm = np.where(dtm_valid, dtm, np.nan)

    fields = {}
    _, land_coverage = average_to_grid(
        np.where(has_land, 1.0, np.nan), land_transform, 3003, grid
    )
    for cls in LANDCOVER_CLASSES + ABSENT_LANDCOVER_CLASSES:
        fields[f"landcover_{cls}"], _ = average_to_grid(
            np.where(has_land, (land == cls).astype(float), np.nan),
            land_transform,
            3003,
            grid,
        )
    fields["elevation"], dtm_coverage = average_to_grid(dtm, dtm_transform, 3003, grid)
    fields["builtup_distance"], _ = average_to_grid(
        np.where(has_land & np.isfinite(distance), distance, np.nan),
        distance_transform,
        3003,
        grid,
    )

    log("Terrain normals")
    centre_x, centre_y = (grid.xmin + grid.xmax) / 2, (grid.ymin + grid.ymax) / 2
    from pyproj import Transformer

    lon, lat = Transformer.from_crs(GRID_SRID, 4326, always_xy=True).transform(
        centre_x, centre_y
    )
    theta = true_north_grid_azimuth(3003, lon, lat)
    east_g, north_g, up = terrain_normals(dtm, float(dtm_res[0]))
    east, north = rotate_to_true_north(east_g, north_g, theta)
    slope = np.degrees(np.arccos(np.clip(up, -1, 1)))
    fields["eastness"], _ = average_to_grid(east, dtm_transform, 3003, grid)
    fields["northness"], _ = average_to_grid(north, dtm_transform, 3003, grid)
    fields["normal_up"], _ = average_to_grid(up, dtm_transform, 3003, grid)
    fields["slope"], _ = average_to_grid(slope, dtm_transform, 3003, grid)

    log("Land-cover context")
    min_fraction = POLICY["context_min_fraction"]
    for width, size in CONTEXT_WINDOWS.items():
        fields[f"builtup_ctx{width}"] = focal_mean(
            fields["landcover_50"], size, min_fraction
        )
        fields[f"tree_ctx{width}"] = focal_mean(
            fields["landcover_10"], size, min_fraction
        )
    fields["water_ctx900"] = focal_mean(
        fields["landcover_80"], CONTEXT_WINDOWS[900], min_fraction
    )
    fields["land_coverage"] = land_coverage
    fields["dtm_coverage"] = dtm_coverage

    ispra_info = None
    if args.ispra:
        log("ISPRA soil consumption")
        shares, ispra_coverage, ispra_epsg = class_shares_to_grid(
            args.ispra,
            grid,
            {
                "consumed_soil": ISPRA_CONSUMED_CODES,
                "buildings_share": ISPRA_BUILDING_CODES,
                "paved_share": ISPRA_PAVED_CODES,
            },
            ISPRA_NODATA,
        )
        # Cells with too little valid ISPRA support get no value (no imputation).
        for key, share in shares.items():
            fields[key] = np.where(
                ispra_coverage >= POLICY["static_support"], share, np.nan
            )
        for width, size in CONTEXT_WINDOWS.items():
            for key in ["consumed_soil", "buildings_share"]:
                fields[f"{key}_ctx{width}"] = focal_mean(
                    fields[key], size, min_fraction
                )
        fields["ispra_coverage"] = ispra_coverage
        ispra_info = dict(
            path=str(args.ispra),
            sha256=sha(args.ispra),
            epsg=ispra_epsg,
            product="ISPRA Carta nazionale del consumo di suolo, edition 2025, reference year 2025 (v8)",
            licence="CC BY 4.0 IT",
            legend="Legenda_QGIS_2025_v8.qml",
            nodata=ISPRA_NODATA,
            classes=dict(
                consumed_soil=ISPRA_CONSUMED_CODES,
                buildings_share=ISPRA_BUILDING_CODES,
                paved_share=ISPRA_PAVED_CODES,
            ),
            method="Share of valid 10 m pixels per 100 m cell (area average after explicit reprojection)",
        )

    heights_info = None
    if args.dsm_dir:
        if not args.ispra:
            raise ValueError(
                "--dsm-dir needs --ispra (building pixels come from ISPRA class 111)"
            )
        from models.ab.heights import height_covariates

        tiles = [
            line.strip()[4:]
            for line in args.dsm_tiles.read_text().splitlines()
            if line.startswith("DSM_")
        ]
        available = [c for c in tiles if (args.dsm_dir / f"DSM_{c}.zip").is_file()]
        log(f"DSM 2021 heights from {len(available)} of {len(tiles)} listed tiles")
        height_fields, height_files = height_covariates(
            args.dsm_dir,
            available,
            grid,
            args.project_dir / paths["dtm"],
            args.project_dir / paths["landcover"],
            args.ispra,
            ISPRA_BUILDING_CODES,
            log=log,
        )
        fields.update(height_fields)
        for width, size in CONTEXT_WINDOWS.items():
            for key in ["building_volume", "tree_volume"]:
                fields[f"{key}_ctx{width}"] = focal_mean(
                    fields[key], size, min_fraction
                )
        heights_info = dict(
            product="Regione Toscana - DSM 2021 (da autocorrelazione di immagini), 1 m, licenza CC BY 4.0",
            citation="Fonte dei dati: Regione Toscana - DSM 2021",
            epsg=6707,
            tiles_listed=len(tiles),
            tiles_used=len(available),
            missing=sorted(set(tiles) - set(available)),
            files=height_files,
            method=(
                "height = DSM - DTM 10 m (bilinear to 1 m); buildings = ISPRA 111, trees = WorldCover 10 "
                "(nearest); volumes = sum of positive heights per m2 of cell; >= 80% valid DSM pixels"
            ),
        )

    # Municipal cells: the registered static layer (centre inside the municipality).
    iy = np.rint((grid.ymax - registered.y.to_numpy()) / 100 - 0.5).astype(int)
    ix = np.rint((registered.x.to_numpy() - grid.xmin) / 100 - 0.5).astype(int)
    cells = pd.DataFrame(
        {
            "cell_row": grid.cell_row(iy),
            "cell_col": grid.cell_col(ix),
            "iy": iy,
            "ix": ix,
            "x": registered.x.to_numpy(),
            "y": registered.y.to_numpy(),
        }
    )
    if not (
        (cells.cell_row == registered.cell_row).all()
        and (cells.cell_col == registered.cell_col).all()
    ):
        raise ValueError("Grid indexing disagrees with the registered static layer")
    urban_lookup = {(r, c): bool(flag) for r, c, flag in urban}
    cells["urban_eval"] = [
        urban_lookup[(r, c)] for r, c in zip(cells.cell_row, cells.cell_col)
    ]
    keep = (land_coverage[iy, ix] >= POLICY["static_support"]) & (
        dtm_coverage[iy, ix] >= POLICY["static_support"]
    )
    cells = cells[keep].reset_index(drop=True)

    # Consistency with the GDAL-based registered layer (same sources, different library versions).
    comparison = {}
    merged = cells.merge(
        registered, on=["cell_row", "cell_col"], suffixes=("", "_registered")
    )
    for key in ["elevation", "builtup_distance"] + [
        f"landcover_{c}" for c in LANDCOVER_CLASSES
    ]:
        ours = fields[key][merged.iy, merged.ix]
        comparison[key] = float(np.nanmax(np.abs(ours - merged[key].to_numpy())))
    absent = {
        f"landcover_{c}": float(np.nanmax(fields[f"landcover_{c}"][cells.iy, cells.ix]))
        for c in ABSENT_LANDCOVER_CLASSES
    }

    out.mkdir(parents=True)
    np.savez_compressed(
        out / "static_grid.npz", **{k: v.astype("float32") for k, v in fields.items()}
    )
    cells.to_parquet(out / "cells.parquet", index=False, compression="zstd")
    info = dict(
        version=POLICY["version"],
        grid=dict(
            bounds=[grid.xmin, grid.ymin, grid.xmax, grid.ymax],
            shape=list(grid.shape),
            srid=GRID_SRID,
        ),
        static_layer_id=layer_id,
        sources={paths[k]: sources[paths[k]] for k in paths},
        project_dir=str(args.project_dir),
        cells=len(cells),
        cells_registered=len(registered),
        urban_cells=int(cells.urban_eval.sum()),
        true_north_grid_azimuth_3003=theta,
        grid_centre_lonlat=[lon, lat],
        max_abs_difference_vs_registered=comparison,
        absent_class_max_fraction=absent,
        units=dict(elevation="m", builtup_distance="m", slope="degrees"),
        ispra=ispra_info,
        heights=heights_info,
        environment={
            p: importlib.metadata.version(p)
            for p in ["numpy", "rasterio", "pyproj", "pandas"]
        },
    )
    save_json(out / "static_sources.json", info)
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
        f"Static covariates: {len(cells)} municipal cells, true-north azimuth {theta:.3f} deg"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--ispra",
        type=Path,
        help="Optional ISPRA SC_<year>_RDN_v8.tif soil-consumption raster",
    )
    parser.add_argument(
        "--dsm-dir",
        type=Path,
        help="Optional folder with the DSM 2021 tiles and their index",
    )
    parser.add_argument(
        "--dsm-tiles",
        type=Path,
        default=Path("data/reports/dsm2021-fogli-arezzo.txt"),
        help="List of DSM_<elemento> tiles to use",
    )
    main(parser.parse_args())
