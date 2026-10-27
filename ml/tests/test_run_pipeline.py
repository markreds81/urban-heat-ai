"""Orchestrator checks with synthetic scenes and offline acquisition stubs."""
import argparse
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_pipeline import execute, select_scene
from suhi_ml import run
import test_suhi_ml as fixtures

class OrchestratorTests(unittest.TestCase):
    def test_exact_date_missing(self):
        item = {'id': 'LC08_L2SP_TEST', 'properties': {'platform': 'landsat-8', 'datetime': '2026-08-08T10:00:00Z'},
                'assets': {key: {} for key in ['lwir11','qa_pixel','qa_radsat','qa','mtl.txt']}}
        self.assertEqual(select_scene([item], '2026-08-08'), item)
        for items, day in [([], '2026-08-08'), ([item], '2026-08-07'), ([], '2026-08-09')]:
            with self.assertRaises(ValueError):
                select_scene(items, day)

    def test_offline_orchestration_no_fit_and_tamper_block(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg, _ = fixtures.PipelineTest().fixture(root)
            run(cfg, root/'source', train=False)
            config = root/'config.json'
            config.write_text(json.dumps(cfg))
            args = argparse.Namespace(date='2026-08-07', config=config, output=root/'result',
                                      reuse_run=root/'source', scene_id=None, train=False)
            with patch('run_pipeline.get_json', side_effect=AssertionError('Network forbidden')):
                result = execute(args)
            self.assertEqual(result['status'], 'completed')
            self.assertFalse((root/'result/dataset/model.joblib').exists())
            self.assertTrue((root/'result/suhii/report.json').exists())
            with self.assertRaises(FileExistsError):
                execute(args)
            args.output = root/'bad'
            args.date = '2026-08-08'
            with self.assertRaisesRegex(ValueError, 'exact requested date'):
                execute(args)
            self.assertEqual(json.loads((root/'bad/pipeline-report.json').read_text())['status'], 'blocked')

    def test_catalog_download_path_with_mocked_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg, _ = fixtures.PipelineTest().fixture(root)
            config = root/'config.json'
            config.write_text(json.dumps(cfg))
            from run_pipeline import ROLES
            payloads = {}
            assets = {}
            for role, key in ROLES.items():
                source = Path(cfg['assets'][role]['path'])
                url = 'https://example.test/'+source.name
                assets[key] = {'href': url}
                payloads[url] = source.read_bytes()
            item = {'id': 'LC09_L2SP_TEST', 'properties': {'platform': 'landsat-9',
                    'datetime': '2026-08-07T10:00:00Z'}, 'assets': assets, 'bbox': [-180, -90, 180, 90]}
            from urllib.parse import parse_qs, urlparse
            def transport_json(url):
                if '/search?' in url:
                    return {'features': [item], 'links': []}
                return {'href': parse_qs(urlparse(url).query)['href'][0]}
            args = argparse.Namespace(date='2026-08-07', config=config, output=root/'online',
                                      reuse_run=None, scene_id=None, train=False)
            cached_path = Path(cfg['assets']['qa_pixel']['path'])
            from suhi_ml import digest
            cache = {cached_path.name: {'path': str(cached_path), 'sha256': digest(cached_path)}}
            with patch('run_pipeline.local_inventory', return_value=cache), patch('run_pipeline.get_json', side_effect=transport_json), patch(
                    'run_pipeline.urlopen', side_effect=lambda url, **kw: io.BytesIO(payloads[url])):
                result = execute(args)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(len(list((root/'online/raw').iterdir())), 4)
            receipt = json.loads((root/'online/download-receipt.json').read_text())
            self.assertEqual(receipt['assets']['qa_pixel']['action'], 'reused')
            self.assertEqual(sum(a['action'] == 'downloaded' for a in receipt['assets'].values()), 4)
            self.assertTrue((root/'online/download-receipt.json').exists())

    def test_automatic_local_reuse_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg, _ = fixtures.PipelineTest().fixture(root)
            run(cfg, root/'data/reports/source', train=False)
            config = root/'ml/config.json'
            config.parent.mkdir()
            config.write_text(json.dumps(cfg))
            args = argparse.Namespace(date='2026-08-07', config=config, output=root/'result',
                                      reuse_run=None, scene_id=None, train=False)
            with patch('run_pipeline.ROOT', root), patch('run_pipeline.get_json', side_effect=AssertionError('No network')):
                result = execute(args)
            self.assertEqual(result['acquisition']['mode'], 'automatic_verified_local_reuse')

    def test_automatic_scene_ranking_and_full_bbox(self):
        base = {'id': 'LC08_L2SP_A', 'properties': {'platform': 'landsat-8',
                'datetime': '2026-08-07T10:00:00Z', 'eo:cloud_cover': 20},
                'assets': {k: {} for k in ['lwir11','qa_pixel','qa_radsat','qa','mtl.txt']},
                'bbox': [0, 0, 10, 10]}
        import copy
        clearer = copy.deepcopy(base)
        clearer['id'] = 'LC08_L2SP_B'
        clearer['properties']['eo:cloud_cover'] = 5
        partial = copy.deepcopy(clearer)
        partial['id'] = 'LC08_L2SP_C'
        partial['bbox'] = [0, 0, 2, 2]
        partial['properties']['eo:cloud_cover'] = 0
        self.assertEqual(select_scene([base, partial, clearer], '2026-08-07', bbox=[1,1,9,9])['id'], clearer['id'])

    def test_dataset_other_date_and_no_training(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg, _ = fixtures.PipelineTest().fixture(root)
            cfg['scene_date'] = '2026-08-08'
            path = Path(cfg['assets']['mtl']['path'])
            path.write_text(path.read_text().replace('DATE_ACQUIRED = 2026-08-07','DATE_ACQUIRED = 2026-08-08'))
            result = run(cfg, root/'out', train=False)
            self.assertEqual(result['mode'], 'dataset_only')
            self.assertNotIn('metrics', result)
            self.assertFalse((root/'out/model.joblib').exists())

if __name__ == '__main__':
    unittest.main()
