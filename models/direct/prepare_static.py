"""Persist compact 100 m static covariates from hash-verified original QGIS sources.

Builds the fixed 100 m EPSG:32632 grid of the municipality (cells whose centre
lies inside it) and the static covariates of the direct model, then registers
the grid as territorial layer AREZZO_STATIC_COVARIATES_100M (cell polygons in
the native EPSG:3003). The layer is registered once; --check-only recomputes
everything, writes the files and compares them with the registered layer
without writing to the database.

Run from the repository root:

    models/.venv/bin/python -m models.direct.prepare_static --project-dir "<Vault>/UHAI/Arezzo" \
        --output data/reports/suhi-static-<tag> [--check-only]
"""

import argparse
import importlib.metadata
import json
import math
from pathlib import Path

import numpy as np

from models.shared.common import (
    ROOT,
    connection,
    default,
    log,
    readonly,
    save_json,
    sha,
)
from models.direct.contract import CLASSES, STATIC, warp_mean

LAYER_CODE = 'AREZZO_STATIC_COVARIATES_100M'


def read_raster(path):
    """Band 1, GDAL geotransform and nodata of a raster."""
    import rasterio

    with rasterio.open(path) as d:
        return d.read(1), d.transform.to_gdal(), d.nodata


def cell_polygons(frame):
    """100 m cell squares (EPSG:32632 centres) transformed to EPSG:3003 MultiPolygon WKB."""
    from pyproj import Transformer
    import shapely

    to_native = Transformer.from_crs(32632, 3003, always_xy=True)
    wkbs = []
    for x, y in zip(frame['x'], frame['y']):
        ring = [
            (x - 50, y - 50),
            (x + 50, y - 50),
            (x + 50, y + 50),
            (x - 50, y + 50),
            (x - 50, y - 50),
        ]
        xs, ys = to_native.transform([p[0] for p in ring], [p[1] for p in ring])
        polygon = shapely.MultiPolygon([shapely.Polygon(list(zip(xs, ys)))])
        wkbs.append(bytes(shapely.to_wkb(polygon, byte_order=1, output_dimension=2)))
    return wkbs


def compare_with_registered(conn, frame, wkbs):
    """Differences between the recomputed grid and the registered layer (read-only)."""
    import shapely

    layer = conn.execute(
        'SELECT pkid FROM uhai.territorial_layer WHERE code=%s', (LAYER_CODE,)
    ).fetchone()
    if layer is None:
        return dict(registered=False)
    stored = {
        key: (props, bytes(wkb))
        for key, props, wkb in conn.execute(
            "SELECT source_feature_id, properties, ST_AsBinary(geom,'NDR') FROM uhai.territorial_feature "
            'WHERE fk_territorial_layer=%s',
            (layer[0],),
        )
    }
    value_columns = [c for c in frame.columns if c not in ('cell_row', 'cell_col')]
    max_diff = {c: 0.0 for c in value_columns}
    missing, max_vertex_shift = [], 0.0
    for record, wkb in zip(frame.to_dict('records'), wkbs):
        key = f'{int(record["cell_row"])}:{int(record["cell_col"])}'
        if key not in stored:
            missing.append(key)
            continue
        props, stored_wkb = stored[key]
        for c in value_columns:
            max_diff[c] = max(max_diff[c], abs(float(record[c]) - float(props[c])))
        a = shapely.get_coordinates(shapely.from_wkb(wkb))
        b = shapely.get_coordinates(shapely.from_wkb(stored_wkb))
        max_vertex_shift = max(
            max_vertex_shift,
            float(np.abs(a - b).max()) if a.shape == b.shape else math.inf,
        )
    keys = {f'{int(r)}:{int(c)}' for r, c in zip(frame.cell_row, frame.cell_col)}
    return dict(
        registered=True,
        layer_id=layer[0],
        recomputed_cells=len(frame),
        registered_cells=len(stored),
        missing_in_registered=missing,
        extra_in_registered=sorted(set(stored) - keys),
        max_abs_property_difference=max_diff,
        max_vertex_shift_m=max_vertex_shift,
    )


def main():
    import pandas as pd
    from pyogrio.raw import write
    import rasterio
    from psycopg.types.json import Jsonb
    from rasterio.features import rasterize
    from rasterio.transform import from_origin
    import shapely

    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument('--project-dir', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument(
        '--check-only',
        action='store_true',
        help='compare with the registered layer; no database writes',
    )
    args = p.parse_args()
    if args.output.exists():
        raise ValueError('Output exists')
    args.output.mkdir(parents=True)
    with connection() as conn:
        readonly(conn)
        masks = conn.execute(
            "SELECT source_sha256,project_sha256,metadata FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS'"
        ).fetchall()
        if len(masks) != 1:
            raise ValueError('Ambiguous rural source')
        source_hash, project_hash, meta = masks[0]
        raw = meta['verified_rule_sources']
        for rel, expected in raw.items():
            if sha(args.project_dir / rel) != expected:
                raise ValueError('Original static source hash changed: ' + rel)
        parts = conn.execute(
            'SELECT ST_AsBinary(ST_Transform(f.geom,32632)) FROM uhai.territorial_feature f JOIN uhai.territorial_layer l '
            "ON l.pkid=f.fk_territorial_layer WHERE l.code='AREZZO_MUNICIPAL_BOUNDARY_QGIS'"
        ).fetchall()
        if len(parts) != 1:
            raise ValueError('Ambiguous municipality')
        boundary = shapely.from_wkb(bytes(parts[0][0]))
        xmin, ymin, xmax, ymax = boundary.bounds
        xmin = math.floor(xmin / 100) * 100
        ymin = math.floor(ymin / 100) * 100
        xmax = math.ceil(xmax / 100) * 100
        ymax = math.ceil(ymax / 100) * 100
        bounds = [xmin, ymin, xmax, ymax]
        shape = [round((ymax - ymin) / 100), round((xmax - xmin) / 100)]
        # Cells whose centre lies inside the municipality (GDAL pixel-centre rasterization).
        inside = (
            rasterize(
                [(boundary, 1)],
                out_shape=shape,
                transform=from_origin(xmin, ymax, 100, 100),
                fill=0,
                dtype='uint8',
            )
            == 1
        )
        land_path = next(rel for rel in raw if 'worldcover_arezzo_3003' in rel)
        dtm_path = next(rel for rel in raw if 'aligned_v3' in rel)
        dist_path = next(rel for rel in raw if 'distance_to_builtup' in rel)
        land, transform, _ = read_raster(args.project_dir / land_path)
        lc_coverage = warp_mean(
            (land != 0).astype('float32'), transform, 3003, bounds, shape
        )
        fields = {}
        for cls in CLASSES:
            fields[f'landcover_{cls}'] = warp_mean(
                np.where(land == 0, -9999.0, (land == cls).astype(float)),
                transform,
                3003,
                bounds,
                shape,
                -9999.0,
            )
        for key, rel in [('elevation', dtm_path), ('builtup_distance', dist_path)]:
            a, a_transform, nd = read_raster(args.project_dir / rel)
            valid = np.isfinite(a) & (land != 0)
            if nd is not None:
                valid &= a != nd
            fields[key] = warp_mean(
                np.where(valid, a, -9999.0), a_transform, 3003, bounds, shape, -9999.0
            )
            if key == 'elevation':
                dem_coverage = warp_mean(
                    valid.astype('float32'), a_transform, 3003, bounds, shape
                )
        keep = inside & (lc_coverage >= 0.8) & (dem_coverage >= 0.8)
        for a in fields.values():
            keep &= np.isfinite(a) & (a != -9999.0)
        iy, ix = np.where(keep)
        frame = pd.DataFrame({k: v[keep].astype(float) for k, v in fields.items()})
        frame['cell_row'] = np.rint((ymax - (iy + 0.5) * 100) / 100 - 0.5).astype(int)
        frame['cell_col'] = np.rint((xmin + (ix + 0.5) * 100) / 100 - 0.5).astype(int)
        frame['x'] = xmin + (ix + 0.5) * 100
        frame['y'] = ymax - (iy + 0.5) * 100
        frame['landcover_coverage'] = lc_coverage[keep]
        frame['elevation_coverage'] = dem_coverage[keep]
        frame.to_parquet(
            args.output / 'static.parquet', index=False, compression='zstd'
        )
        info = dict(
            bounds=bounds,
            shape=shape,
            features=STATIC,
            source_rasters=raw,
            mask_sha256=source_hash,
            project_sha256=project_hash,
            method='GDAL area-average to common 100 m EPSG:32632 grid; municipal-centre selection; >=80% landcover and elevation support; categorical fractions, no invented missing values',
            gdal_version=rasterio.__gdal_version__,
            environment={
                p: importlib.metadata.version(p)
                for p in [
                    'numpy',
                    'pandas',
                    'psycopg',
                    'pyarrow',
                    'rasterio',
                    'pyproj',
                    'shapely',
                    'pyogrio',
                ]
            },
            units={'elevation': 'metres', 'builtup_distance': 'metres'},
        )
        save_json(args.output / 'static_sources.json', info)
        for rel, expected in raw.items():
            if sha(args.project_dir / rel) != expected:
                raise ValueError('Static source changed during processing')
    # Compact derived vector grid in the native EPSG:3003; no observation copy.
    wkbs = cell_polygons(frame)
    records = [
        json.loads(json.dumps(record, default=default))
        for record in frame.to_dict('records')
    ]
    path = args.output / 'static.gpkg'
    write(
        path,
        geometry=np.array(wkbs, dtype=object),
        field_data=[np.array([json.dumps(r) for r in records], dtype=object)],
        fields=['attributes'],
        layer='suhi_static_100m',
        driver='GPKG',
        crs='EPSG:3003',
        geometry_type='MultiPolygon',
    )
    file_hash = sha(path)
    info['static_rows'] = len(frame)
    info['file_sha256'] = file_hash
    if args.check_only:
        with connection() as conn:
            readonly(conn)
            comparison = compare_with_registered(conn, frame, wkbs)
        save_json(args.output / 'comparison.json', comparison)
        save_json(args.output / 'manifest.json', info)
        log(json.dumps(comparison, indent=2, default=default))
        return
    with connection() as conn:
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext('uhai.suhi_static_import'))"
        )
        if conn.execute(
            'SELECT 1 FROM uhai.territorial_layer WHERE code=%s', (LAYER_CODE,)
        ).fetchone():
            raise ValueError(
                'Static grid already registered; select existing version instead of overwriting'
            )
        pk = conn.execute(
            '''INSERT INTO uhai.territorial_layer(code,display_name,source_kind,source_path,source_sha256,project_sha256,srid,metadata)
   VALUES(%s,'Derived static SUHI covariates, 100 m','vector_polygon',%s,%s,%s,3003,%s) RETURNING pkid''',
            (
                LAYER_CODE,
                str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                file_hash,
                project_hash,
                Jsonb(info),
            ),
        ).fetchone()[0]
        with conn.cursor() as cursor:
            cursor.executemany(
                '''INSERT INTO uhai.territorial_feature(fk_territorial_layer,source_feature_id,properties,geom)
   VALUES(%s,%s,%s,ST_GeomFromWKB(%s,3003))''',
                [
                    (pk, f'{int(r["cell_row"])}:{int(r["cell_col"])}', Jsonb(r), wkb)
                    for r, wkb in zip(records, wkbs)
                ],
            )
    info['layer_id'] = pk
    save_json(args.output / 'manifest.json', info)
    log(f'Static grid imported: {len(frame)} cells, layer {pk}')


if __name__ == '__main__':
    main()
