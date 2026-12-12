"""Synthetic fixtures; never meteorological evidence."""

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from import_meteohub import parse_record, import_file


def record():
    return dict(
        version='0.1',
        network='uhai-import-test',
        ident='synthetic',
        lon=1100000,
        lat=4300000,
        date='2026-08-01T02:00:00+02:00',
        data=[
            {'vars': {'B01019': {'v': 'Synthetic station'}, 'B07030': {'v': 123}}},
            {
                'level': [103, 2000, None, None],
                'timerange': [254, 0, 0],
                'vars': {'B12101': {'v': 298.15}},
            },
        ],
    )


class ParserTests(unittest.TestCase):
    def test_coordinates_time_and_no_temperature_conversion(self):
        station, observations, missing = parse_record(record())
        self.assertEqual(station[-2:], (11, 43))
        self.assertEqual(observations[0][1].hour, 0)
        self.assertEqual(observations[0][2], 298.15)
        self.assertEqual(missing, 0)

    def test_missing_value_is_not_zero(self):
        data = record()
        data['data'][1]['vars']['B12101']['v'] = None
        self.assertEqual(parse_record(data)[1:], ([], 1))

    def test_invalid_input_rejected(self):
        for field, value in [
            ('date', '2026-08-01T00:00:00'),
            ('lat', 9100000),
            ('version', '2'),
        ]:
            with self.subTest(field=field):
                data = record()
                data[field] = value
                with self.assertRaises(ValueError):
                    parse_record(data)
        for value in [True, float('nan'), float('inf')]:
            data = record()
            data['data'][1]['vars']['B12101']['v'] = value
            with self.assertRaises(ValueError):
                parse_record(data)
        data = record()
        data['data'][1]['vars']['B12101']['a'] = {'B33007': {'v': 0}}
        with self.assertRaises(ValueError):
            parse_record(data)


@unittest.skipUnless(
    os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for rollback-only PostgreSQL tests'
)
class DatabaseTests(unittest.TestCase):
    def test_reimport_context_conflict_and_rollback(self):
        import psycopg

        with psycopg.connect(
            host='127.0.0.1',
            port=os.getenv('UHAI_DB_PORT', '5432'),
            dbname='uhai',
            user='uhai',
            password=os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only'),
            autocommit=True,
        ) as conn:
            with conn.transaction():
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / 'sample.json'
                    a = record()
                    b = copy.deepcopy(a)
                    b['data'][1]['timerange'] = [1, 0, 900]
                    path.write_text('\n'.join(json.dumps(r) for r in [a, a, b]))
                    first = import_file(conn, path)
                    self.assertEqual(first['observations_inserted'], 2)
                    self.assertEqual(first['duplicates_skipped'], 1)
                    # Temp tables normally disappear at commit; this test encloses each import in a savepoint.
                    for name in [
                        'meteo_import_stage',
                        'meteo_import_station_map',
                        'meteo_import_values',
                    ]:
                        conn.execute(f'DROP TABLE {name}')
                    self.assertEqual(
                        import_file(conn, path)['observations_inserted'], 0
                    )
                    for name in [
                        'meteo_import_stage',
                        'meteo_import_station_map',
                        'meteo_import_values',
                    ]:
                        conn.execute(f'DROP TABLE {name}')
                    a['data'][1]['vars']['B12101']['v'] = 999
                    path.write_text(json.dumps(a))
                    with self.assertRaisesRegex(ValueError, 'conflicts with stored'):
                        import_file(conn, path)
                    path.write_text(json.dumps(record()) + '\n{"version":"bad"}')
                    with self.assertRaisesRegex(ValueError, ':2:'):
                        import_file(conn, path)
                raise psycopg.Rollback()


if __name__ == '__main__':
    unittest.main()
