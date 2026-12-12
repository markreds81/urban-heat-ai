#!/usr/bin/env python3
"""Read-only pixel-exact verification of the imported QGIS rural mask."""
import argparse
import json
import os
from pathlib import Path
import sys


def verify(project_dir):
    import numpy as np
    import psycopg
    import rasterio
    from rasterio.features import rasterize
    import shapely

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from import_sentinel2 import load_env
    from import_qgis_reference import sha

    load_env(Path(__file__).resolve().parents[1] / '.env')
    with psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv(
            'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
        ),
    ) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        source = (
            project_dir
            / 'data/worldcover/processed/worldcover_rural_elevation_filtered_arezzo.tif'
        )
        version = conn.execute(
            "SELECT pkid FROM uhai.territorial_layer WHERE code='AREZZO_RURAL_MASK_QGIS' AND source_sha256=%s",
            (sha(source),),
        ).fetchone()
        if version is None:
            raise ValueError('No matching source version in database')
        rows = conn.execute(
            'SELECT class_value,is_nodata,public.ST_AsBinary(geom) FROM uhai.territorial_feature WHERE fk_territorial_layer=%s',
            (version[0],),
        ).fetchall()
        with rasterio.open(source) as raster:
            array = raster.read(1)
            nd = raster.nodata
            transform, shape = raster.transform, (raster.height, raster.width)
        expected = np.where(array == nd, 255, array).astype('uint8')
        # Burn every stored polygon (pixel-centre rule, GDAL rasterization);
        # 254 marks cells that no polygon covers.
        actual = rasterize(
            [
                (shapely.from_wkb(bytes(wkb)), 255 if missing else value)
                for value, missing, wkb in rows
            ],
            out_shape=shape,
            transform=transform,
            fill=254,
            dtype='uint8',
        )
        mismatch = int((expected != actual).sum())
        if mismatch:
            raise ValueError(f'{mismatch} cells differ from original')
        return dict(
            status='verified',
            pixels=int(array.size),
            mismatches=mismatch,
            rural_cells=int((actual == 1).sum()),
            excluded_cells=int((actual == 0).sum()),
            nodata_cells=int((actual == 255).sum()),
        )


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-dir', type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(verify(a.project_dir), indent=2))
