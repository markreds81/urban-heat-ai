"""WMO catalog tests: verified units and rejection of unknown descriptors."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_meteohub import parse_record
from meteo_catalog import DEFAULT_CATALOG, load_catalog
from test_meteo_import import sir_record as record


class CatalogTests(unittest.TestCase):
    def test_authoritative_units_and_fxy(self):
        catalog = load_catalog()
        self.assertEqual(
            (catalog.require('B12101').fxy, catalog.require('B12101').unit.code),
            ('012101', 'K'),
        )
        self.assertEqual(
            (catalog.require('B10004').fxy, catalog.require('B10004').unit.code),
            ('010004', 'Pa'),
        )
        self.assertEqual(catalog.require('B13011').unit.code, 'kg m-2')
        self.assertEqual(catalog.require('B13012').unit.code, 'm')

    def test_unsupported_code_including_null_fails(self):
        for value in [305.35, None]:
            data = record()
            data['data'][1]['vars'] = {'B99999': {'v': value}}
            with self.assertRaisesRegex(ValueError, 'unsupported WMO descriptor'):
                parse_record(data)

    def test_bad_catalog_rejected(self):
        data = json.loads(DEFAULT_CATALOG.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'catalog.json'
            bad = copy.deepcopy(data)
            bad['descriptors']['B12101']['fxy'] = '010004'
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, 'FXY mismatch'):
                load_catalog(path)
            bad = copy.deepcopy(data)
            bad['descriptors']['B12101']['unit'] = 'unknown'
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, 'source/unit'):
                load_catalog(path)
            path.write_text('{"schema_version":1,"schema_version":1}')
            with self.assertRaisesRegex(ValueError, 'duplicate key'):
                load_catalog(path)


if __name__ == '__main__':
    unittest.main()
