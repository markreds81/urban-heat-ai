#!/usr/bin/env python3
"""Compare a rebuilt UHAI database with the contents described in README.md ("Contenuto attuale").

Read-only. Every count comes from the database the thesis was computed on; a
difference means that an import is incomplete or that different files were used.
Connection: the PG* variables (or UHAI_DB_PORT / UHAI_DB_PASSWORD), as for the importers.
"""
from __future__ import annotations

import os
import sys

import psycopg

CHECKS = [
    ('meteorological observations', 'SELECT count(*) FROM uhai.meteo_observation', 17302567),
    ('meteorological stations', 'SELECT count(*) FROM uhai.meteo_station', 280),
    ('meteorological deliveries (files)', 'SELECT count(*) FROM uhai.meteo_delivery', 14),
    *[
        (f'observations of network {network}',
         f"""SELECT count(*) FROM uhai.meteo_observation o JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
             JOIN uhai.meteo_network n ON n.pkid = s.fk_meteo_network WHERE n.code = '{network}'""", expected)
        for network, expected in [('SIR', 10780529), ('STA', 4243552), ('ITIS', 1280466), ('AQ', 998020)]
    ],
    *[
        (f'{mission}: {label}',
         f"""SELECT {expression} FROM uhai.satellite_extraction e
             JOIN uhai.satellite_acquisition a ON a.pkid = e.fk_satellite_acquisition
             JOIN uhai.satellite_platform p ON p.pkid = a.fk_satellite_platform
             WHERE p.mission = '{mission}' AND e.import_status = 'completed'""", expected)
        for mission, label, expression, expected in [
            ('LANDSAT', 'scenes', 'count(DISTINCT a.pkid)', 96),
            ('LANDSAT', 'observations', 'coalesce(sum(e.imported_rows), 0)', 41046240),
            ('SENTINEL_3', 'granules', 'count(DISTINCT a.pkid)', 1305),
            ('SENTINEL_3', 'observations', 'coalesce(sum(e.imported_rows), 0)', 453343),
            ('SENTINEL_2', 'acquisitions', 'count(DISTINCT a.pkid)', 224),
            ('SENTINEL_2', 'extractions (10 and 20 m)', 'count(*)', 448),
            ('SENTINEL_2', 'observations', 'coalesce(sum(e.imported_rows), 0)', 1077305600),
        ]
    ],
    *[
        (f'territorial layer {code}',
         f"""SELECT count(*) FROM uhai.territorial_feature f JOIN uhai.territorial_layer l
             ON l.pkid = f.fk_territorial_layer WHERE l.code = '{code}'""", expected)
        for code, expected in [('AREZZO_MUNICIPAL_BOUNDARY_QGIS', 1), ('AREZZO_RURAL_MASK_QGIS', 303),
                               ('AREZZO_URBAN_AREA_QGIS', 1), ('AREZZO_URBAN_ELEVATION_QGIS', 1),
                               ('AREZZO_STATIC_COVARIATES_100M', 38479)]
    ],
    # Area in EPSG:3003 metres, the native CRS of the QGIS layers: 2.77 km² in the thesis.
    ('rural reference area (m², rounded)', 'SELECT round(sum(ST_Area(geom))) FROM uhai.suhi_rural_reference', 2766495),
]


def main() -> int:
    with psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
        connect_timeout=10,
    ) as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        failures = 0
        for label, sql, expected in CHECKS:
            value = conn.execute(sql).fetchone()[0]
            ok = value is not None and int(value) == expected
            failures += not ok
            print(f'{"ok  " if ok else "FAIL"}  {label}: {value} (expected {expected})')
    if failures:
        print(f'{failures} checks failed', file=sys.stderr)
        return 1
    print('database matches the reference contents')
    return 0


if __name__ == '__main__':
    sys.exit(main())
