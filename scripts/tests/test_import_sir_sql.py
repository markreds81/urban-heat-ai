"""Integration test: run from repository root with development Docker DB available.
Uses and drops a disposable database; never imports into the real database.
"""
from pathlib import Path
import subprocess, uuid, os, unittest
import psycopg
from psycopg import sql
base=psycopg.conninfo.make_conninfo(host=os.getenv('PGHOST','127.0.0.1'), dbname='uhai', user=os.getenv('PGUSER','uhai'), password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')), port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')))

class SirImportTest(unittest.TestCase):
 def test_import_semantics(self):
  name='uhai_sir_test_'+uuid.uuid4().hex[:10]
  with psycopg.connect(base,autocommit=True) as admin:
   admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
   try:
    subprocess.run(['docker','compose','exec','-T','db','psql','-X','-U','uhai','-d',name],input=Path('database/init/01-schema.sql').read_text(),text=True,capture_output=True,check=True)
    with psycopg.connect(base.replace('dbname=uhai','dbname='+name),autocommit=True) as c:
     c.execute("INSERT INTO staging.sir_unit(code,name) VALUES ('K','kelvin'),('%','percent')")
     c.execute("INSERT INTO staging.sir_variable(code,fk_sir_unit) VALUES ('B12101',1),('B13003',2),('B10004',1)")
     c.execute("INSERT INTO staging.sir_station(source,network,display_name,geom) VALUES ('meteohub','sir-toscana','Test',public.ST_SetSRID(public.ST_MakePoint(11.8,43.4),4326))")
     c.execute("""INSERT INTO staging.sir_observation(fk_sir_station,fk_sir_variable,observed_at,value,level_type,level_value,timerange) VALUES
     (1,1,'2026-08-01Z',305.35,103,2000,ARRAY[254,0,0]),
     (1,2,'2026-08-01Z',55,103,2000,ARRAY[254,0,0]),
     (1,1,'2026-08-02Z','NaN',103,2000,ARRAY[254,0,0]),
     (1,1,'2026-08-03Z',300,103,10000,ARRAY[254,0,0]),
     (1,3,'2026-08-01Z',100000,103,2000,ARRAY[254,0,0])""")
     assert c.execute('SELECT * FROM staging.import_sir()').fetchone()==(5,2,3,1,1,1,0)
     t,h,registered=c.execute('SELECT temperature,humidity,registered_at FROM uhai.meteo_observation').fetchone()
     assert abs(t-32.2)<1e-10 and h==55 and registered is None
     assert c.execute('SELECT * FROM staging.import_sir()').fetchone()==(3,0,3,0,0,0,0)
     c.execute('UPDATE staging.sir_observation SET loaded=0')
     assert c.execute('SELECT * FROM staging.import_sir()').fetchone()==(5,2,3,0,0,0,2)
     c.execute('UPDATE staging.sir_observation SET loaded=0,value=306 WHERE pkid=1')
     assert c.execute('SELECT * FROM staging.import_sir()').fetchone()==(4,0,4,0,0,0,0)
     assert c.execute('SELECT loaded FROM staging.sir_observation WHERE pkid=1').fetchone()==(0,)
     assert c.execute('SELECT temperature FROM uhai.meteo_observation').fetchone()[0]==t
     # Invalid humidity and invalid unit are retained; no partial station is created.
     c.execute("UPDATE staging.sir_observation SET value=101,loaded=0 WHERE pkid=2")
     c.execute("UPDATE staging.sir_unit SET code='C' WHERE pkid=1")
     assert c.execute('SELECT * FROM staging.import_sir()').fetchone()==(5,0,5,0,0,0,0)
     print('PASS fresh init, K conversion, field merge, invalid values/units, contexts, unsupported variables, rerun, loaded reset, conflicts.')
   finally:
    admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))

if __name__ == '__main__':
 unittest.main()
