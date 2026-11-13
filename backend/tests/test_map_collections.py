"""Map collections endpoints over synthetic exports (no database needed)."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import suhi_maps

from .test_suhi_maps import write_export as write_legacy_export

LST_LAYER = dict(id='lst_model', label='Land surface temperature (model M1)', kind='model', palette='sequential',
                 description='LST estimated by M1.', unit='°C', range=[10.0, 50.0])
GRID = dict(srid=32632, cell_size=100, bounds=[0, 0, 300, 100], shape=[1, 3], row_origin='north',
            iy=[0, 0, 0], ix=[0, 1, 2], cell_row=[0, 0, 0], cell_col=[0, 1, 2])


def write_lst_export(root: Path, collection: str = 'lst-sentinel3') -> None:
    (root / 'dates').mkdir()
    day = dict(date='2026-01-05', observed_at='2026-01-05T09:53:18+00:00', landsat_observed=False, season='winter',
               cells=2, layers=['lst_model'], warnings=['Winter day.'], sentinel3_extraction_id=7,
               values=[dict(id='rural_model', label='Rural reference LST (model)', unit='°C', value=8.5,
                            signed=False)],
               file='dates/2026-01-05.json')
    files = {
        'index.json': dict(collection=collection, role='main', title='Estimated from Sentinel-3 (main model M1)',
                           description='synthetic', created_at='2026-11-13T00:00:00+00:00', value_scale=0.01,
                           layers=[LST_LAYER], dates=[day], kind_notes={'model': 'Model estimate.'},
                           limits=['synthetic']),
        'grid.json': GRID,
        'dates/2026-01-05.json': dict(date='2026-01-05', scale=0.01, layers={'lst_model': [812, None, 905]}),
    }
    for name, content in files.items():
        (root / name).write_text(json.dumps(content))
    artifacts = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}
    (root / 'manifest.json').write_text(json.dumps(dict(status='complete', artifacts=artifacts)))


class MapCollectionsTests(unittest.TestCase):
    def setUp(self):
        suhi_maps._store_for.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.lst = Path(self.tmp.name) / 'lst'
        self.legacy = Path(self.tmp.name) / 'legacy'
        self.lst.mkdir()
        self.legacy.mkdir()
        write_lst_export(self.lst)
        write_legacy_export(self.legacy)

    def tearDown(self):
        self.tmp.cleanup()
        suhi_maps._store_for.cache_clear()

    def client(self, lst=None, legacy=None):
        return TestClient(create_app(Settings(lst_maps_dir=lst, suhi_maps_dir=legacy)))

    def test_list_reports_availability(self):
        with self.client(lst=str(self.lst)) as client:
            listed = {c['id']: c for c in client.get('/api/v1/maps').json()}
            self.assertTrue(listed['lst-sentinel3']['available'])
            self.assertEqual(listed['lst-sentinel3']['role'], 'main')
            self.assertFalse(listed['suhi-ab']['available'])
            self.assertIn('not configured', listed['suhi-ab']['detail'])

    def test_main_collection_index_grid_and_layer(self):
        with self.client(lst=str(self.lst)) as client:
            index = client.get('/api/v1/maps/lst-sentinel3').json()
            self.assertEqual(index['id'], 'lst-sentinel3')
            self.assertNotIn('file', index['dates'][0])
            self.assertFalse(index['dates'][0]['landsat_observed'])
            self.assertEqual(index['dates'][0]['values'][0]['value'], 8.5)
            self.assertEqual(client.get('/api/v1/maps/lst-sentinel3/grid').json()['shape'], [1, 3])
            layer = client.get('/api/v1/maps/lst-sentinel3/2026-01-05/lst_model').json()
            self.assertEqual(layer['values'], [812, None, 905])

    def test_legacy_suhi_export_is_adapted(self):
        with self.client(legacy=str(self.legacy)) as client:
            index = client.get('/api/v1/maps/suhi-ab').json()
            self.assertEqual(index['role'], 'exploratory')
            date = index['dates'][0]
            self.assertTrue(date['landsat_observed'])
            self.assertEqual(date['season'], 'summer')
            values = {v['id']: v for v in date['values']}
            self.assertEqual(values['b_observed']['value'], -11.0)
            self.assertTrue(values['b_observed']['signed'])
            self.assertIn('explanation', index['kind_notes'])
            layer = client.get('/api/v1/maps/suhi-ab/2026-08-07/a_observed').json()
            self.assertEqual(layer['values'], [125, None, -340])
            # The original endpoints keep working on the same export.
            self.assertEqual(client.get('/api/v1/suhi/maps').status_code, 200)

    def test_wrong_collection_in_directory_is_503(self):
        other = Path(self.tmp.name) / 'other'
        other.mkdir()
        write_lst_export(other, collection='something-else')
        with self.client(lst=str(other)) as client:
            self.assertEqual(client.get('/api/v1/maps/lst-sentinel3').status_code, 503)

    def test_unknown_collection_is_404_and_unconfigured_is_503(self):
        with self.client() as client:
            self.assertEqual(client.get('/api/v1/maps/nope').status_code, 404)
            self.assertEqual(client.get('/api/v1/maps/lst-sentinel3').status_code, 503)
            self.assertEqual(client.get('/api/v1/maps/lst-sentinel3/grid').status_code, 503)

    def test_modified_file_is_rejected(self):
        (self.lst / 'dates' / '2026-01-05.json').write_text('{"tampered": true}')
        with self.client(lst=str(self.lst)) as client:
            self.assertEqual(client.get('/api/v1/maps/lst-sentinel3/2026-01-05/lst_model').status_code, 503)


if __name__ == '__main__':
    unittest.main()
