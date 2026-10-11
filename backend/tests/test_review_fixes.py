"""Regression tests for earlier backend review fixes, on the operational model:

1. Explicit validation of numeric inputs (NaN/Infinity/out-of-bounds
   `max_age_seconds`) with 422, instead of letting PostgreSQL errors surface
   as 500.
2. `/ready` checking schema *compatibility* (tables and columns), not just
   reachability.
3. Timestamps actually normalized to UTC (input echoed back, and DB reads
   independent of the session's default time zone).

All against disposable, synthetic PostgreSQL databases; never against real
UHAI data.
"""
import os
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from .helpers import DisposableDatabase


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class NumericValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = DisposableDatabase().__enter__()
        cls.app = create_app(cls.db.settings())
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def _layer(self, **overrides):
        params = dict(variable='AIR_TEMP', at='2026-08-01T00:10:00+00:00', max_age_seconds=600)
        params.update(overrides)
        return self.client.get('/api/v1/meteo/layers/observations', params=params)

    def test_non_finite_max_age_seconds_is_rejected(self):
        for value in ('inf', '-inf', 'nan'):
            self.assertEqual(self._layer(max_age_seconds=value).status_code, 422, value)

    def test_negative_max_age_seconds_is_rejected(self):
        self.assertEqual(self._layer(max_age_seconds=-1).status_code, 422)

    def test_max_age_seconds_beyond_interval_arithmetic_bound_is_rejected_not_500(self):
        self.assertEqual(self._layer(max_age_seconds='1e20').status_code, 422)

    def test_instant_availability_validates_max_age_seconds_too(self):
        response = self.client.get('/api/v1/meteo/availability/instant', params=dict(
            variable='AIR_TEMP', at='2026-08-01T00:10:00+00:00', max_age_seconds='nan'))
        self.assertEqual(response.status_code, 422)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class ReadyCurrentSchemaTests(unittest.TestCase):
    """A freshly initialized database (database/init: fixed catalogs, no
    stations or observations) is ready."""

    def test_ready_on_empty_current_schema(self):
        with DisposableDatabase(seed=False) as db, TestClient(create_app(db.settings())) as client:
            self.assertEqual(client.get('/ready').json(), {'status': 'ready'})
            # Initialization loads the fixed variable catalog (03-data.sql); a
            # code outside it is unknown (422), never a 500.
            codes = [v['code'] for v in client.get('/api/v1/meteo/variables').json()['variables']]
            self.assertEqual(codes, ['AIR_TEMP', 'REL_HUMIDITY', 'ATM_PRESSURE', 'WIND_SPEED',
                                     'WIND_DIRECTION', 'PRECIPITATION'])
            response = client.get('/api/v1/meteo/layers/observations', params=dict(
                variable='NOT_A_VARIABLE', at='2026-08-01T00:10:00+00:00', max_age_seconds=600))
            self.assertEqual(response.status_code, 422)

    def test_catalog_without_observations_gives_empty_results(self):
        with DisposableDatabase(seed=False) as db:
            with TestClient(create_app(db.settings())) as client:
                response = client.get('/api/v1/meteo/layers/observations', params=dict(
                    variable='REL_HUMIDITY', at='2026-08-01T00:10:00+00:00', max_age_seconds=600))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['features'], [])
                availability = client.get('/api/v1/meteo/availability', params=dict(variable='AIR_TEMP')).json()
                self.assertEqual(availability['count'], 0)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class ReadySchemaCompatibilityTests(unittest.TestCase):
    """/ready must report 503 - with no internal details - when a table or a
    single column the backend queries is missing."""

    def _assert_unavailable(self, *statements):
        with DisposableDatabase(seed=False) as db:
            with db.connect() as conn:
                for statement in statements:
                    conn.execute(statement)
            with TestClient(create_app(db.settings())) as client:
                response = client.get('/ready')
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {'status': 'unavailable'})
                self.assertEqual(client.get('/health').json(), {'status': 'ok'})

    def test_former_wide_observation_table_is_not_ready(self):
        self._assert_unavailable(
            'DROP TABLE uhai.meteo_observation',
            '''CREATE TABLE uhai.meteo_observation (pkid int8 PRIMARY KEY, fk_meteo_station int4 NOT NULL,
               observed_at timestamptz NOT NULL, registered_at timestamptz,
               temperature double precision, humidity double precision)''')

    def test_missing_variable_catalog(self):
        self._assert_unavailable('DROP TABLE uhai.meteo_observation', 'DROP TABLE uhai.meteo_variable')

    def test_missing_registered_at_column(self):
        self._assert_unavailable('ALTER TABLE uhai.meteo_observation DROP COLUMN registered_at')

    def test_missing_network_foreign_key_column(self):
        self._assert_unavailable('ALTER TABLE uhai.meteo_station DROP COLUMN fk_meteo_network')

    def test_missing_source_table(self):
        self._assert_unavailable('ALTER TABLE uhai.meteo_network DROP COLUMN fk_meteo_source',
                                 'DROP TABLE uhai.meteo_source')


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class UtcNormalizationTests(unittest.TestCase):
    """`at`/`start`/`end` are normalized to UTC (not just validated for
    having *a* UTC offset), and reads do not depend on the connecting role's
    default session time zone."""

    @classmethod
    def setUpClass(cls):
        # Force a non-UTC default session time zone for this database only.
        cls.db = DisposableDatabase(role_timezone='Europe/Rome').__enter__()
        cls.app = create_app(cls.db.settings())
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def test_layer_meta_at_is_normalized_to_utc_not_the_original_offset(self):
        body = self.client.get('/api/v1/meteo/layers/observations', params=dict(
            variable='AIR_TEMP', at='2026-08-01T02:10:00+02:00', max_age_seconds=0)).json()
        self.assertEqual(body['meta']['at'], '2026-08-01T00:10:00Z')
        alpha = next(f['properties'] for f in body['features']
                     if f['properties']['station_display_name'] == 'Station Alpha')
        self.assertEqual((alpha['value'], alpha['age_seconds'], alpha['observed_at']),
                         (32.2, 0, '2026-08-01T00:10:00Z'))

    def test_observations_start_end_and_timestamps_are_utc(self):
        station_a = self.db.ids['station_a']
        body = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params=dict(
            variable='AIR_TEMP', start='2026-08-01T02:00:00+02:00', end='2026-08-01T02:10:00+02:00')).json()
        self.assertEqual((body['start'], body['end']), ('2026-08-01T00:00:00Z', '2026-08-01T00:10:00Z'))
        self.assertEqual([o['observed_at'] for o in body['observations']],
                         ['2026-08-01T00:00:00Z', '2026-08-01T00:05:00Z'])
        self.assertEqual(body['observations'][0]['registered_at'], '2026-08-01T00:01:30Z')


if __name__ == '__main__':
    unittest.main()
