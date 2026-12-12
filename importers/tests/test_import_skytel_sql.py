"""staging.import_skytel() on a disposable database (see sql_test_db.py).
Run from the repository root."""

from pathlib import Path
import sys
import unittest

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sql_test_db import DisposableDatabase, long_rows, run_import, table_rows

CALL = 'SELECT * FROM staging.import_skytel()'
REPLAY = 'SELECT * FROM staging.import_skytel(p_replay => true)'


class SkytelImportTest(unittest.TestCase):
    def test_import(self):
        with DisposableDatabase('uhai_skytel_test') as db, db.connect() as c:
            # Provider SKYTEL / network STA come from database/init/03-data.sql.
            c.execute(
                """INSERT INTO staging.meteo_skytel(station,observedat,humidity,temperature,lat,lon) VALUES
                ('IARAREZZ2','2026-08-01T12:00:00Z','55','32.2','43.471638','11.8599615'),
                ('IARAREZZ2','2026-08-01T12:00:00Z','55','32.2','43.471638','11.8599615'),       -- identical repetition
                ('IARAREZZ2','2026-08-01T13:00:00Z','56','31.5','43.47163773','11.85996151'),    -- latest: precision variant
                ('IARAREZZ2','2026-08-01T14:00:00Z','0.0','0.0','43.5','11.9'),                  -- 0/0 placeholder
                ('IARAREZZ2','2026-08-01T11:00:00Z','0','25','43.471638','11.8599615'),          -- single zero: valid
                ('IARAREZZ2','2026-08-01T10:00:00Z','abc','24','43.471638','11.8599615'),        -- invalid humidity only
                ('IARAREZZ2','2026-08-01T09:00:00Z','','0','43.471638','11.8599615'),            -- zero, humidity absent: valid
                ('IARAREZZ2','invalid','50','20','43.471638','11.8599615'),                     -- rejected row
                ('ITOSCANA327','2026-08-01T12:00:00Z','60','30','43.503307','11.863905'),
                ('IOTHER1','2026-08-01T12:00:00Z','60','30','43.4','11.8')                      -- unlabelled station"""
            )
            c.execute("SET timezone = 'Europe/Rome'")
            first = run_import(c, CALL)
            self.assertEqual(
                first,
                dict(
                    rows_read=10,
                    rows_loaded=7,
                    rows_rejected=2,
                    measurements_inserted=12,
                    measurements_duplicate=2,
                    measurements_invalid=1,
                    measurements_conflict=0,
                    measurements_unsupported=0,
                    stations_inserted=3,
                    coordinates_updated=0,
                    coordinate_conflicts=0,
                ),
            )
            rows = long_rows(c)
            self.assertIn(
                (
                    'IARAREZZ2',
                    'AIR_TEMP',
                    'INSTANT_UNKNOWN_LEVEL',
                    '2026-08-01 12:00',
                    32.2,
                ),
                rows,
            )
            self.assertIn(
                (
                    'IARAREZZ2',
                    'REL_HUMIDITY',
                    'INSTANT_UNKNOWN_LEVEL',
                    '2026-08-01 11:00',
                    0.0,
                ),
                rows,
            )
            self.assertIn(
                (
                    'IARAREZZ2',
                    'AIR_TEMP',
                    'INSTANT_UNKNOWN_LEVEL',
                    '2026-08-01 09:00',
                    0.0,
                ),
                rows,
            )
            self.assertNotIn('2026-08-01 14:00', [r[3] for r in rows])
            # Position from the most recent admissible reading (the placeholder is not one).
            self.assertEqual(
                c.execute(
                    '''SELECT code, display_name, public.ST_X(geom), public.ST_Y(geom)
                                          FROM uhai.meteo_station ORDER BY code'''
                ).fetchall(),
                [
                    (
                        'IARAREZZ2',
                        'SkyTel - Via Fiorentina 218/A, Arezzo',
                        11.85996151,
                        43.47163773,
                    ),
                    ('IOTHER1', 'IOTHER1', 11.8, 43.4),
                    ('ITOSCANA327', 'Località Stroppiello', 11.863905, 43.503307),
                ],
            )

            again = run_import(c, CALL)
            self.assertEqual(
                (
                    again['rows_read'],
                    again['rows_rejected'],
                    again['measurements_inserted'],
                ),
                (3, 2, 0),
            )

            before = table_rows(c, 'staging.meteo_skytel')
            replay = run_import(c, REPLAY)
            self.assertEqual(
                (
                    replay['rows_read'],
                    replay['rows_loaded'],
                    replay['measurements_inserted'],
                    replay['coordinates_updated'],
                ),
                (10, 0, 0, 0),
            )
            self.assertEqual(before, table_rows(c, 'staging.meteo_skytel'))
            self.assertEqual(rows, long_rows(c))

    def test_conflicts_and_positions(self):
        with DisposableDatabase('uhai_skytel_test') as db, db.connect() as c:
            c.execute(
                """INSERT INTO staging.meteo_skytel(station,observedat,humidity,temperature,lat,lon) VALUES
                ('IARAREZZ2','2026-08-01T11:00:00Z','50','30','43.48','11.86'),     -- admissible: position source
                ('IARAREZZ2','2026-08-01T12:00:00Z','55','32.2','43.47','11.85'),   -- temperatures disagree:
                ('IARAREZZ2','2026-08-01T12:00:00Z','55','32.3','43.47','11.85'),   --   no row wins, not admissible
                ('IARAREZZ2','2026-08-01T13:00:00Z','50','30','43.49','11.87'),     -- latest instant, discordant
                ('IARAREZZ2','2026-08-01T13:00:00Z','50','30','43.50','11.88'),     --   coordinates, equal values
                ('IONLY1','2026-08-01T12:00:00Z','50','30','43.4','11.8'),          -- no resolvable position:
                ('IONLY1','2026-08-01T12:00:00Z','50','30','43.5','11.9')           --   station not created"""
            )
            first = run_import(c, CALL)
            self.assertEqual(
                first,
                dict(
                    rows_read=7,
                    rows_loaded=3,
                    rows_rejected=0,
                    measurements_inserted=5,
                    measurements_duplicate=3,
                    measurements_invalid=0,
                    measurements_conflict=6,
                    measurements_unsupported=0,
                    stations_inserted=1,
                    coordinates_updated=0,
                    coordinate_conflicts=2,
                ),
            )
            self.assertEqual(
                c.execute(
                    'SELECT code, public.ST_X(geom), public.ST_Y(geom) FROM uhai.meteo_station'
                ).fetchall(),
                [('IARAREZZ2', 11.86, 43.48)],
            )
            self.assertNotIn(
                (
                    'IARAREZZ2',
                    'AIR_TEMP',
                    'INSTANT_UNKNOWN_LEVEL',
                    '2026-08-01 12:00',
                    32.2,
                ),
                long_rows(c),
            )
            self.assertEqual(
                c.execute(
                    'SELECT count(*) FROM staging.meteo_skytel WHERE loaded = 0'
                ).fetchone()[0],
                4,
            )

            # A new source row disagreeing with a stored value is a conflict, never
            # an overwrite; the 11:00 reading is no longer admissible, so no
            # position resolves and the existing geometry is kept.
            rows = long_rows(c)
            c.execute(
                """INSERT INTO staging.meteo_skytel(station,observedat,humidity,temperature,lat,lon) VALUES
                ('IARAREZZ2','2026-08-01T11:00:00Z','50','31','43.48','11.86')"""
            )
            second = run_import(c, CALL)
            self.assertEqual(
                second,
                dict(
                    rows_read=5,
                    rows_loaded=0,
                    rows_rejected=0,
                    measurements_inserted=0,
                    measurements_duplicate=3,
                    measurements_invalid=0,
                    measurements_conflict=7,
                    measurements_unsupported=0,
                    stations_inserted=0,
                    coordinates_updated=0,
                    coordinate_conflicts=2,
                ),
            )
            self.assertEqual(rows, long_rows(c))
            self.assertEqual(
                c.execute(
                    'SELECT public.ST_X(geom), public.ST_Y(geom) FROM uhai.meteo_station'
                ).fetchall(),
                [(11.86, 43.48)],
            )

    def test_import_requires_its_network(self):
        with DisposableDatabase('uhai_skytel_test') as db, db.connect() as c:
            c.execute("DELETE FROM uhai.meteo_network WHERE code = 'STA'")
            with self.assertRaises(psycopg.errors.RaiseException):
                c.execute(CALL)


if __name__ == '__main__':
    unittest.main()
