"""Catalog tests and isolated PostgreSQL migration/import regression tests."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from import_meteohub import import_file, parse_record
from meteo_catalog import DEFAULT_CATALOG, load_catalog, sync_existing_variables
from test_import_meteohub import record


class CatalogTests(unittest.TestCase):
    def test_authoritative_units_and_fxy(self):
        catalog = load_catalog()
        self.assertEqual((catalog.require('B12101').fxy, catalog.require('B12101').unit.code), ('012101', 'K'))
        self.assertEqual((catalog.require('B10004').fxy, catalog.require('B10004').unit.code), ('010004', 'Pa'))
        self.assertEqual(catalog.require('B13011').unit.code, 'kg m-2')
        self.assertEqual(catalog.require('B13012').unit.code, 'm')

    def test_unsupported_code_including_null_fails(self):
        for value in [305.35, None]:
            data = record()
            data['data'][1]['vars'] = {'B99999': {'v': value}}
            with self.assertRaisesRegex(ValueError, 'unsupported WMO descriptor'):
                parse_record(data)

    def test_bad_catalog_rejected(self):
        data = json.loads(DEFAULT_CATALOG.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'catalog.json'
            bad = copy.deepcopy(data)
            bad['descriptors']['B12101']['fxy'] = '010004'
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, 'FXY mismatch'):
                load_catalog(path)
            bad = copy.deepcopy(data)
            bad['descriptors']['B12101']['unit'] = 'unknown'
            path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, 'source/unit'):
                load_catalog(path)
            path.write_text('{"schema_version":1,"schema_version":1}')
            with self.assertRaisesRegex(ValueError, 'duplicate key'):
                load_catalog(path)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'requires local development PostgreSQL')
class MigrationAndImportTests(unittest.TestCase):
    def test_migration_backfill_and_import_preserve_values(self):
        import psycopg
        from psycopg import sql
        options = dict(host=os.getenv('PGHOST', '127.0.0.1'),
                       port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
                       user=os.getenv('PGUSER', 'uhai'),
                       password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
                       autocommit=True)
        database = 'uhai_units_test_' + uuid.uuid4().hex
        root = Path(__file__).resolve().parents[2]
        catalog = load_catalog()
        with psycopg.connect(dbname=os.getenv('PGDATABASE', 'uhai'), **options) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)))
            try:
                with psycopg.connect(dbname=database, **options) as conn:
                    conn.execute('CREATE EXTENSION postgis')
                    for filename in ['20-meteo.sql', '30-meteo-context.sql']:
                        conn.execute(legacy_staging_sql((root / 'backend/tests/fixtures/legacy_sql' / filename).read_text()))
                    # Legacy IDs and observations must survive migration and backfill unchanged.
                    conn.execute("INSERT INTO staging.sir_variable (code) VALUES ('B12101'), ('B10004')")
                    conn.execute("INSERT INTO staging.sir_variable (code,name,unit) VALUES ('local', 'Legacy local', 'custom-unit')")
                    station_id = conn.execute("""INSERT INTO staging.sir_station (source,network,display_name,geom)
                        VALUES ('test','test','Historical',ST_SetSRID(ST_MakePoint(11,43),4326)) RETURNING pkid""").fetchone()[0]
                    variable_id = conn.execute("SELECT pkid FROM staging.sir_variable WHERE code='B12101'").fetchone()[0]
                    conn.execute("""INSERT INTO staging.sir_observation
                        (fk_sir_station,fk_sir_variable,observed_at,value)
                        VALUES (%s,%s,'2026-01-01T00:00:00Z',305.35)""", (station_id,variable_id))
                    before = conn.execute('SELECT * FROM staging.sir_observation ORDER BY pkid').fetchall()
                    ids = conn.execute('SELECT pkid,code FROM staging.sir_variable ORDER BY pkid').fetchall()
                    conn.execute(legacy_staging_sql((root / 'backend/tests/fixtures/legacy_sql/40-meteo-units.sql').read_text()))
                    self.assertEqual(conn.execute("""SELECT u.code FROM staging.sir_variable v
                        JOIN staging.sir_unit u ON u.pkid=v.fk_sir_unit WHERE v.code='local'""").fetchone()[0], 'custom-unit')
                    # Unknown legacy variables block automatic backfill, without partial updates.
                    with self.assertRaisesRegex(ValueError, 'unsupported WMO descriptor'):
                        sync_existing_variables(conn, catalog)
                    self.assertIsNone(conn.execute("SELECT fk_sir_unit FROM staging.sir_variable WHERE code='B12101'").fetchone()[0])
                    conn.execute("DELETE FROM staging.sir_variable WHERE code='local'")
                    result = sync_existing_variables(conn, catalog)
                    self.assertEqual(result['variables_updated'], 2)
                    self.assertEqual(result['units_inserted'], 2)
                    self.assertEqual(sync_existing_variables(conn,catalog)['variables_updated'], 0)
                    self.assertEqual(conn.execute('SELECT * FROM staging.sir_observation ORDER BY pkid').fetchall(), before)
                    self.assertEqual(conn.execute('SELECT pkid,code FROM staging.sir_variable ORDER BY pkid').fetchall(), ids[:2])
                    self.assertEqual(conn.execute('SELECT code,wmo_fxy FROM staging.sir_variable ORDER BY code').fetchall(),
                                     [('B10004','010004'),('B12101','012101')])
                    with tempfile.TemporaryDirectory() as tmp:
                        path=Path(tmp)/'sample.jsonl'
                        sample=record()
                        sample['data'][1]['vars']={'B12101':{'v':305.35},'B10004':{'v':101325},'B13003':{'v':55}}
                        path.write_text(json.dumps(sample))
                        result=import_file(conn,path,catalog)
                        self.assertEqual(result['observations_inserted'],3)
                        self.assertEqual(result['variables_inserted'],1)
                        self.assertEqual(result['units_inserted'],1)
                        values=conn.execute("""SELECT v.code,o.value,u.code FROM staging.sir_observation o
                            JOIN staging.sir_variable v ON v.pkid=o.fk_sir_variable
                            JOIN staging.sir_unit u ON u.pkid=v.fk_sir_unit
                            JOIN staging.sir_station s ON s.pkid=o.fk_sir_station
                            WHERE s.network='uhai-import-test' ORDER BY v.code""").fetchall()
                        self.assertEqual(values,[('B10004',101325,'Pa'),('B12101',305.35,'K'),('B13003',55,'%')])
                        result=import_file(conn,path,catalog)
                        self.assertEqual(result['observations_inserted'],0)
                        self.assertEqual(result['units_inserted'],0)
                        self.assertEqual(result['variables_inserted'],0)
                        # Reject incompatible unit associations rather than relabeling historic values.
                        conn.execute("""UPDATE staging.sir_variable SET fk_sir_unit=
                            (SELECT pkid FROM staging.sir_unit WHERE code='Pa') WHERE code='B12101'""")
                        with self.assertRaisesRegex(ValueError,'conflicts with WMO'):
                            import_file(conn,path,catalog)
                        self.assertEqual(conn.execute('SELECT count(*) FROM staging.sir_observation').fetchone()[0],4)
            finally:
                admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))

def legacy_staging_sql(text):
    """Historical fixture migration, scoped to a disposable SIR staging schema."""
    text = text.replace('CREATE SCHEMA uhai', 'CREATE SCHEMA staging')
    return text.replace('uhai.', 'staging.').replace('meteo_', 'sir_')


if __name__ == '__main__':
    unittest.main()
