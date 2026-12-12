"""staging.import_airqino2() on a disposable database (see sql_test_db.py).
Run from the repository root."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sql_test_db import DisposableDatabase, long_rows, run_import, table_rows

CALL = 'SELECT * FROM staging.import_airqino2()'


class Airqino2ImportTest(unittest.TestCase):
    def test_import(self):
        with DisposableDatabase('uhai_aq2_test') as db, db.connect() as c:
            # Provider CNR / network AQ come from database/init/03-data.sql.
            c.execute(
                "INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom) "
                "SELECT pkid,'SMART1','Existing',public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326) "
                "FROM uhai.meteo_network WHERE code = 'AQ'"
            )
            c.execute(
                """INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity) VALUES
                ('SMART1','2026-08-01 12:00:00','43.4','11.8','32.2','55'),
                ('SMART1','2026-08-01T12:00:00Z','43.4','11.8','32.2','55'),   -- identical repetition
                ('UNKNOWN','2026-08-01 12:00:00','43.3','11.7','32','55'),     -- new station
                ('SMART1','2026-08-01 13:00:00','43.5','11.8','32','55'),      -- latest reading moves SMART1
                ('SMART1','2026-08-01 10:00:00','43.0','11.0','31','50'),      -- older reading: no move
                ('SMART1','2026-08-01 11:00:00','43.4','11.8','NaN','55'),     -- invalid temperature only
                ('SMART1','invalid','43.4','11.8','32','55'),                 -- rejected row
                ('SMART1','2026-08-01 09:00:00','43.4','11.8','33','55'),      -- source rows disagree
                ('SMART1','2026-08-01 09:00:00','43.4','11.8','33.5','55'),
                ('SMART1','2026-08-01 08:00:00','43.4','11.8','0','0'),        -- valid zeros
                ('BAD','2026-08-01 12:00:00','43.4','11.8','NaN','abc')        -- no station left behind"""
            )
            c.execute("SET timezone = 'Europe/Rome'")
            first = run_import(c, CALL)
            self.assertEqual(
                first,
                dict(
                    rows_read=11,
                    rows_loaded=6,
                    rows_rejected=1,
                    measurements_inserted=12,
                    measurements_duplicate=3,
                    measurements_invalid=3,
                    measurements_conflict=2,
                    measurements_unsupported=0,
                    stations_inserted=1,
                    coordinates_updated=1,
                    coordinate_conflicts=0,
                ),
            )
            rows = long_rows(c)
            self.assertIn(
                ('SMART1', 'AIR_TEMP', 'INSTANT_4M', '2026-08-01 12:00', 32.2), rows
            )
            self.assertIn(
                ('SMART1', 'AIR_TEMP', 'INSTANT_4M', '2026-08-01 08:00', 0.0), rows
            )
            self.assertIn(
                ('SMART1', 'REL_HUMIDITY', 'INSTANT_4M', '2026-08-01 11:00', 55.0), rows
            )
            self.assertNotIn(
                '2026-08-01 09:00', [r[3] for r in rows if r[1] == 'AIR_TEMP']
            )
            self.assertEqual(
                c.execute(
                    '''SELECT code, display_name, public.ST_X(geom), public.ST_Y(geom)
                                          FROM uhai.meteo_station ORDER BY code'''
                ).fetchall(),
                [
                    ('SMART1', 'Existing', 11.8, 43.5),
                    ('UNKNOWN', 'UNKNOWN', 11.7, 43.3),
                ],
            )
            self.assertEqual(
                c.execute(
                    'SELECT count(*) FROM uhai.meteo_observation WHERE registered_at IS NOT NULL'
                ).fetchone(),
                (0,),
            )

            again = run_import(c, CALL)
            self.assertEqual(
                (
                    again['rows_read'],
                    again['measurements_inserted'],
                    again['coordinates_updated'],
                ),
                (5, 0, 0),
            )

            before = table_rows(c, 'staging.meteo_airqino2')
            replay = run_import(
                c, 'SELECT * FROM staging.import_airqino2(p_replay => true)'
            )
            self.assertEqual(
                (
                    replay['rows_read'],
                    replay['rows_loaded'],
                    replay['measurements_inserted'],
                    replay['coordinates_updated'],
                ),
                (11, 0, 0, 0),
            )
            self.assertEqual(before, table_rows(c, 'staging.meteo_airqino2'))
            self.assertEqual(rows, long_rows(c))

            # An older reading imported later never moves the station.
            c.execute(
                """INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity)
                         VALUES ('SMART1','2026-07-01 00:00:00','40','10','20','50')"""
            )
            late = run_import(c, CALL)
            self.assertEqual(
                (late['measurements_inserted'], late['coordinates_updated']), (2, 0)
            )
            self.assertEqual(
                c.execute(
                    "SELECT public.ST_Y(geom) FROM uhai.meteo_station WHERE code='SMART1'"
                ).fetchone(),
                (43.5,),
            )


INSERT = '''INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity)
            VALUES (%s,%s,%s,'11.8',%s,%s)'''
REPLAY = 'SELECT * FROM staging.import_airqino2(p_replay => true)'


def add(c, *rows):
    """rows: (station, 'YYYY-MM-DD HH:MM', latitude text, temperature, humidity)."""
    for station, at, lat, temperature, humidity in rows:
        c.execute(INSERT, (station, at + ':00', lat, temperature, humidity))


def latitude(c, station):
    row = c.execute(
        "SELECT public.ST_Y(geom) FROM uhai.meteo_station WHERE code = %s", (station,)
    ).fetchone()
    return None if row is None else row[0]


class Airqino2CoordinateTest(unittest.TestCase):
    """Station position comes from the whole staging table: the most recent
    non-ambiguous admissible reading, whatever the batches or their order."""

    def test_identical_reading_with_other_coordinates_never_flips_the_station(self):
        with DisposableDatabase('uhai_aq2_test') as db, db.connect() as c:
            add(c, ('S1', '2026-08-01 12:00', '43.4', '30', '50'))
            run_import(c, CALL)
            self.assertEqual(latitude(c, 'S1'), 43.4)
            # Same station, instant and values, different latitude.
            add(c, ('S1', '2026-08-01 12:00', '43.5', '30', '50'))
            second = run_import(c, CALL)
            self.assertEqual(
                (
                    second['measurements_duplicate'],
                    second['coordinates_updated'],
                    second['coordinate_conflicts'],
                ),
                (2, 0, 1),
            )
            self.assertEqual(latitude(c, 'S1'), 43.4)
            for _ in range(2):
                replay = run_import(c, REPLAY)
                self.assertEqual(
                    (replay['coordinates_updated'], replay['coordinate_conflicts']),
                    (0, 1),
                )
                self.assertEqual(latitude(c, 'S1'), 43.4)

    def test_batches_order_late_data_and_replays_converge(self):
        readings = [
            ('2026-08-01 10:00', '43.4'),
            ('2026-08-01 11:00', '43.5'),
            ('2026-08-01 12:00', '43.6'),
        ]
        scenarios = {
            'ONE_BATCH': [[0, 1, 2]],
            'SEPARATE': [[0], [1], [2]],
            'INVERTED': [[2], [1], [0]],  # older readings arrive late
            'MIXED': [[1, 0], [2]],
        }
        with DisposableDatabase('uhai_aq2_test') as db, db.connect() as c:
            for station, batches in scenarios.items():
                for batch in batches:
                    add(
                        c,
                        *[
                            (station, readings[i][0], readings[i][1], '30', '50')
                            for i in batch
                        ],
                    )
                    run_import(c, CALL)
                self.assertEqual(latitude(c, station), 43.6, station)
            for expected_updates in (0, 0):
                replay = run_import(c, REPLAY)
                self.assertEqual(
                    (replay['coordinates_updated'], replay['coordinate_conflicts']),
                    (expected_updates, 0),
                )
                self.assertEqual(
                    {s: latitude(c, s) for s in scenarios}, {s: 43.6 for s in scenarios}
                )

    def test_invalid_rejected_and_conflicting_rows_do_not_place_the_station(self):
        with DisposableDatabase('uhai_aq2_test') as db, db.connect() as c:
            add(
                c,
                ('S1', '2026-08-01 10:00', '43.4', '30', '50'),
                (
                    'S1',
                    '2026-08-01 11:00',
                    '44.0',
                    'NaN',
                    '50',
                ),  # invalid temperature only: admissible
                (
                    'S1',
                    '2026-08-01 12:00',
                    '45.0',
                    '33',
                    '50',
                ),  # source rows disagree on temperature
                ('S1', '2026-08-01 12:00', '45.0', '34', '50'),
                (
                    'S1',
                    '2026-08-01 13:00',
                    '46.0',
                    'NaN',
                    'abc',
                ),  # no valid measurement
                ('S1', '2026-08-01 14:00', '91', '30', '50'),
            )  # rejected coordinates
            result = run_import(c, CALL)
            self.assertEqual(latitude(c, 'S1'), 44.0)
            self.assertEqual(
                (
                    result['measurements_conflict'],
                    result['rows_rejected'],
                    result['coordinate_conflicts'],
                ),
                (2, 1, 0),
            )
            add(c, ('S1', '2026-08-01 15:00', '47.0', '30', '50'))
            run_import(c, CALL)
            self.assertEqual(latitude(c, 'S1'), 47.0)
            # A later source row disagreeing on that reading's temperature makes
            # both 15:00 rows conflicting: neither places the station, which
            # returns to the most recent admissible position - as a replay does.
            add(c, ('S1', '2026-08-01 15:00', '48.0', '31', '50'))
            run_import(c, CALL)
            self.assertEqual(latitude(c, 'S1'), 44.0)
            self.assertEqual(run_import(c, REPLAY)['coordinates_updated'], 0)
            self.assertEqual(latitude(c, 'S1'), 44.0)

    def test_geographic_conflict_without_resolvable_position(self):
        with DisposableDatabase('uhai_aq2_test') as db, db.connect() as c:
            add(
                c,
                ('NEW', '2026-08-01 12:00', '43.4', '30', '50'),
                ('NEW', '2026-08-01 12:00', '43.5', '30', '50'),
            )
            result = run_import(c, CALL)
            # No position is invented: no station, measurements stay pending.
            self.assertEqual(
                (
                    result['stations_inserted'],
                    result['measurements_conflict'],
                    result['rows_loaded'],
                    result['coordinate_conflicts'],
                ),
                (0, 4, 0, 1),
            )
            self.assertIsNone(latitude(c, 'NEW'))
            self.assertEqual(
                c.execute('SELECT count(*) FROM uhai.meteo_observation').fetchone(),
                (0,),
            )
            # An older, unambiguous reading gives the most recent resolvable position.
            add(c, ('NEW', '2026-08-01 11:00', '43.0', '29', '49'))
            fallback = run_import(c, CALL)
            self.assertEqual(
                (fallback['stations_inserted'], fallback['coordinate_conflicts']),
                (1, 1),
            )
            self.assertEqual(latitude(c, 'NEW'), 43.0)
            self.assertEqual(
                c.execute('SELECT count(*) FROM uhai.meteo_observation').fetchone(),
                (4,),
            )


if __name__ == '__main__':
    unittest.main()
