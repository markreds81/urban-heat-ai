"""Legacy station rename migration preserves existing data and is safe to
reapply. Runs only against the former variable-based schema kept under
fixtures/legacy_sql (test-only reference material, not the current model)."""
import os
import unittest

from tests.helpers import DisposableDatabase, LEGACY_SQL_DIR

LEGACY_MIGRATIONS = ('20-meteo.sql', '30-meteo-context.sql', '40-meteo-units.sql')


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'requires local development PostgreSQL')
class StationDisplayNameMigrationTests(unittest.TestCase):
    def test_legacy_rename_preserves_rows_and_references(self):
        with DisposableDatabase(schema=False) as db, db.connect() as conn:
            conn.autocommit = True
            conn.execute('CREATE EXTENSION postgis')
            for filename in LEGACY_MIGRATIONS:
                conn.execute((LEGACY_SQL_DIR / filename).read_text())
            station = conn.execute('''
                INSERT INTO uhai.meteo_station (source, network, external_id, display_name, geom)
                VALUES ('test', 'alpha', 'A', 'Station Alpha', ST_SetSRID(ST_MakePoint(11, 43), 4326))
                RETURNING pkid''').fetchone()[0]
            variable = conn.execute(
                "INSERT INTO uhai.meteo_variable (code) VALUES ('B12101') RETURNING pkid").fetchone()[0]
            conn.execute('''
                INSERT INTO uhai.meteo_observation (fk_meteo_station, fk_meteo_variable, observed_at, value)
                VALUES (%s, %s, '2026-08-01T00:00:00Z', 300)''', (station, variable))

            before = conn.execute('SELECT * FROM uhai.meteo_station ORDER BY pkid').fetchall()
            observations = conn.execute('SELECT * FROM uhai.meteo_observation ORDER BY pkid').fetchall()
            # Reproduce a database from before the rename, then migrate it twice.
            conn.execute('ALTER TABLE uhai.meteo_station RENAME COLUMN display_name TO name')
            migration = (LEGACY_SQL_DIR / '50-station-display-name.sql').read_text()
            conn.execute(migration)
            conn.execute(migration)
            self.assertEqual(before, conn.execute('SELECT * FROM uhai.meteo_station ORDER BY pkid').fetchall())
            self.assertEqual(observations, conn.execute('SELECT * FROM uhai.meteo_observation ORDER BY pkid').fetchall())
            self.assertEqual(conn.execute('SELECT display_name FROM uhai.meteo_station').fetchall(),
                             [('Station Alpha',)])
