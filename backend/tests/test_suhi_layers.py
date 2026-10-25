"""SUHI spatial-test layer endpoints. No database: the pool points at a closed
port, as in test_health.py, and every fixture is a synthetic export directory.
The last test reads the real export only if it exists (data/ is not versioned).
"""
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PNG = b'\x89PNG\r\n\x1a\nsynthetic'
SCALE = {'kind': 'sequential', 'stops': ['#000004', '#fcffa4'], 'interpolation': 'linear sRGB', 'percentile': 98.0,
         'min': -17.0, 'max': 0.0, 'saturated_below': 3, 'saturated_above': 4}


def metadata() -> dict:
    layer = {'geotiff': 'x.tif', 'png': 'x.png', 'geotiff_sha256': 'a' * 64, 'png_sha256': 'b' * 64,
             'unit': 'Celsius difference', 'pixel_count': 10, 'display_pixel_count': 40,
             'statistics': {'min': -20.0, 'max': 2.0, 'mean': -9.0}, 'colour_scale': SCALE}
    return {
        'schema_version': 1, 'status': 'completed', 'created_at': '2026-10-25T00:00:00+00:00',
        'experiment': {'run': 'suhi-run', 'scene_product_id': 'LC08_X', 'scene_date': '2026-08-07',
                       'acquired_at': '2026-08-07T09:58:48+00:00', 'model': 'RandomForestRegressor',
                       'split': 'spatial test (block holdout)', 'rural_reference': 48.7,
                       'rural_reference_unit': 'Celsius', 'test_pixel_count': 10,
                       'metrics_spatial_test': {'random_forest': {'mae': 2.0, 'rmse': 2.5, 'r2': 0.7}},
                       'limitations': ['Single scene.']},
        'definitions': {'observed': 'Landsat-derived', 'predicted': 'model output', 'error': 'predicted minus observed'},
        'analytic_grid': {'crs': 'EPSG:32632', 'transform': [30, 0, 0, 0, -30, 0], 'shape': [2, 5],
                          'bounds': [0, -60, 150, 0], 'bounds_epsg4326': [11.6, 43.2, 12.1, 43.5]},
        'display': {'crs': 'EPSG:3857', 'extent': [1.0, 2.0, 3.0, 4.0], 'width': 10, 'height': 20,
                    'resampling': 'nearest'},
        'layers': {key: dict(layer, colour_scale=dict(SCALE, kind='diverging', min=-6.5, max=6.5) if key == 'error'
                             else SCALE) for key in ['observed', 'predicted', 'error']},
        'parameters': {'saturation_percentile': 98.0, 'colour_limits': 'percentiles'},
        'provenance': {'run_inputs_sha256': {'st_b10': 'c' * 64}},
    }


def write_export(directory: Path, data: dict | None = None) -> None:
    (directory / 'metadata.json').write_text(json.dumps(data or metadata()))
    for key in ['observed', 'predicted', 'error']:
        (directory / f'{key}_3857.png').write_bytes(PNG + key.encode())


def client_for(directory: Path) -> TestClient:
    return TestClient(create_app(Settings(pg_host='127.0.0.1', pg_port='1', suhi_layers_dir=directory)))


class SuhiLayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_metadata_and_images(self):
        write_export(self.directory)
        with client_for(self.directory) as client:
            body = client.get('/api/v1/suhi/test-layers').json()
            self.assertEqual([layer['key'] for layer in body['layers']], ['observed', 'predicted', 'error'])
            self.assertEqual([layer['data_kind'] for layer in body['layers']],
                             ['derived_observation', 'model_output', 'model_error'])
            self.assertEqual(body['display']['crs'], 'EPSG:3857')
            self.assertEqual(body['analytic_grid']['crs'], 'EPSG:32632')
            self.assertEqual(body['layers'][2]['colour_scale']['min'], -6.5)
            self.assertNotIn('provenance', body)
            self.assertNotIn(str(self.directory), json.dumps(body))
            url = body['layers'][1]['image_url']
            self.assertEqual(url, '/api/v1/suhi/test-layers/predicted/image?v=' + 'b' * 16)
            image = client.get(url)
            self.assertEqual(image.status_code, 200)
            self.assertEqual(image.headers['content-type'], 'image/png')
            self.assertEqual(image.content, PNG + b'predicted')
            # Opacity is client-side; the image is served as exported.
            self.assertEqual(client.get('/health').json(), {'status': 'ok'})

    def test_only_fixed_layer_names_are_served(self):
        write_export(self.directory)
        (self.directory / 'secret.png').write_bytes(b'secret')
        with client_for(self.directory) as client:
            for path in ['/api/v1/suhi/test-layers/secret/image', '/api/v1/suhi/test-layers/..%2Fsecret/image',
                         '/api/v1/suhi/test-layers/observed_3857.png/image']:
                response = client.get(path)
                self.assertIn(response.status_code, (404, 422), path)
                self.assertNotEqual(response.content, b'secret')

    def test_missing_export_is_a_recoverable_404_without_paths(self):
        missing = self.directory / 'not-exported'
        with client_for(missing) as client:
            for path in ['/api/v1/suhi/test-layers', '/api/v1/suhi/test-layers/error/image']:
                response = client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertIn('ml/export_suhi_test_layers.py', response.json()['detail'])
                self.assertNotIn(str(missing), response.text)
            self.assertEqual(client.get('/health').status_code, 200)
            write_export(missing.parent)  # still the wrong directory: nothing leaks from the parent
            self.assertEqual(client.get('/api/v1/suhi/test-layers').status_code, 404)
        missing.mkdir()
        write_export(missing)
        with client_for(missing) as client:
            self.assertEqual(client.get('/api/v1/suhi/test-layers').status_code, 200)

    def test_malformed_or_incomplete_export(self):
        bad = metadata()
        del bad['layers']['error']
        cases = {'not json': '{', 'wrong schema': json.dumps({'schema_version': 2}),
                 'missing layer': json.dumps(bad)}
        for label, text in cases.items():
            with self.subTest(label):
                write_export(self.directory)
                (self.directory / 'metadata.json').write_text(text)
                with client_for(self.directory) as client:
                    response = client.get('/api/v1/suhi/test-layers')
                self.assertEqual(response.status_code, 500)
                self.assertIn('SUHI layer', response.json()['detail'])
                self.assertNotIn(str(self.directory), response.text)
        write_export(self.directory)
        (self.directory / 'error_3857.png').unlink()
        with client_for(self.directory) as client:
            response = client.get('/api/v1/suhi/test-layers')
        self.assertEqual(response.status_code, 500)
        self.assertIn('error image is missing', response.json()['detail'])

    @unittest.skipUnless(Settings().suhi_layers_dir.joinpath('metadata.json').is_file(), 'real export not present')
    def test_real_export_matches_its_metadata(self):
        directory = Settings().suhi_layers_dir
        exported = json.loads((directory / 'metadata.json').read_text())
        with client_for(directory) as client:
            body = client.get('/api/v1/suhi/test-layers').json()
            self.assertEqual(body['experiment']['scene_date'], '2026-08-07')
            self.assertEqual(body['experiment']['test_pixel_count'], exported['experiment']['test_pixel_count'])
            self.assertEqual(body['display']['extent'], exported['display']['extent'])
            for layer in body['layers']:
                image = client.get(layer['image_url'])
                self.assertEqual(image.content[:8], b'\x89PNG\r\n\x1a\n')
                self.assertEqual(len(image.content), (directory / f"{layer['key']}_3857.png").stat().st_size)


if __name__ == '__main__':
    unittest.main()
