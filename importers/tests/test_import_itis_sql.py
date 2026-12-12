"""staging.import_itis() on a disposable database (see sql_test_db.py).
Run from the repository root."""

from pathlib import Path
import sys
import unittest

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sql_test_db import DisposableDatabase, long_rows, run_import, table_rows

CALL = "SELECT * FROM staging.import_itis(11.8,43.4,'Europe/Rome','%',true)"
REPLAY = (
    "SELECT * FROM staging.import_itis(11.8,43.4,'Europe/Rome','%',true,p_replay=>true)"
)


class ItisImportTest(unittest.TestCase):
    def test_import(self):
        with DisposableDatabase('uhai_itis_test') as db, db.connect() as c:
            c.execute(
                """INSERT INTO staging.meteo_itis(dataora,outtemp,outhumidity,pressure,solarrad) VALUES
                ('2026-08-01 12:00:00','32.2','NULL','1010.5','NULL'),   -- temperature only
                ('2026-08-01 12:00:00','32.2','55',NULL,NULL),           -- identical repetition + humidity
                ('2026-08-01 13:00:00','NaN','55',NULL,NULL),            -- invalid temperature, valid humidity
                ('invalid','32','55',NULL,NULL),                        -- rejected row
                ('2026-03-29 02:30:00','32','55',NULL,NULL),            -- nonexistent local time
                ('2026-10-25 02:30:00','32','55',NULL,NULL),            -- ambiguous local time
                ('2026-08-01 14:00:00','NULL','',NULL,NULL),            -- nothing to import
                ('2026-08-01 15:00:00','0','0',NULL,NULL)               -- valid zeros"""
            )
            c.execute("SET timezone = 'America/New_York'")
            first = run_import(c, CALL)
            self.assertEqual(
                first,
                dict(
                    rows_read=8,
                    rows_loaded=3,
                    rows_rejected=4,
                    measurements_inserted=5,
                    measurements_duplicate=1,
                    measurements_invalid=1,
                    measurements_conflict=0,
                    measurements_unsupported=1,
                    stations_inserted=1,
                    coordinates_updated=0,
                    coordinate_conflicts=0,
                ),
            )
            # Europe/Rome summer time: 12:00 local is 10:00 UTC. dataora is the
            # measurement instant (data owner): instantaneous, height unknown.
            self.assertEqual(
                long_rows(c),
                [
                    (
                        'ITIS',
                        'AIR_TEMP',
                        'INSTANT_UNKNOWN_LEVEL',
                        '2026-08-01 10:00',
                        32.2,
                    ),
                    (
                        'ITIS',
                        'AIR_TEMP',
                        'INSTANT_UNKNOWN_LEVEL',
                        '2026-08-01 13:00',
                        0.0,
                    ),
                    (
                        'ITIS',
                        'REL_HUMIDITY',
                        'INSTANT_UNKNOWN_LEVEL',
                        '2026-08-01 10:00',
                        55.0,
                    ),
                    (
                        'ITIS',
                        'REL_HUMIDITY',
                        'INSTANT_UNKNOWN_LEVEL',
                        '2026-08-01 11:00',
                        55.0,
                    ),
                    (
                        'ITIS',
                        'REL_HUMIDITY',
                        'INSTANT_UNKNOWN_LEVEL',
                        '2026-08-01 13:00',
                        0.0,
                    ),
                ],
            )
            # The NaN row stays pending although its humidity was imported:
            # its failed temperature is never made unrecoverable.
            pending = c.execute(
                'SELECT dataora FROM staging.meteo_itis WHERE loaded = 0 ORDER BY 1'
            ).fetchall()
            self.assertEqual(
                [row[0] for row in pending],
                [
                    '2026-03-29 02:30:00',
                    '2026-08-01 13:00:00',
                    '2026-08-01 14:00:00',
                    '2026-10-25 02:30:00',
                    'invalid',
                ],
            )

            again = run_import(c, CALL)
            self.assertEqual(
                (
                    again['rows_read'],
                    again['measurements_inserted'],
                    again['measurements_duplicate'],
                    again['measurements_invalid'],
                ),
                (5, 0, 1, 1),
            )

            before = table_rows(c, 'staging.meteo_itis')
            replay = run_import(c, REPLAY)
            self.assertEqual(
                (
                    replay['rows_read'],
                    replay['rows_loaded'],
                    replay['measurements_inserted'],
                ),
                (8, 0, 0),
            )
            self.assertEqual(before, table_rows(c, 'staging.meteo_itis'))

            # A different temperature for an imported instant is a conflict.
            c.execute(
                "INSERT INTO staging.meteo_itis(dataora,outtemp,outhumidity) VALUES ('2026-08-01 15:00:00','1','0')"
            )
            conflict = run_import(c, CALL)
            self.assertEqual(
                (conflict['measurements_conflict'], conflict['measurements_duplicate']),
                (1, 2),
            )
            self.assertIn(
                ('ITIS', 'AIR_TEMP', 'INSTANT_UNKNOWN_LEVEL', '2026-08-01 13:00', 0.0),
                long_rows(c),
            )

            with self.assertRaises(psycopg.errors.RaiseException):
                c.execute(
                    "SELECT * FROM staging.import_itis(11.8,43.4,'Europe/Rome','%',false)"
                )
            with self.assertRaises(
                psycopg.errors.RaiseException
            ):  # coordinate conflict
                c.execute(
                    "SELECT * FROM staging.import_itis(11.9,43.4,'Europe/Rome','%',true)"
                )


if __name__ == '__main__':
    unittest.main()
