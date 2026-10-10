"""scripts/transition_meteo_long.py against a disposable database rebuilt in
the former wide shape (2026-10-09), with synthetic staging data. Run from the
repository root; never touches the real database."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sql_test_db import DisposableDatabase, long_rows, table_rows
import transition_meteo_long

WIDE_SHAPE = '''
DROP TABLE uhai.meteo_observation;
DROP TABLE uhai.meteo_variable;
DROP TABLE uhai.meteo_context;
DROP FUNCTION uhai.check_meteo_observation_value();
CREATE SEQUENCE uhai.meteo_observation_seq AS int8;
CREATE TABLE uhai.meteo_observation (
    pkid int8 PRIMARY KEY DEFAULT nextval('uhai.meteo_observation_seq'),
    fk_meteo_station int4 NOT NULL REFERENCES uhai.meteo_station(pkid),
    observed_at timestamptz NOT NULL,
    registered_at timestamptz,
    temperature double precision,
    humidity double precision,
    CONSTRAINT uq_meteo_observation UNIQUE(fk_meteo_station,observed_at));
ALTER SEQUENCE uhai.meteo_observation_seq OWNED BY uhai.meteo_observation.pkid;
CREATE FUNCTION staging.import_sir() RETURNS int LANGUAGE sql AS 'SELECT 1';
CREATE FUNCTION staging.import_airqino(text, text, boolean) RETURNS int LANGUAGE sql AS 'SELECT 1';
'''

DATA = '''
INSERT INTO uhai.meteo_source(code,display_name) VALUES ('MH','MeteoHub'),('ITIS','ITIS G. Galileo Arezzo'),('CNR','CNR');
INSERT INTO uhai.meteo_network(fk_meteo_source,code,display_name)
    SELECT pkid, CASE code WHEN 'MH' THEN 'SIR' WHEN 'ITIS' THEN 'ITIS' ELSE 'AQ' END, 'net' FROM uhai.meteo_source;
INSERT INTO staging.sir_unit(code,name) VALUES ('K','kelvin'),('%','percent'),('m/s','m/s');
INSERT INTO staging.sir_variable(code,fk_sir_unit) VALUES ('B12101',1),('B13003',2),('B11002',3);
INSERT INTO staging.sir_station(source,network,display_name,geom)
    VALUES ('meteohub','sir-toscana','Sir',public.ST_SetSRID(public.ST_MakePoint(11.5,43.5),4326));
INSERT INTO staging.sir_observation(fk_sir_station,fk_sir_variable,observed_at,value,level_type,level_value,timerange,loaded) VALUES
    (1,1,'2026-08-01 00:00Z',305.35,103,2000,ARRAY[254,0,0],1),
    (1,2,'2026-08-01 00:00Z',55,103,2000,ARRAY[254,0,0],1),
    (1,3,'2026-08-01 00:00Z',3,103,10000,ARRAY[254,0,0],0);
INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom)
    SELECT n.pkid, 'SIR-' || md5(encode(public.ST_AsEWKB(public.ST_SetSRID(public.ST_MakePoint(11.5,43.5),4326),'XDR'),'hex')),
           'Sir', public.ST_SetSRID(public.ST_MakePoint(11.5,43.5),4326)
    FROM uhai.meteo_network n WHERE n.code = 'SIR';
INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom)
    SELECT n.pkid, 'ITIS', 'ITIS G. Galileo Arezzo', public.ST_SetSRID(public.ST_MakePoint(11.8733125,43.4648125),4326)
    FROM uhai.meteo_network n WHERE n.code = 'ITIS';
INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom)
    SELECT n.pkid, 'SMART1', 'SMART1', public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326)
    FROM uhai.meteo_network n WHERE n.code = 'AQ';
INSERT INTO staging.meteo_itis(dataora,outtemp,outhumidity,loaded) VALUES ('2026-08-01 12:00:00','30','40',1);
INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity,loaded) VALUES
    ('SMART1','2026-08-01 12:00:00','43.4','11.8','36.2','35.7',1),
    ('SMART1','2026-08-01 12:00:00','43.4','11.8','36','36',0),
    ('SMART1','2026-08-01 13:00:00','43.4','11.8','30','NaN',0);
-- The wide import kept the first of two disagreeing AirQino rows.
INSERT INTO uhai.meteo_observation(fk_meteo_station,observed_at,temperature,humidity)
    SELECT s.pkid, t, temperature, humidity FROM uhai.meteo_station s JOIN (VALUES
        ('ITIS', timestamptz '2026-08-01 10:00Z', 30::float8, 40::float8),
        ('SMART1', '2026-08-01 12:00Z', 36.2, 35.7)) v(code, t, temperature, humidity) ON v.code = s.code
    UNION ALL
    SELECT s.pkid, '2026-08-01 00:00Z', 305.35::float8 - 273.15::float8, 55 FROM uhai.meteo_station s WHERE s.code LIKE 'SIR-%';
'''

STAGING = ('staging.sir_observation', 'staging.meteo_itis', 'staging.meteo_airqino2', 'staging.meteo_airqino')


class TransitionTest(unittest.TestCase):
    def _run(self, db, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            backup = Path(tmp) / 'backup.dump'
            backup.write_text('synthetic backup')
            with mock.patch.dict(os.environ, {'PGDATABASE': db.name}):
                return transition_meteo_long.main(
                    ['--expect-database', db.name, '--report-dir', str(Path(tmp) / 'reports'),
                     '--backup-file', str(backup), *extra])

    def _wide_database(self, db):
        with db.connect() as c:
            c.execute(WIDE_SHAPE)
            c.execute(DATA)

    def test_commit_rebuilds_long_observations_from_staging(self):
        with DisposableDatabase('uhai_transition_test') as db:
            self._wide_database(db)
            with db.connect() as c:
                staging_before = {t: table_rows(c, t) for t in STAGING}
                stations_before = table_rows(c, 'uhai.meteo_station')
            self.assertEqual(self._run(db, '--commit'), 0)
            with db.connect() as c:
                rows = long_rows(c)
                sir = next(r[0] for r in rows if r[0].startswith('SIR-'))
                self.assertEqual(rows, [
                    ('ITIS', 'AIR_TEMP', 'INSTANT_UNKNOWN_LEVEL', '2026-08-01 10:00', 30.0),
                    ('ITIS', 'REL_HUMIDITY', 'INSTANT_UNKNOWN_LEVEL', '2026-08-01 10:00', 40.0),
                    (sir, 'AIR_TEMP', 'INSTANT_2M', '2026-08-01 00:00', 305.35 - 273.15),
                    (sir, 'REL_HUMIDITY', 'INSTANT_2M', '2026-08-01 00:00', 55.0),
                    (sir, 'WIND_SPEED', 'INSTANT_10M', '2026-08-01 00:00', 3.0),
                    # 12:00 rows disagree in the source: no value is chosen.
                    # 13:00 temperature is new: its NaN humidity no longer
                    # discards the whole reading.
                    ('SMART1', 'AIR_TEMP', 'INSTANT_UNKNOWN_LEVEL', '2026-08-01 13:00', 30.0),
                ])
                self.assertEqual({t: table_rows(c, t) for t in STAGING}, staging_before)
                self.assertEqual(table_rows(c, 'uhai.meteo_station'), stations_before)
                self.assertIsNone(c.execute("SELECT to_regprocedure('staging.import_airqino(text,text,boolean)')")
                                  .fetchone()[0])
            # Already transitioned: refused, nothing changes.
            self.assertEqual(self._run(db, '--commit'), 1)

    def test_unexplained_difference_rolls_back(self):
        with DisposableDatabase('uhai_transition_test') as db:
            self._wide_database(db)
            with db.connect() as c:
                c.execute("UPDATE uhai.meteo_observation SET temperature = 31 WHERE temperature = 30")
            self.assertEqual(self._run(db, '--commit'), 1)
            with db.connect() as c:
                self.assertEqual(c.execute('SELECT count(temperature) FROM uhai.meteo_observation').fetchone(), (3,))
                self.assertIsNone(c.execute("SELECT to_regclass('uhai.meteo_variable')").fetchone()[0])

    def test_rehearsal_and_wrong_database_change_nothing(self):
        with DisposableDatabase('uhai_transition_test') as db:
            self._wide_database(db)
            self.assertEqual(self._run(db), 0)  # rehearsal: rolled back
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'PGDATABASE': db.name}):
                self.assertEqual(transition_meteo_long.main(
                    ['--expect-database', 'uhai_other', '--report-dir', tmp]), 1)
            with db.connect() as c:
                self.assertEqual(c.execute('SELECT count(*) FROM uhai.meteo_observation').fetchone(), (3,))
                self.assertIsNone(c.execute("SELECT to_regclass('uhai.meteo_variable')").fetchone()[0])


if __name__ == '__main__':
    unittest.main()
