"""Direct meteorological importers: offline parser tests and engine tests on a
disposable database built from database/init (see sql_test_db.py).
Synthetic fixtures; never meteorological evidence. Run from the repository root."""

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_airqino
import import_itis
import import_meteohub
import import_skytel
from meteo_import import file_digest, import_parsed, parse_float, parse_timestamp
from sql_test_db import DisposableDatabase, long_rows

AQ_HEADER = 'smart_id,timestamp_utc,latitude,longitude,temp,rh\n'
WU_HEADER = 'stationID,tz,obsTimeUtc,obsTimeLocal,epoch,lat,lon,humidityAvg,metric_tempAvg\n'


def sir_record(**changes):
    record = dict(
        version='0.1',
        network='sir-toscana',
        ident=None,
        lon=1188000,
        lat=4346000,
        date='2026-08-01T02:00:00+02:00',
        data=[
            {'vars': {'B01019': {'v': 'Synthetic station'}, 'B07030': {'v': 123}}},
            {'level': [103, 2000, None, None], 'timerange': [254, 0, 0], 'vars': {'B12101': {'v': 298.15}}},
        ],
    )
    record.update(changes)
    return record


def itis_csv(*rows):
    header = '"Dataora","outTemp","outHumidity","pressure","forecast"\n'
    return header + ''.join(f'"{d}",{t},{h},{p},"x"\n' for d, t, h, p in rows)


class Files:
    """Temporary directory with helpers to write a delivery file and parse it."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.count = 0

    def write(self, text, suffix='.csv'):
        self.count += 1
        path = Path(self.tmp.name) / f'delivery{self.count}{suffix}'
        path.write_text(text, encoding='utf-8')
        return path

    def close(self):
        self.tmp.cleanup()


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.files = Files()

    def tearDown(self):
        self.files.close()

    def test_text_rules(self):
        self.assertEqual([parse_float(v) for v in ('1.5', '-.5', '2e3', 'NaN', 'inf', '1,5')], [1.5, -0.5, 2000.0, None, None, None])
        self.assertEqual(parse_timestamp('2026-08-01T12:00:00.5').microsecond, 500000)
        self.assertIsNone(parse_timestamp('2026-02-30 00:00:00'))

    def test_meteohub_conversion_unsupported_and_station_code(self):
        record = sir_record()
        record['data'].append({'level': [1, None, None, None], 'timerange': [254, 0, 0], 'vars': {'B10004': {'v': 101325}}})
        record['data'].append({'level': [103, 2000, None, None], 'timerange': [0, 0, 3600], 'vars': {'B12101': {'v': 300.0}}})
        other = sir_record(network='other-network')
        path = self.files.write(json.dumps(record) + '\n\n' + json.dumps(other) + '\n', '.json')
        parsed, digest = import_meteohub.parse_file(path)
        self.assertEqual(digest, file_digest(path))
        self.assertEqual((parsed.rows_read, parsed.unsupported), (2, 2))  # time range and foreign network
        values = sorted((m[3], m[4], round(m[5], 6)) for m in parsed.measurements)
        self.assertEqual(values, [('AIR_TEMP', 'INSTANT_2M', 25.0), ('ATM_PRESSURE', 'INSTANT_SURFACE', 1013.25)])
        self.assertEqual(parsed.measurements[0][2].isoformat(), '2026-08-01T00:00:00+00:00')
        (station,) = parsed.stations.values()
        self.assertEqual((station.lon, station.lat, station.elevation), (11.88, 43.46, 123.0))
        self.assertRegex(station.code, r'^SIR-[0-9a-f]{32}$')

    def test_meteohub_invalid_record_fails_the_file(self):
        path = self.files.write(json.dumps(sir_record()) + '\n{"version":"bad"}\n', '.json')
        with self.assertRaisesRegex(ValueError, ':2:'):
            import_meteohub.parse_file(path)
        data = sir_record()
        data['data'][1]['vars']['B12101']['a'] = {'B33007': {'v': 0}}
        with self.assertRaisesRegex(ValueError, 'quality mapping'):
            import_meteohub.parse_file(self.files.write(json.dumps(data), '.json'))

    def test_meteohub_collocated_stations_with_other_metadata_are_rejected(self):
        a, b = sir_record(), sir_record()
        b['data'][0]['vars']['B07030']['v'] = 124
        parsed, _ = import_meteohub.parse_file(self.files.write(json.dumps(a) + '\n' + json.dumps(b), '.json'))
        self.assertEqual(len(parsed.rejected_stations), 1)

    def test_itis_local_time_and_rejections(self):
        path = self.files.write(itis_csv(
            ('2026-07-01 12:00:00', '30.5', '40', '1010'),   # CEST: 10:00 UTC
            ('2026-01-01 12:00:00', '5', 'NULL', ''),         # CET: 11:00 UTC, humidity absent
            ('2026-03-29 02:30:00', '10', '50', ''),          # skipped hour
            ('2026-10-25 02:30:00', '10', '50', ''),          # repeated hour
            ('2026-07-01 13:00:00', 'NULL', '', '1009'),      # no supported value
        ))
        parsed, _ = import_itis.parse_file(path)
        self.assertEqual((parsed.rows_read, parsed.rows_rejected, parsed.unsupported), (5, 3, 2))
        self.assertEqual(
            [(m[2].isoformat(), m[3], m[5]) for m in parsed.measurements],
            [('2026-07-01T10:00:00+00:00', 'AIR_TEMP', 30.5), ('2026-07-01T10:00:00+00:00', 'REL_HUMIDITY', 40.0),
             ('2026-01-01T11:00:00+00:00', 'AIR_TEMP', 5.0)],
        )

    def test_airqino_header_and_row_rejections(self):
        with self.assertRaisesRegex(ValueError, 'expected header'):
            import_airqino.parse_file(self.files.write('Station,bucket_start_timestamp,timezone,extT,rh,latitude,longitude\n'))
        parsed, _ = import_airqino.parse_file(self.files.write(AQ_HEADER + ''.join([
            'S1,2026-08-01T12:00:00Z,43.4,11.8,32.2,55\n',
            'S1,invalid,43.4,11.8,32,55\n',
            'S1,2026-08-01 12:00:00,91,11.8,32,55\n',
            'S1,2026-08-01 12:00:00,43.4,11.8,,null\n',
            'S1,2026-08-01 12:00:00,43.4\n',
            'S1,2026-08-01 13:00:00,43.4,11.8,abc,0\n',
        ])))
        self.assertEqual((parsed.rows_read, parsed.rows_rejected, len(parsed.measurements)), (6, 4, 4))
        self.assertIn(None, [m[5] for m in parsed.measurements])  # unparsable value: classified invalid later

    def test_skytel_placeholder_and_bom(self):
        text = '﻿' + WU_HEADER + ''.join([
            'IARAREZZ2,Europe/Rome,2026-08-01 12:00:00,x,1,43.47,11.86,0,0\n',     # placeholder
            'IARAREZZ2,Europe/Rome,2026-08-01 12:05:00,x,1,43.47,11.86,55,0\n',    # a single zero is valid
        ])
        parsed, _ = import_skytel.parse_file(self.files.write(text))
        self.assertEqual((parsed.rows_read, parsed.rows_rejected), (2, 1))
        self.assertEqual([(m[1], m[3], m[5]) for m in parsed.measurements],
                         [('IARAREZZ2', 'AIR_TEMP', 0.0), ('IARAREZZ2', 'REL_HUMIDITY', 55.0)])


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 to use a disposable PostgreSQL database')
class EngineTests(unittest.TestCase):
    def setUp(self):
        self.files = Files()

    def tearDown(self):
        self.files.close()

    def load(self, conn, module, text, suffix='.csv'):
        path = self.files.write(text, suffix)
        parsed, digest = module.parse_file(path)
        return import_parsed(conn, module.SOURCE, path, digest, path.stat().st_size, parsed)

    def latitude(self, conn, code):
        row = conn.execute('SELECT public.ST_Y(geom) FROM uhai.meteo_station WHERE code = %s', (code,)).fetchone()
        return None if row is None else row[0]

    def test_airqino_classification_and_provenance(self):
        with DisposableDatabase('uhai_meteo_test') as db, db.connect() as c:
            c.execute(
                "INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom) "
                "SELECT pkid,'SMART1','Existing',public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326) "
                "FROM uhai.meteo_network WHERE code = 'AQ'"
            )
            text = AQ_HEADER + ''.join([
                'SMART1,2026-08-01 12:00:00,43.4,11.8,32.2,55\n',
                'SMART1,2026-08-01T12:00:00Z,43.4,11.8,32.2,55\n',   # identical repetition
                'UNKNOWN,2026-08-01 12:00:00,43.3,11.7,32,55\n',     # new station
                'SMART1,2026-08-01 13:00:00,43.5,11.8,32,55\n',      # superseded by the 14:00 reading
                'SMART1,2026-08-01 10:00:00,43.0,11.0,31,50\n',      # older reading: no move
                'SMART1,2026-08-01 11:00:00,43.4,11.8,NaN,55\n',     # invalid temperature only
                'SMART1,invalid,43.4,11.8,32,55\n',                  # rejected row
                'SMART1,2026-08-01 09:00:00,43.4,11.8,33,55\n',      # rows disagree on temperature only
                'SMART1,2026-08-01 09:00:00,43.4,11.8,33.5,55\n',
                'SMART1,2026-08-01 08:00:00,43.4,11.8,0,0\n',        # valid zeros
                'BAD,2026-08-01 12:00:00,43.4,11.8,NaN,abc\n',       # no station left behind
                'SMART1,2026-08-01 14:00:00,43.4,11.8,32,101\n',     # humidity out of bounds
            ])
            first = self.load(c, import_airqino, text)
            self.assertEqual(
                {k: first[k] for k in ('rows_read', 'rows_rejected', 'measurements_inserted', 'measurements_duplicate',
                                       'measurements_invalid', 'measurements_conflict', 'stations_inserted',
                                       'coordinates_updated', 'coordinate_conflicts')},
                dict(rows_read=12, rows_rejected=1, measurements_inserted=13, measurements_duplicate=3,
                     measurements_invalid=4, measurements_conflict=2, stations_inserted=1,
                     coordinates_updated=0, coordinate_conflicts=0),
            )
            rows = long_rows(c)
            self.assertIn(('SMART1', 'AIR_TEMP', 'INSTANT_4M', '2026-08-01 12:00', 32.2), rows)
            self.assertIn(('SMART1', 'AIR_TEMP', 'INSTANT_4M', '2026-08-01 08:00', 0.0), rows)
            self.assertNotIn('2026-08-01 09:00', [r[3] for r in rows if r[1] == 'AIR_TEMP'])
            self.assertEqual(
                c.execute('SELECT code, display_name, public.ST_X(geom), public.ST_Y(geom) FROM uhai.meteo_station ORDER BY code').fetchall(),
                [('SMART1', 'Existing', 11.8, 43.4), ('UNKNOWN', 'UNKNOWN', 11.7, 43.3)],
            )  # SMART1's 14:00 reading is admissible (valid temperature): position from 14:00
            self.assertEqual(c.execute('SELECT count(*) FROM uhai.meteo_observation WHERE registered_at IS NOT NULL').fetchone(), (0,))
            delivery = c.execute('SELECT file_name, rows_read, measurements_inserted, importer FROM uhai.meteo_delivery').fetchall()
            self.assertEqual(delivery, [('delivery1.csv', 12, 13, 'import_airqino.py')])

            # The same bytes again are skipped; nothing changes.
            again = self.load(c, import_airqino, text)
            self.assertEqual(again['status'], 'skipped')
            self.assertEqual(rows, long_rows(c))

            # Another file: identical rows are duplicates, a different stored value is a conflict
            # (never overwritten), an older reading never moves the station.
            later = self.load(c, import_airqino, AQ_HEADER + ''.join([
                'SMART1,2026-08-01 12:00:00,43.4,11.8,32.2,55\n',
                'SMART1,2026-08-01 13:00:00,43.5,11.8,99,55\n',
                'SMART1,2026-07-01 00:00:00,40,10,20,50\n',
            ]))
            self.assertEqual(
                (later['measurements_inserted'], later['measurements_duplicate'], later['measurements_conflict'], later['coordinates_updated']),
                (2, 3, 1, 0),
            )
            self.assertEqual(self.latitude(c, 'SMART1'), 43.4)
            self.assertIn(('SMART1', 'AIR_TEMP', 'INSTANT_4M', '2026-08-01 13:00', 32.0), long_rows(c))

            # A newer reading moves the station.
            self.load(c, import_airqino, AQ_HEADER + 'SMART1,2026-08-02 00:00:00,43.6,11.8,25,60\n')
            self.assertEqual(self.latitude(c, 'SMART1'), 43.6)

    def test_position_conflicts(self):
        with DisposableDatabase('uhai_meteo_test') as db, db.connect() as c:
            # Discordant coordinates at the only instant: no position is invented.
            result = self.load(c, import_airqino, AQ_HEADER + 'NEW,2026-08-01 12:00:00,43.4,11.8,30,50\nNEW,2026-08-01 12:00:00,43.5,11.8,30,50\n')
            self.assertEqual((result['stations_inserted'], result['measurements_conflict'], result['coordinate_conflicts']), (0, 4, 1))
            self.assertIsNone(self.latitude(c, 'NEW'))
            # An older unambiguous reading gives the most recent resolvable position.
            result = self.load(c, import_airqino, AQ_HEADER + ''.join([
                'NEW,2026-08-01 12:00:00,43.4,11.8,30,50\n', 'NEW,2026-08-01 12:00:00,43.5,11.8,30,50\n',
                'NEW,2026-08-01 11:00:00,43.0,11.8,29,49\n',
            ]))
            self.assertEqual((result['stations_inserted'], result['measurements_inserted'], result['coordinate_conflicts']), (1, 4, 1))
            self.assertEqual(self.latitude(c, 'NEW'), 43.0)
            # Rows conflicting on a value do not place the station.
            self.load(c, import_airqino, AQ_HEADER + 'NEW,2026-08-01 15:00:00,47,11.8,30,50\nNEW,2026-08-01 15:00:00,48,11.8,31,50\n')
            self.assertEqual(self.latitude(c, 'NEW'), 43.0)

    def test_skytel_labels_and_series_context(self):
        with DisposableDatabase('uhai_meteo_test') as db, db.connect() as c:
            self.load(c, import_skytel, WU_HEADER + 'IARAREZZ2,Europe/Rome,2026-08-01 12:00:00,x,1,43.47,11.86,50,30\n')
            self.assertEqual(
                c.execute("SELECT display_name FROM uhai.meteo_station WHERE code = 'IARAREZZ2'").fetchone(),
                ('SkyTel - Via Fiorentina 218/A, Arezzo',),
            )
            # A stored series with another context blocks the whole series.
            c.execute("UPDATE uhai.meteo_observation SET fk_meteo_context = (SELECT pkid FROM uhai.meteo_context WHERE code = 'INSTANT_2M')")
            result = self.load(c, import_skytel, WU_HEADER + 'IARAREZZ2,Europe/Rome,2026-08-01 12:05:00,x,1,43.47,11.86,51,31\n')
            self.assertEqual((result['measurements_inserted'], result['measurements_conflict']), (0, 2))

    def test_sir_station_code_metadata_and_itis(self):
        with DisposableDatabase('uhai_meteo_test') as db, db.connect() as c:
            record = sir_record()
            record['data'][1]['vars']['B12101']['v'] = -1.0  # below absolute zero: outside the AIR_TEMP bounds
            other = sir_record(date='2026-08-01T03:00:00+02:00')
            result = self.load(c, import_meteohub, json.dumps(record) + '\n' + json.dumps(other), '.json')
            self.assertEqual((result['measurements_invalid'], result['measurements_inserted'], result['stations_inserted']), (1, 1, 1))
            code, ewkb_code, elevation = c.execute(
                "SELECT code, 'SIR-' || md5(encode(public.ST_AsEWKB(geom, 'XDR'), 'hex')), elevation FROM uhai.meteo_station"
            ).fetchone()
            self.assertEqual((code, elevation), (ewkb_code, 123.0))
            self.assertEqual(long_rows(c), [(code, 'AIR_TEMP', 'INSTANT_2M', '2026-08-01 01:00', 25.0)])
            # An existing station with other metadata is rejected, never relabelled.
            changed = copy.deepcopy(other)
            changed['date'] = '2026-08-01T04:00:00+02:00'
            changed['data'][0]['vars']['B01019']['v'] = 'Renamed'
            result = self.load(c, import_meteohub, json.dumps(changed), '.json')
            self.assertEqual((result['rows_rejected'], result['measurements_inserted']), (1, 0))

            result = self.load(c, import_itis, itis_csv(('2026-07-01 12:00:00', '30.5', '40', '')))
            self.assertEqual((result['stations_inserted'], result['measurements_inserted']), (1, 2))
            self.assertEqual(
                c.execute("SELECT public.ST_X(geom), public.ST_Y(geom), elevation FROM uhai.meteo_station WHERE code = 'ITIS'").fetchone(),
                (11.8733125, 43.4648125, None),
            )


if __name__ == '__main__':
    unittest.main()
