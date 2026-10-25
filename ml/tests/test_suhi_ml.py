"""Synthetic numerical and integration checks, never thesis measurements."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import pandas as pd
import rasterio as rio
from rasterio.transform import from_origin

MODULE = Path(__file__).resolve().parents[1] / 'suhi_ml.py'
spec = importlib.util.spec_from_file_location('suhi_ml', MODULE)
ml = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ml)


class PipelineTest(unittest.TestCase):
    def fixture(self, root):
        product = 'LC09_L2SP_192030_20260807_20260810_02_T1'
        transform = from_origin(1720000, 4820000, 30, 30)
        row, col = np.indices((60,60))
        raw = (45000 + col*20 + row*10).astype('uint16')
        qa = np.zeros((60,60), dtype='uint16')
        qa[0,:] = 8  # cloud must disappear
        qa[1,:] = 128  # water must disappear
        sat = np.zeros_like(qa)
        sat[2,:] = 2048  # terrain occlusion must disappear
        arrays = {'worldcover': np.where(col<30,40,50).astype('uint8'),
                  'dtm': (200+row).astype('float32'),
                  'distance_to_builtup': (col*30).astype('float32'),
                  'rural_mask': (col<25).astype('uint8'),
                  'st_b10':raw, 'qa_pixel':qa, 'qa_radsat':sat,
                  'st_qa':np.full((60,60),100,dtype='uint16')}
        units = ['class_code','metre','metre','binary','DN','bitmask','bitmask','DN']
        assets = {}
        for (role, values), unit in zip(arrays.items(), units):
            filename = f'{product}_{role.upper()}.TIF' if role in ['st_b10','qa_pixel','qa_radsat','st_qa'] else f'{role}.tif'
            path = root / filename
            fine = role in ['worldcover','dtm','distance_to_builtup','rural_mask']
            if fine:
                values = np.repeat(np.repeat(values, 3, axis=0), 3, axis=1)
            grid = from_origin(1720000, 4820000, 10, 10) if fine else transform
            with rio.open(path,'w',driver='GTiff',width=values.shape[1],height=values.shape[0],count=1,
                          dtype=values.dtype,crs='EPSG:3003',transform=grid) as dst:
                dst.write(values,1)
            assets[role] = {'path':str(path),'source':'synthetic', 'product_id':product,
                            'acquired_at':'2026-08-07','licence':'test fixture','units':unit}
        mtl = root/'MTL.txt'
        mtl.write_text(f'DATE_ACQUIRED = 2026-08-07\nPROCESSING_LEVEL = "L2SP"\nCOLLECTION_NUMBER = 02\nSPACECRAFT_ID = "LANDSAT_9"\nLANDSAT_PRODUCT_ID = "{product}"\nSCENE_CENTER_TIME = "10:00:00.0000000Z"\nPROCESSING_LEVEL = "L1TP"\nLANDSAT_PRODUCT_ID = "L1_PROVENANCE"\n')
        assets['mtl'] = dict(assets['st_b10'],path=str(mtl),units='metadata')
        cfg = dict(assets=assets,scene_date='2026-08-07',expected_dtm_shape=[180,180],
                   max_st_uncertainty=2,min_feature_coverage=.99,min_rural_fraction=.95,
                   min_rural_pixels=100,block_size=300,buffer_distance=100,seed=42,max_training_samples=500)
        return cfg, raw

    def test_end_to_end_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg, raw = self.fixture(root)
            self.assertEqual(ml.preflight(cfg), [])
            hashes = {k:ml.digest(v['path']) for k,v in cfg['assets'].items()}
            first = ml.run(cfg,root/'first')
            second = ml.run(cfg,root/'second')
            frame = pd.read_parquet(root/'first/dataset.parquet')
            self.assertEqual(first['counts']['valid_lst'],57*60)
            self.assertEqual(first['counts']['fitted'],500)
            self.assertEqual(int(frame.fit_sample.sum()),500)
            self.assertTrue((frame.loc[frame.fit_sample,'split']=='train').all())
            expected = np.median(raw[3:,:25]*.00341802+149-273.15)
            self.assertAlmostEqual(first['rural_reference'],expected)
            np.testing.assert_allclose(frame.suhi,frame.lst-expected)
            self.assertFalse((frame.row<3).any())
            self.assertTrue(set(frame[frame.split=='train'].spatial_block).isdisjoint(frame[frame.split=='test'].spatial_block))
            from scipy.spatial import cKDTree
            distances = cKDTree(frame.loc[frame.split=='test',['x','y']]).query(frame.loc[frame.split=='train',['x','y']])[0]
            self.assertGreater(distances.min(),100)
            self.assertEqual(first['metrics'],second['metrics'])
            self.assertEqual(hashes,{k:ml.digest(v['path']) for k,v in cfg['assets'].items()})
            with self.assertRaises(FileExistsError):
                ml.run(cfg,root/'first')

    def test_no_valid_rural_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg,_ = self.fixture(root)
            cfg['min_rural_pixels']=100000
            with self.assertRaisesRegex(ValueError,'rural'):
                ml.run(cfg,root/'result')
            self.assertFalse((root/'result').exists())

    def test_misaligned_qa_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg,_ = self.fixture(root)
            with rio.open(cfg['assets']['qa_pixel']['path'],'r+') as dst:
                dst.transform = from_origin(1720010,4820000,30,30)
            with self.assertRaisesRegex(ValueError,'QA grid'):
                ml.run(cfg,root/'result')

    def test_missing_files_reported_without_scientific_output(self):
        issues = ml.preflight({'scene_date':'2026-08-07','assets':{}})
        self.assertIn('st_b10: missing local file',issues)
        self.assertIn('rural_mask: missing local file',issues)


if __name__ == '__main__':
    unittest.main()
