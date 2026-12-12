"""staging.import_sir() and the shared long-model rules, on a disposable
database (see sql_test_db.py). Run from the repository root."""

from pathlib import Path
import sys
import unittest

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sql_test_db import DisposableDatabase, long_rows, run_import, table_rows

UNITS = "('K','kelvin'),('%','percent'),('Pa','pascal'),('degree true','degree true'),('m/s','m/s'),('kg m-2','kg m-2'),('m','metre')"
VARIABLES = "('B12101',1),('B13003',2),('B10004',3),('B11001',4),('B11002',5),('B13011',6),('B13012',7)"
# pkid: variable, instant, value, level, timerange
OBSERVATIONS = '''
    (1,1,'2026-08-01Z',305.35,103,2000,ARRAY[254,0,0]),   -- 1 AIR_TEMP 32.2 °C
    (1,2,'2026-08-01Z',55,103,2000,ARRAY[254,0,0]),       -- 2 REL_HUMIDITY
    (1,1,'2026-08-02Z','NaN',103,2000,ARRAY[254,0,0]),    -- 3 invalid
    (1,1,'2026-08-03Z',300,103,10000,ARRAY[254,0,0]),     -- 4 unsupported context
    (1,3,'2026-08-01Z',100000,1,NULL,ARRAY[254,0,0]),     -- 5 ATM_PRESSURE 1000 hPa
    (1,4,'2026-08-01Z',0,103,10000,ARRAY[254,0,0]),       -- 6 WIND_DIRECTION 0
    (1,5,'2026-08-01Z',0,103,10000,ARRAY[254,0,0]),       -- 7 WIND_SPEED 0
    (1,6,'2026-08-01Z',0,1,NULL,ARRAY[1,0,900]),          -- 8 PRECIPITATION 0 mm
    (1,6,'2026-08-01 00:15Z',1.2,1,NULL,ARRAY[1,0,900]),  -- 9 PRECIPITATION
    (1,6,'2026-08-01 00:15Z',3,1,NULL,ARRAY[1,0,3600]),   -- 10 other accumulation period
    (1,7,'2026-08-01Z',-0.02,1,NULL,ARRAY[1,0,900])       -- 11 fresh snow: suspended
'''


def seed(conn):
    conn.execute(f'INSERT INTO staging.sir_unit(code,name) VALUES {UNITS}')
    conn.execute(
        f'INSERT INTO staging.sir_variable(code,fk_sir_unit) VALUES {VARIABLES}'
    )
    conn.execute(
        """INSERT INTO staging.sir_station(source,network,display_name,elevation,geom)
                    VALUES ('meteohub','sir-toscana','Test',250,public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326))"""
    )
    conn.execute(
        'INSERT INTO staging.sir_observation'
        '(fk_sir_station,fk_sir_variable,observed_at,value,level_type,level_value,timerange) VALUES '
        + OBSERVATIONS
    )


def loaded(conn):
    return dict(
        conn.execute('SELECT pkid, loaded FROM staging.sir_observation').fetchall()
    )


class SirImportTest(unittest.TestCase):
    def test_wide_source_rows_become_long_measurements(self):
        with DisposableDatabase('uhai_sir_test') as db, db.connect() as c:
            seed(c)
            first = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                first,
                dict(
                    rows_read=11,
                    rows_loaded=7,
                    rows_rejected=0,
                    measurements_inserted=7,
                    measurements_duplicate=0,
                    measurements_invalid=1,
                    measurements_conflict=0,
                    measurements_unsupported=3,
                    stations_inserted=1,
                    coordinates_updated=0,
                    coordinate_conflicts=0,
                ),
            )
            rows = long_rows(c)
            code = rows[0][0]
            self.assertTrue(code.startswith('SIR-'))
            values = {
                (variable, context, at): value
                for _, variable, context, at, value in rows
            }
            self.assertAlmostEqual(
                values[('AIR_TEMP', 'INSTANT_2M', '2026-08-01 00:00')], 32.2, places=10
            )
            self.assertEqual(
                values[('ATM_PRESSURE', 'INSTANT_SURFACE', '2026-08-01 00:00')], 1000
            )
            # Valid zeros are measurements; the 15-minute sum keeps its context.
            self.assertEqual(
                values[('WIND_DIRECTION', 'INSTANT_10M', '2026-08-01 00:00')], 0
            )
            self.assertEqual(
                values[('WIND_SPEED', 'INSTANT_10M', '2026-08-01 00:00')], 0
            )
            self.assertEqual(
                values[('PRECIPITATION', 'SUM_900S_SURFACE', '2026-08-01 00:00')], 0
            )
            self.assertEqual(
                values[('PRECIPITATION', 'SUM_900S_SURFACE', '2026-08-01 00:15')], 1.2
            )
            self.assertEqual(len(values), 7)
            self.assertEqual(
                c.execute(
                    'SELECT count(*) FROM uhai.meteo_observation WHERE registered_at IS NOT NULL'
                ).fetchone(),
                (0,),
            )
            self.assertEqual(
                c.execute(
                    'SELECT display_name, elevation FROM uhai.meteo_station'
                ).fetchone(),
                ('Test', 250),
            )
            self.assertEqual(
                loaded(c),
                {1: 1, 2: 1, 3: 0, 4: 0, 5: 1, 6: 1, 7: 1, 8: 1, 9: 1, 10: 0, 11: 0},
            )

            # A rerun only reads pending rows and inserts nothing.
            again = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                (
                    again['rows_read'],
                    again['measurements_inserted'],
                    again['measurements_invalid'],
                    again['measurements_unsupported'],
                ),
                (4, 0, 1, 3),
            )

            # Replay rereads every row and never touches staging, loaded included.
            before = table_rows(c, 'staging.sir_observation')
            replay = run_import(c, 'SELECT * FROM staging.import_sir(p_replay => true)')
            self.assertEqual(
                (
                    replay['rows_read'],
                    replay['rows_loaded'],
                    replay['measurements_inserted'],
                    replay['measurements_duplicate'],
                ),
                (11, 0, 0, 7),
            )
            self.assertEqual(before, table_rows(c, 'staging.sir_observation'))
            self.assertEqual(rows, long_rows(c))

            # A different value for an imported identity is a conflict: no
            # overwrite, and the row stays pending.
            c.execute(
                'UPDATE staging.sir_observation SET loaded=0, value=306 WHERE pkid=1'
            )
            conflict = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                (conflict['measurements_conflict'], conflict['rows_loaded']), (1, 0)
            )
            self.assertEqual(rows, long_rows(c))
            self.assertEqual(loaded(c)[1], 0)

    def test_unit_station_and_bound_failures(self):
        with DisposableDatabase('uhai_sir_test') as db, db.connect() as c:
            seed(c)
            # Wrong unit: invalid measurements, and no orphan station is left.
            c.execute("UPDATE staging.sir_unit SET code='C' WHERE code='K'")
            c.execute('DELETE FROM staging.sir_observation WHERE fk_sir_variable <> 1')
            result = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                (result['measurements_invalid'], result['stations_inserted']), (2, 0)
            )
            self.assertEqual(
                c.execute('SELECT count(*) FROM uhai.meteo_station').fetchone(), (0,)
            )
            c.execute("UPDATE staging.sir_unit SET code='K' WHERE code='C'")
            self.assertEqual(
                run_import(c, 'SELECT * FROM staging.import_sir()')[
                    'measurements_inserted'
                ],
                1,
            )

            # Changed station metadata: rows rejected for manual resolution.
            c.execute("UPDATE staging.sir_station SET display_name='Renamed'")
            c.execute('UPDATE staging.sir_observation SET loaded=0')
            rejected = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                (rejected['rows_rejected'], rejected['rows_loaded']), (2, 0)
            )

            # The database itself enforces each variable's plausibility bounds.
            with self.assertRaises(psycopg.errors.CheckViolation):
                c.execute(
                    '''INSERT INTO uhai.meteo_observation
                             (fk_meteo_station,fk_meteo_variable,fk_meteo_context,observed_at,value)
                             SELECT s.pkid, v.pkid, x.pkid, now(), 101 FROM uhai.meteo_station s,
                             uhai.meteo_variable v, uhai.meteo_context x
                             WHERE v.code='REL_HUMIDITY' AND x.code='INSTANT_2M' '''
                )

    def test_collocated_source_rows_repeat_or_conflict(self):
        with DisposableDatabase('uhai_sir_test') as db, db.connect() as c:
            seed(c)
            # A second staging station at the same point shares the synthetic code.
            c.execute(
                """INSERT INTO staging.sir_station(source,network,display_name,elevation,geom)
                         SELECT source,network,display_name,elevation,geom FROM staging.sir_station"""
            )
            c.execute('DELETE FROM staging.sir_observation WHERE pkid > 2')
            c.execute(
                '''INSERT INTO staging.sir_observation
                         (fk_sir_station,fk_sir_variable,observed_at,value,level_type,level_value,timerange)
                         SELECT 2,fk_sir_variable,observed_at,value + (fk_sir_variable - 1),
                                level_type,level_value,timerange FROM staging.sir_observation'''
            )
            # Identical AIR_TEMP repeated: inserted once; REL_HUMIDITY 55 vs 56: no row wins.
            result = run_import(c, 'SELECT * FROM staging.import_sir()')
            self.assertEqual(
                (
                    result['measurements_inserted'],
                    result['measurements_duplicate'],
                    result['measurements_conflict'],
                    result['rows_loaded'],
                    result['stations_inserted'],
                ),
                (1, 1, 2, 2, 1),
            )
            self.assertEqual([r[1] for r in long_rows(c)], ['AIR_TEMP'])

    def test_fixed_data_loaded_by_init(self):
        with DisposableDatabase('uhai_sir_test') as db, db.connect() as c:
            self.assertEqual(
                c.execute('SELECT count(*) FROM uhai.meteo_variable').fetchone(), (6,)
            )
            self.assertEqual(
                c.execute('SELECT count(*) FROM uhai.meteo_context').fetchone(), (7,)
            )
            networks = c.execute(
                '''SELECT src.code, n.code FROM uhai.meteo_network n
                                    JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
                                    ORDER BY src.code'''
            ).fetchall()
            self.assertEqual(
                networks,
                [('CNR', 'AQ'), ('ITIS', 'ITIS'), ('MH', 'SIR'), ('SKYTEL', 'STA')],
            )

    def test_import_requires_its_network(self):
        with DisposableDatabase('uhai_sir_test') as db, db.connect() as c:
            c.execute("DELETE FROM uhai.meteo_network WHERE code = 'SIR'")
            with self.assertRaises(psycopg.errors.RaiseException):
                c.execute('SELECT * FROM staging.import_sir()')


if __name__ == '__main__':
    unittest.main()
