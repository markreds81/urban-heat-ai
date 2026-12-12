#!/usr/bin/env python3
"""Import reviewed original Arezzo QGIS references, without reconstructing SUHI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from collections import Counter

VERSION = '1.0.0'
FILES = [
    (
        'AREZZO_RURAL_MASK_QGIS',
        'Rural reference mask from QGIS',
        'raster_mask',
        'data/worldcover/processed/worldcover_rural_elevation_filtered_arezzo.tif',
    ),
    (
        'AREZZO_MUNICIPAL_BOUNDARY_QGIS',
        'Municipal boundary from QGIS',
        'vector_polygon',
        'data/vector/confine_comunale/comune_arezzo.shp',
    ),
    (
        'AREZZO_URBAN_AREA_QGIS',
        'Urban study polygon from QGIS',
        'vector_polygon',
        'data/dtm/processed/arezzo_urban_area.gpkg',
    ),
    (
        'AREZZO_URBAN_ELEVATION_QGIS',
        'Urban elevation statistics from QGIS',
        'vector_polygon',
        'data/dtm/processed/arezzo_urban_elevation_stats.gpkg',
    ),
]


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


# GDAL data type names, as recorded by the original import (metadata source_dtype).
GDAL_TYPE_NAMES = {
    'uint8': 'Byte',
    'int16': 'Int16',
    'uint16': 'UInt16',
    'int32': 'Int32',
    'uint32': 'UInt32',
    'float32': 'Float32',
    'float64': 'Float64',
}
# Provenance only: excluded when comparing metadata with an existing version.
ENVIRONMENT_KEYS = ('gdal_version',)


def gdal_version_num(version):
    """'3.10.3' -> '3100300', the format of GDAL's VersionInfo()."""
    major, minor, rev = (int(part) for part in version.split('.')[:3])
    return str(major * 1000000 + minor * 10000 + rev * 100)


def epsg(crs):
    from pyproj import CRS

    return CRS.from_user_input(crs).to_epsg()


def multipolygon_wkb(geometry):
    """Little-endian 2D WKB of the geometry as a MultiPolygon (no repair)."""
    import shapely

    if geometry.geom_type == 'Polygon':
        geometry = shapely.MultiPolygon([geometry])
    if geometry.geom_type != 'MultiPolygon':
        raise ValueError(f'Unexpected geometry type {geometry.geom_type}')
    return bytes(shapely.to_wkb(geometry, byte_order=1, output_dimension=2))


def prepare(root):
    # rasterio and pyogrio ship their own GDAL; polygonization is GDALPolygonize.
    import numpy as np
    import pyogrio
    import rasterio
    from rasterio.features import shapes
    import shapely
    from shapely.geometry import shape

    project_hash = sha(root / 'Arezzo.qgz')
    layers = []
    for code, label, kind, relative in FILES:
        path = root / relative
        source_files = [path]
        if path.suffix == '.shp':
            source_files = sorted(path.parent.glob(path.stem + '.*'))
        hashes = {str(f.relative_to(root)): sha(f) for f in source_files if f.is_file()}
        fingerprint = (
            sha(path)
            if len(hashes) == 1
            else hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        )
        meta = dict(
            importer_version=VERSION,
            source_files=hashes,
            project_file='Arezzo.qgz',
            preserved_crs='EPSG:3003',
        )
        features = []
        if kind == 'raster_mask':
            with rasterio.open(path) as d:
                if epsg(d.crs) != 3003:
                    raise ValueError('Expected source EPSG:3003')
                a = d.read(1)
                nd = d.nodata
                transform = d.transform.to_gdal()
                width, height, dtype = d.width, d.height, d.dtypes[0]
            missing = ~np.isfinite(a) | (a == nd)
            if not np.isin(a[~missing], [0, 1]).all():
                raise ValueError('Mask must contain only 0/1/nodata')
            if (
                transform[1] != 10
                or transform[5] != -10
                or transform[2] != 0
                or transform[4] != 0
            ):
                raise ValueError('Unexpected native grid')
            meta.update(
                width=width,
                height=height,
                transform=list(transform),
                source_dtype=GDAL_TYPE_NAMES[dtype],
                source_nodata=nd,
                counts={
                    '0': int((a == 0).sum()),
                    '1': int((a == 1).sum()),
                    'nodata': int(missing.sum()),
                },
                representation='GDAL polygonization, four-connected, native grid, no simplification; 0/1/nodata preserved',
                criteria_verified_against_current_pixels=dict(
                    worldcover_class=40,
                    minimum_distance=500,
                    elevation_min=230,
                    elevation_max=270,
                ),
                criteria_status='Pixel-equivalent rule verified by audit; altitude rule inferred from values, not a recovered processing log',
                units={'distance': 'metres', 'elevation': 'metres'},
                worldcover_reference_year=2021,
            )
            verified_sources = {}
            checks = [
                ('landcover', 'data/worldcover/processed/worldcover_arezzo_3003.tif'),
                (
                    'distance',
                    'data/worldcover/processed/distance_to_builtup_arezzo.tif',
                ),
                ('elevation', 'data/dtm/processed/dtm_arezzo_aligned_v3.tif'),
            ]
            values = {}
            for role, rel in checks:
                with rasterio.open(root / rel) as cov:
                    if (cov.width, cov.height) != (width, height) or not np.allclose(
                        cov.transform.to_gdal(), transform, rtol=0, atol=1e-4
                    ):
                        raise ValueError('Covariate grid mismatch')
                    values[role] = cov.read(1)
                verified_sources[rel] = sha(root / rel)
            expected = (
                (values['landcover'] == 40)
                & (values['distance'] >= 500)
                & (values['elevation'] >= 230)
                & (values['elevation'] <= 270)
            )
            if not np.array_equal(a == 1, expected):
                raise ValueError(
                    'Original rural selection no longer matches reviewed rule'
                )
            meta['verified_rule_sources'] = verified_sources
            meta['gdal_version'] = gdal_version_num(rasterio.__gdal_version__)
            encoded = (
                a.astype('uint8', casting='unsafe', copy=True)
                if not missing.any()
                else np.where(missing, 255, a).astype('uint8')
            )
            polygons = shapes(
                encoded, connectivity=4, transform=rasterio.Affine.from_gdal(*transform)
            )
            for i, (geojson, value) in enumerate(polygons):
                v = int(value)
                geom = shape(geojson)
                if not shapely.is_valid(geom):
                    raise ValueError(
                        'Polygonization produced invalid geometry; no automatic repair permitted'
                    )
                features.append(
                    dict(
                        source_feature_id=str(i),
                        class_value=None if v == 255 else v,
                        is_nodata=v == 255,
                        properties={'source_pixel_count': round(geom.area / 100)},
                        wkb=multipolygon_wkb(geom),
                    )
                )
            observed = Counter()
            for f in features:
                observed['nodata' if f['is_nodata'] else str(f['class_value'])] += f[
                    'properties'
                ]['source_pixel_count']
            if dict(observed) != meta['counts']:
                raise ValueError('Polygonization pixel-count mismatch')
        else:
            source_layers = pyogrio.list_layers(path)
            if len(source_layers) != 1:
                raise ValueError('Expected one vector layer')
            info = pyogrio.read_info(path)
            if epsg(info['crs']) != 3003:
                raise ValueError('Expected native vector EPSG:3003')
            meta['source_layer'] = str(source_layers[0][0])
            meta['fields'] = [str(field) for field in info['fields']]
            if code == 'AREZZO_URBAN_ELEVATION_QGIS':
                meta['units'] = {
                    'elev_mean': 'metres',
                    'elev_median': 'metres',
                    'elev_min': 'metres',
                    'elev_max': 'metres',
                    'elev_count': 'pixel count',
                }
            _, fids, geometries, field_data = pyogrio.raw.read(path, return_fids=True)
            for index, (fid, wkb) in enumerate(zip(fids, geometries)):
                g = shapely.from_wkb(wkb)
                if not shapely.is_valid(g):
                    raise ValueError('Invalid source vector; no silent geometry repair')
                features.append(
                    dict(
                        source_feature_id=str(int(fid)),
                        class_value=None,
                        is_nodata=False,
                        properties={
                            field: python_value(column[index])
                            for field, column in zip(meta['fields'], field_data)
                        },
                        wkb=multipolygon_wkb(g),
                    )
                )
        # Detect changed inputs during processing.
        if any(sha(root / rel) != expected for rel, expected in hashes.items()):
            raise ValueError('Input changed during read')
        layers.append(
            dict(
                code=code,
                display_name=label,
                source_kind=kind,
                source_path=relative,
                source_sha256=fingerprint,
                project_sha256=project_hash,
                srid=3003,
                metadata=meta,
                features=features,
            )
        )
    return layers


def python_value(value):
    """Plain Python value of a vector attribute, as OGR's GetField returned it."""
    if value is None:
        return None
    return value.item() if hasattr(value, 'item') else value


def load(layers, repo):
    import psycopg
    from psycopg.types.json import Jsonb

    sys.path.insert(0, str(repo / 'importers'))
    from import_sentinel2 import load_env

    load_env(repo / '.env')
    result = []
    with psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv(
            'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
        ),
    ) as conn:
        conn.execute("SET LOCAL statement_timeout='120s'")
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext('uhai.qgis_reference_import'))"
        )
        for layer in layers:
            existing = conn.execute(
                'SELECT pkid,metadata - %s::text[] = %s::jsonb - %s::text[],project_sha256 FROM uhai.territorial_layer WHERE code=%s AND source_sha256=%s',
                (
                    list(ENVIRONMENT_KEYS),
                    Jsonb(layer['metadata']),
                    list(ENVIRONMENT_KEYS),
                    layer['code'],
                    layer['source_sha256'],
                ),
            ).fetchone()
            if existing:
                if not existing[1] or existing[2] != layer['project_sha256']:
                    raise ValueError('Existing version has different metadata/project')
                actual = conn.execute(
                    'SELECT count(*) FROM uhai.territorial_feature WHERE fk_territorial_layer=%s',
                    (existing[0],),
                ).fetchone()[0]
                if actual != len(layer['features']):
                    raise ValueError('Incomplete existing layer')
                stored = conn.execute(
                    "SELECT source_feature_id,class_value,is_nodata,properties,public.ST_AsBinary(geom,'NDR') FROM uhai.territorial_feature WHERE fk_territorial_layer=%s",
                    (existing[0],),
                ).fetchall()
                expected = {f['source_feature_id']: f for f in layer['features']}
                for identity, value, missing, props, wkb in stored:
                    original = expected[identity]
                    if (value, missing, props, bytes(wkb)) != (
                        original['class_value'],
                        original['is_nodata'],
                        original['properties'],
                        original['wkb'],
                    ):
                        raise ValueError('Stored feature differs from original')
                result.append(
                    dict(
                        code=layer['code'],
                        pkid=existing[0],
                        status='verified_skip',
                        features=actual,
                    )
                )
                continue
            pkid = conn.execute(
                '''INSERT INTO uhai.territorial_layer(code,display_name,source_kind,source_path,source_sha256,project_sha256,srid,metadata)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING pkid''',
                tuple(
                    layer[k]
                    for k in [
                        'code',
                        'display_name',
                        'source_kind',
                        'source_path',
                        'source_sha256',
                        'project_sha256',
                        'srid',
                    ]
                )
                + (Jsonb(layer['metadata']),),
            ).fetchone()[0]
            with conn.cursor() as cursor:
                cursor.executemany(
                    '''INSERT INTO uhai.territorial_feature(fk_territorial_layer,source_feature_id,class_value,is_nodata,properties,geom)
     VALUES(%s,%s,%s,%s,%s,public.ST_GeomFromWKB(%s,3003))''',
                    [
                        (
                            pkid,
                            f['source_feature_id'],
                            f['class_value'],
                            f['is_nodata'],
                            Jsonb(f['properties']),
                            f['wkb'],
                        )
                        for f in layer['features']
                    ],
                )
            result.append(
                dict(
                    code=layer['code'],
                    pkid=pkid,
                    status='imported',
                    features=len(layer['features']),
                )
            )
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-dir', type=Path, required=True)
    p.add_argument('--check-only', action='store_true')
    p.add_argument('--report', type=Path)
    args = p.parse_args()
    if args.report and args.report.exists():
        raise ValueError('Report exists')
    layers = prepare(args.project_dir)
    if args.check_only:
        result = [
            dict(
                code=l['code'],
                status='checked',
                features=len(l['features']),
                metadata=l['metadata'],
            )
            for l in layers
        ]
    else:
        result = load(layers, Path(__file__).resolve().parents[1])
    text = json.dumps(result, indent=2, allow_nan=False)
    print(text)
    if args.report:
        args.report.write_text(text + '\n')


if __name__ == '__main__':
    main()
