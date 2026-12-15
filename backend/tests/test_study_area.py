"""Study area outline from the QGIS municipal boundary layer, on synthetic data only."""
import os
import unittest

import psycopg
from fastapi.testclient import TestClient

from app.main import create_app
from .helpers import ADMIN_OPTIONS, DisposableDatabase

LAYER = """INSERT INTO uhai.territorial_layer
    (code, display_name, source_kind, source_path, source_sha256, project_sha256, srid, metadata)
    VALUES ('AREZZO_MUNICIPAL_BOUNDARY_QGIS', 'Municipal boundary from QGIS', 'vector_polygon',
            'data/vector/confine_comunale/comune_arezzo.shp', %s, repeat('b', 64), 3003, '{}')
    RETURNING pkid"""
FEATURE = """INSERT INTO uhai.territorial_feature (fk_territorial_layer, source_feature_id, properties, geom)
    VALUES (%s, '0', '{"nome": "AREZZO", "codcom": "051002", "codcatasto": "A390"}',
            ST_Multi(ST_Transform(ST_MakeEnvelope(11.8, 43.4, 11.9, 43.5, 4326), 3003)))"""


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'requires local PostgreSQL')
class StudyAreaTests(unittest.TestCase):
    def test_boundary_is_reprojected_with_provenance(self):
        with DisposableDatabase() as db:
            with psycopg.connect(dbname=db.name, **ADMIN_OPTIONS) as conn:
                layer = conn.execute(LAYER, ('a' * 64,)).fetchone()[0]
                conn.execute(FEATURE, (layer,))
            with TestClient(create_app(db.settings())) as client:
                response = client.get('/api/v1/study-area')
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual(len(body['features']), 1)
            feature = body['features'][0]
            self.assertEqual(feature['properties'], {'display_name': 'AREZZO', 'municipality_code': '051002'})
            self.assertEqual(feature['geometry']['type'], 'MultiPolygon')
            lons = [p[0] for p in feature['geometry']['coordinates'][0][0]]
            lats = [p[1] for p in feature['geometry']['coordinates'][0][0]]
            self.assertAlmostEqual(min(lons), 11.8, places=3)
            self.assertAlmostEqual(max(lats), 43.5, places=3)
            self.assertEqual(body['metadata'], {
                'source_layer': 'AREZZO_MUNICIPAL_BOUNDARY_QGIS', 'source_sha256': 'a' * 64,
                'source_crs': 'EPSG:3003', 'output_crs': 'EPSG:4326', 'simplification_metres': 20})

    def test_missing_layer_is_503_and_meteo_unaffected(self):
        with DisposableDatabase() as db:
            with TestClient(create_app(db.settings())) as client:
                self.assertEqual(client.get('/api/v1/study-area').status_code, 503)
                self.assertEqual(client.get('/api/v1/meteo/variables').status_code, 200)
