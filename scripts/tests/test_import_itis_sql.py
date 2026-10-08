"""Run from repository root; uses only a disposable development database."""
import os
from pathlib import Path
import subprocess
import unittest
import uuid
import psycopg
from psycopg import sql

class ItisImportTest(unittest.TestCase):
    def test_import(self):
        config = dict(host=os.getenv('PGHOST', '127.0.0.1'), port=os.getenv('PGPORT', '5432'), user=os.getenv('PGUSER', 'uhai'), password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')))
        name = 'uhai_itis_test_' + uuid.uuid4().hex[:10]
        with psycopg.connect(dbname='uhai', autocommit=True, **config) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
            try:
                subprocess.run(['docker', 'compose', 'exec', '-T', 'db', 'psql', '-X', '-U', 'uhai', '-d', name], input=Path('database/init/01-schema.sql').read_text(), text=True, capture_output=True, check=True)
                with psycopg.connect(dbname=name, autocommit=True, **config) as c:
                    c.execute("""INSERT INTO staging.meteo_itis(dataora,outtemp,outhumidity) VALUES
                    ('2026-08-01 12:00:00','32.2','NULL'),
                    ('2026-08-01 12:00:00','32.2','55'),
                    ('2026-08-01 12:00:00','32.2','55'),
                    ('2026-08-01 13:00:00','NaN','55'),
                    ('invalid','32','55'),
                    ('2026-03-29 02:30:00','32','55'),
                    ('2026-10-25 02:30:00','32','55'),
                    ('2026-08-01 12:00:00','33','55')""")
                    call = "SELECT * FROM staging.import_itis(11.8,43.4,'Europe/Rome','%',true)"
                    self.assertEqual(c.execute(call).fetchone(), (8,3,5,1,1,1,1))
                    self.assertEqual(c.execute("SELECT temperature,humidity,registered_at,extract(hour FROM observed_at AT TIME ZONE 'UTC') FROM uhai.meteo_observation").fetchone(), (32.2,55,None,10))
                    self.assertEqual(c.execute(call).fetchone(), (5,0,5,0,0,0,0))
                    c.execute('UPDATE staging.meteo_itis SET loaded=0')
                    self.assertEqual(c.execute(call).fetchone(), (8,3,5,0,0,0,3))
                    with self.assertRaises(psycopg.errors.RaiseException):
                        c.execute("SELECT * FROM staging.import_itis(11.8,43.4,'Europe/Rome','%',false)")
            finally:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))

if __name__ == '__main__':
    unittest.main()
