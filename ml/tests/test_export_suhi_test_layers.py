"""Synthetic checks of the spatial-test layer export, never thesis measurements."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import numpy as np
import pandas as pd
import rasterio as rio

MODULE = Path(__file__).resolve().parents[1] / 'export_suhi_test_layers.py'
spec = importlib.util.spec_from_file_location('export_suhi_test_layers', MODULE)
ex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ex)

ORIGIN = (700000.0, 4830000.0)
SHAPE = (8, 10)
OFFSET = (2332, 5460)  # dataset row/col are full-scene indices, like the real run


def write_run(root, mutate=None):
    """A completed run: 80 cells, 3 train / 3 buffer / the rest test, row/col offset by OFFSET."""
    rows, cols = np.indices(SHAPE)
    rows, cols = rows.ravel(), cols.ravel()
    n = len(rows)
    split = np.array(['test'] * n, dtype=object)
    split[:3], split[3:6] = 'train', 'buffer'
    dataset = pd.DataFrame({
        'pkid': np.arange(1, n + 1), 'row': rows + OFFSET[0], 'col': cols + OFFSET[1],
        'x': ORIGIN[0] + (cols + .5) * 30, 'y': ORIGIN[1] - (rows + .5) * 30,
        'suhi': rows * 1.5 - cols * .25, 'split': split,
        'scene_product_id': 'LC08_SYNTHETIC', 'rural_reference': 40.0,
        'observed_at': pd.Timestamp('2026-08-07T10:00:00Z')})
    test = dataset[dataset['split'] == 'test']
    predictions = pd.DataFrame({'pkid': test['pkid'], 'suhi': test['suhi'],
                                'baseline': 0.0, 'random_forest': test['suhi'] + np.where(test['col'] % 2, 1.0, -.5)})
    if mutate:
        dataset, predictions = mutate(dataset, predictions)
    dataset.to_parquet(root / 'dataset.parquet', index=False)
    predictions.to_parquet(root / 'predictions.parquet', index=False)
    joined = test[['pkid', 'suhi']].merge(predictions[['pkid', 'random_forest']], on='pkid')
    residual = (joined['random_forest'] - joined['suhi']).to_numpy()
    report = {'status': 'completed', 'scene_product_id': 'LC08_SYNTHETIC',
              'config': {'scene_date': '2026-08-07'}, 'created_at': '2026-10-25T00:00:00+00:00',
              'script_sha256': '0' * 64, 'inputs': {'st_b10': {'path': '/private/vault/st.tif', 'sha256': '1' * 64}},
              'target_grid': {'crs': 'EPSG:32632', 'transform': [30.0, 0.0, ORIGIN[0], 0.0, -30.0, ORIGIN[1], 0, 0, 1],
                              'shape': list(SHAPE)},
              'counts': {'test': len(test)},
              'rural_reference': 40.0,
              'metrics': {'random_forest': {'mae': float(np.mean(np.abs(residual))),
                                            'rmse': float(np.sqrt(np.mean(residual ** 2))), 'r2': 0.0}},
              'limitations': ['Synthetic.'],
              'outputs': {name: ex.digest(root / name) for name in ['dataset.parquet', 'predictions.parquet']}}
    (root / 'report.json').write_text(json.dumps(report))
    return dataset, predictions


class ExportTest(unittest.TestCase):
    def test_rasters_png_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run = root / 'run'
            run.mkdir()
            dataset, predictions = write_run(run)
            before = {p.name: ex.digest(p) for p in run.iterdir()}
            metadata = ex.export(run, root / 'layers', 98.0, 2)
            self.assertEqual(before, {p.name: ex.digest(p) for p in run.iterdir()})
            out = root / 'layers'
            self.assertFalse((root / '.layers.partial').exists())
            test = dataset[dataset['split'] == 'test'].merge(predictions[['pkid', 'random_forest']], on='pkid')
            r, c = test['row'] - OFFSET[0], test['col'] - OFFSET[1]
            with rio.open(out / 'observed_suhi_test.tif') as o, rio.open(out / 'error_test.tif') as e:
                self.assertEqual(str(o.crs), 'EPSG:32632')
                self.assertEqual(o.transform.c, ORIGIN[0])
                self.assertEqual(o.shape, SHAPE)
                self.assertTrue(np.isnan(o.nodata))
                observed, error = o.read(1), e.read(1)
            np.testing.assert_array_equal(observed[r, c], test['suhi'])
            # Sign: predicted − observed, so odd columns (+1) overestimate.
            np.testing.assert_array_equal(error[r, c], test['random_forest'] - test['suhi'])
            self.assertTrue((error[r[test['col'] % 2 == 1], c[test['col'] % 2 == 1]] == 1.0).all())
            # Train/buffer cells and the zero-valued SUHI cell (row 0, col 0 is train) stay NaN, never 0.
            others = dataset[dataset['split'] != 'test']
            self.assertTrue(np.isnan(observed[others['row'] - OFFSET[0], others['col'] - OFFSET[1]]).all())
            self.assertEqual(int(np.isfinite(observed).sum()), len(test))
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                with rio.open(out / 'observed_3857.png') as png:
                    rgba = png.read()
            self.assertEqual(set(np.unique(rgba[3])), {0, 255})
            self.assertTrue((rgba[:3, rgba[3] == 0] == 0).all())
            self.assertEqual(int((rgba[3] == 255).sum()), metadata['layers']['observed']['display_pixel_count'])
            west, south, east, north = metadata['display']['extent']
            self.assertEqual(metadata['display']['crs'], 'EPSG:3857')
            self.assertAlmostEqual((east - west) / metadata['display']['width'], metadata['display']['resolution'])
            self.assertTrue(1_250_000 < west < east < 1_400_000 and 5_300_000 < south < north < 5_450_000)
            self.assertEqual(metadata['analytic_grid']['scene_index_offset'], {'row': OFFSET[0], 'col': OFFSET[1]})
            scales = {k: v['colour_scale'] for k, v in metadata['layers'].items()}
            self.assertEqual((scales['observed']['min'], scales['observed']['max']),
                             (scales['predicted']['min'], scales['predicted']['max']))
            self.assertEqual(scales['error']['min'], -scales['error']['max'])
            text = (out / 'metadata.json').read_text()
            self.assertNotIn('/private/vault', text)
            self.assertFalse(metadata['provenance']['model_loaded'])
            with self.assertRaisesRegex(ValueError, 'already exists'):
                ex.export(run, out)

    def test_refuses_inconsistent_artifacts(self):
        cases = {
            'pkid is not unique': lambda d, p: (d, pd.concat([p, p.iloc[:1]])),
            'one-to-one': lambda d, p: (d, p.assign(pkid=p['pkid'].replace({p['pkid'].iloc[0]: 1}))),
            'targets differ': lambda d, p: (d, p.assign(suhi=p['suhi'] + 1e-9)),
            'pixel centres': lambda d, p: (d.assign(x=d['x'] + 7), p),
            'offset': lambda d, p: (d.assign(col=d['col'] + (d['pkid'] == 40)), p),
        }
        for message, mutate in cases.items():
            with self.subTest(message), tempfile.TemporaryDirectory() as directory:
                run = Path(directory)
                write_run(run, mutate)
                with self.assertRaisesRegex(ValueError, message):
                    ex.export(run, run.parent / f'{run.name}-layers')
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            write_run(run)
            with (run / 'predictions.parquet').open('ab') as stream:
                stream.write(b'tampered')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                ex.export(run, run.parent / f'{run.name}-layers')


if __name__ == '__main__':
    unittest.main()
