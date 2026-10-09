"""Run from repository root; uses only a disposable development database."""
import os
from pathlib import Path
import subprocess
import unittest
import uuid
import psycopg
from psycopg import sql

class Airqino2ImportTest(unittest.TestCase):
    def test_import(self):
        config = dict(host=os.getenv('PGHOST', '127.0.0.1'), port=os.getenv('PGPORT', '5432'), user=os.getenv('PGUSER', 'uhai'), password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')))
        name = 'uhai_aq2_test_' + uuid.uuid4().hex[:10]
        with psycopg.connect(dbname='uhai', autocommit=True, **config) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
            try:
                subprocess.run(['docker', 'compose', 'exec', '-T', 'db', 'psql', '-X', '-U', 'uhai', '-d', name], input=Path('database/init/01-schema.sql').read_text(), text=True, capture_output=True, check=True)
                with psycopg.connect(dbname=name, autocommit=True, **config) as c:
                    c.execute("INSERT INTO uhai.meteo_source(code,display_name) VALUES('CNR','CNR')")
                    c.execute("INSERT INTO uhai.meteo_network(fk_meteo_source,code,display_name) VALUES(1,'AQ','AirQino')")
                    c.execute("INSERT INTO uhai.meteo_station(fk_meteo_network,code,display_name,geom) VALUES(1,'SMART1','Existing',public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326))")
                    c.execute("""INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity) VALUES
                    ('SMART1','2026-08-01 12:00:00','43.4','11.8','32.2','55'),
                    ('SMART1','2026-08-01T12:00:00Z','43.4','11.8','32.2','55'),
                    ('UNKNOWN','2026-08-01 12:00:00','43.4','11.8','32','55'),
                    ('SMART1','2026-08-01 13:00:00','43.5','11.8','32','55'),
                    ('SMART1','2026-08-01 14:00:00','43.4','11.8','NaN','55'),
                    ('SMART1','invalid','43.4','11.8','32','55'),
                    ('SMART1','2026-08-01 12:00:00','43.4','11.8','33','55')""")
                    c.execute("SET timezone='Europe/Rome'")
                    call='SELECT * FROM staging.import_airqino2()'
                    self.assertEqual(c.execute(call).fetchone(),(7,4,3,1,1,1,2,1))
                    self.assertEqual(c.execute("SELECT temperature,humidity,registered_at,extract(hour FROM observed_at AT TIME ZONE 'UTC') FROM uhai.meteo_observation WHERE temperature=32.2 ORDER BY observed_at").fetchone(),(32.2,55,None,12))
                    self.assertEqual(c.execute(call).fetchone(),(3,0,0,0,0,0,2,1))
                    c.execute('UPDATE staging.meteo_airqino2 SET loaded=0')
                    self.assertEqual(c.execute(call).fetchone(),(7,4,0,4,0,2,2,1))
                    self.assertEqual(c.execute('SELECT code,display_name,public.ST_Y(geom) FROM uhai.meteo_station ORDER BY code').fetchall(),[('SMART1','Existing',43.5),('UNKNOWN','UNKNOWN',43.4)])
                    c.execute("INSERT INTO staging.meteo_airqino2(smart_id,timestamp_utc,latitude,longitude,temperature,humidity) VALUES ('BAD','2026-08-01 12:00:00','43.4','11.8','NaN','55'),('','2026-08-01 12:00:00','43.4','11.8','32','55')")
                    self.assertEqual(c.execute(call).fetchone(),(5,0,0,0,0,0,4,1))
                    self.assertEqual(c.execute("SELECT count(*) FROM uhai.meteo_station WHERE code IN ('BAD','')").fetchone(),(0,))
            finally:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))

if __name__ == '__main__':
    unittest.main()
