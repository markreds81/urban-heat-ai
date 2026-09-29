"""Municipal multipart grouping and reprojection, on synthetic data only."""
import os
import unittest
import psycopg
from fastapi.testclient import TestClient
from app.main import create_app
from .helpers import ADMIN_OPTIONS, DisposableDatabase


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'requires local PostgreSQL')
class MunicipalityTests(unittest.TestCase):
    def test_parts_are_grouped_attributes_preserved_and_reprojected(self):
        with DisposableDatabase() as db:
            with psycopg.connect(dbname=db.name, **ADMIN_OPTIONS) as conn:
                conn.execute("""CREATE TABLE uhai.comu_geom (
                    codcom text, nome text, codcatasto text, codprov text, sigla_prov text,
                    distr_asl text, asl text, geom geometry(MultiPolygon,3003))""")
                for x in [11.8, 11.9]:
                    conn.execute("""INSERT INTO uhai.comu_geom VALUES
                        ('051002','AREZZO','A390','051','AR','ARETINA','TOSCANA SUD-EST',
                         ST_Multi(ST_Transform(ST_MakeEnvelope(%s,43.4,%s,43.5,4326),3003)))""", (x,x+0.02))
            with TestClient(create_app(db.settings())) as client:
                response = client.get('/api/v1/municipalities')
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(len(body['features']), 1)
                feature = body['features'][0]
                self.assertEqual(feature['id'], '051002')
                self.assertEqual(feature['properties']['source_part_count'], 2)
                self.assertEqual(feature['properties']['health_district'], 'ARETINA')
                self.assertEqual(feature['geometry']['type'], 'MultiPolygon')
                self.assertEqual(len(feature['geometry']['coordinates']), 2)
                lon, lat = feature['geometry']['coordinates'][0][0][0]
                self.assertAlmostEqual(lon, 11.8, places=4)
                self.assertAlmostEqual(lat, 43.4, places=4)
                self.assertEqual(body['metadata']['source_crs'], 'EPSG:3003')
            with psycopg.connect(dbname=db.name, **ADMIN_OPTIONS) as conn:
                self.assertEqual(conn.execute('SELECT count(*), min(ST_SRID(geom)) FROM uhai.comu_geom').fetchone(), (2,3003))
                conn.execute('TRUNCATE uhai.comu_geom')
            with TestClient(create_app(db.settings())) as client:
                self.assertEqual(client.get('/api/v1/municipalities').json()['features'], [])

    def test_missing_optional_table_does_not_break_meteo(self):
        with DisposableDatabase() as db:
            with TestClient(create_app(db.settings())) as client:
                self.assertEqual(client.get('/api/v1/municipalities').status_code, 503)
                self.assertEqual(client.get('/api/v1/meteo/variables').status_code, 200)
