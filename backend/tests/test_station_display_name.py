"""Station rename preserves existing data and is safe to reapply."""
import os
import unittest

import psycopg

from tests.helpers import ADMIN_OPTIONS, DisposableDatabase, LEGACY_SQL_DIR


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'requires local development PostgreSQL')
class StationDisplayNameMigrationTests(unittest.TestCase):
    def test_legacy_rename_preserves_rows_and_references(self):
        with DisposableDatabase() as db:
            with psycopg.connect(dbname=db.name, **ADMIN_OPTIONS) as conn:
                before = conn.execute('SELECT * FROM uhai.meteo_station ORDER BY pkid').fetchall()
                observations = conn.execute('SELECT * FROM uhai.meteo_observation ORDER BY pkid').fetchall()
                conn.execute('ALTER TABLE uhai.meteo_station RENAME COLUMN display_name TO name')
                migration = (LEGACY_SQL_DIR / '50-station-display-name.sql').read_text()
                conn.execute(migration)
                conn.execute(migration)
                self.assertEqual(before, conn.execute('SELECT * FROM uhai.meteo_station ORDER BY pkid').fetchall())
                self.assertEqual(observations, conn.execute('SELECT * FROM uhai.meteo_observation ORDER BY pkid').fetchall())
                self.assertTrue(conn.execute('SELECT display_name FROM uhai.meteo_station').fetchall())
