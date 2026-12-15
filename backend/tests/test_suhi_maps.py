"""The exploratory A + B export (models/ab/export_maps.py format), served as collection suhi-ab
through /api/v1/maps over a synthetic directory (no database needed)."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import suhi_maps

LAYER = dict(id='a_observed', label='Anomaly A (observed)', kind='derived', palette='diverging',
             description='LST minus municipal median.', unit='°C', range=[-5.0, 5.0])


def write_export(root: Path) -> None:
    (root / 'dates').mkdir()
    files = {
        'index.json': dict(version='SUHI-A-TEST', created_at='2026-11-10T00:00:00+00:00', target='A + B',
                           rural_reference='adopted', model_maps='cross-fitted', b_model='ridge', value_scale=0.01,
                           layers=[LAYER], limits=['synthetic'],
                           dates=[dict(date='2026-08-07', observed_at='2026-08-07T09:58:00+00:00',
                                       landsat_extraction_id=1, cells=2, municipal_median=38.0,
                                       rural_temperature=49.0, b_observed=-11.0, b_predicted=-9.0,
                                       urban_suhi_observed=-4.0, a_mae=1.2, layers=['a_observed'],
                                       file='dates/2026-08-07.json')]),
        'grid.json': dict(srid=32632, cell_size=100, bounds=[0, 0, 300, 100], shape=[1, 3], row_origin='north',
                          iy=[0, 0, 0], ix=[0, 1, 2], cell_row=[0, 0, 0], cell_col=[0, 1, 2]),
        'dates/2026-08-07.json': dict(date='2026-08-07', scale=0.01, layers={'a_observed': [125, None, -340]}),
    }
    for name, content in files.items():
        (root / name).write_text(json.dumps(content))
    artifacts = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}
    (root / 'manifest.json').write_text(json.dumps(dict(status='complete', artifacts=artifacts)))


class SuhiMapsTests(unittest.TestCase):
    def setUp(self):
        suhi_maps._store_for.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        write_export(self.root)

    def tearDown(self):
        self.tmp.cleanup()
        suhi_maps._store_for.cache_clear()

    def client(self, directory):
        return TestClient(create_app(Settings(suhi_maps_dir=directory)))

    def test_not_configured_is_503(self):
        with self.client(None) as client:
            self.assertEqual(client.get('/api/v1/maps/suhi-ab').status_code, 503)

    def test_index_grid_and_layer(self):
        with self.client(str(self.root)) as client:
            index = client.get('/api/v1/maps/suhi-ab')
            self.assertEqual(index.status_code, 200)
            self.assertNotIn('file', index.json()['dates'][0])
            self.assertEqual(index.json()['layers'][0]['kind'], 'derived')
            grid = client.get('/api/v1/maps/suhi-ab/grid').json()
            self.assertEqual((grid['srid'], grid['shape']), (32632, [1, 3]))
            layer = client.get('/api/v1/maps/suhi-ab/2026-08-07/a_observed').json()
            self.assertEqual(layer['values'], [125, None, -340])
            self.assertEqual(layer['scale'], 0.01)

    def test_unknown_date_or_layer_is_404(self):
        with self.client(str(self.root)) as client:
            self.assertEqual(client.get('/api/v1/maps/suhi-ab/2026-08-08/a_observed').status_code, 404)
            self.assertEqual(client.get('/api/v1/maps/suhi-ab/2026-08-07/shap_water').status_code, 404)
            self.assertEqual(client.get('/api/v1/maps/suhi-ab/not-a-date/a_observed').status_code, 404)

    def test_modified_file_is_rejected(self):
        (self.root / 'dates' / '2026-08-07.json').write_text('{"tampered": true}')
        with self.client(str(self.root)) as client:
            self.assertEqual(client.get('/api/v1/maps/suhi-ab/2026-08-07/a_observed').status_code, 503)

    def test_missing_export_is_503(self):
        with self.client(str(self.root / 'missing')) as client:
            self.assertEqual(client.get('/api/v1/maps/suhi-ab').status_code, 503)


if __name__ == '__main__':
    unittest.main()
