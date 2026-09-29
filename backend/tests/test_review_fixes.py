"""Regression tests for the backend review fixes:

1. NULL elements inside `timerange` (not just the whole column).
2. Explicit validation of numeric inputs (NaN/Infinity/int4 overflow/bounds)
   with 422, instead of letting PostgreSQL errors surface as 500.
3. `/ready` checking schema *compatibility* (columns), not just table
   existence.
4. Timestamps actually normalized to UTC (input echoed back, and DB reads
   independent of the session's default time zone).
5. (backend/README.md test command fix has no code to regression-test.)

All against disposable, synthetic PostgreSQL databases; never against real
UHAI data.
"""
import os
import unittest

from fastapi.testclient import TestClient
import psycopg

from app.main import create_app
from .helpers import ADMIN_OPTIONS, DisposableDatabase


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class TimerangeNullElementTests(unittest.TestCase):
    """Fix 1: `timerange=[254, null, 0]` must be selectable and distinct from
    both an omitted filter and a whole-column-NULL `timerange`.
    """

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

    def test_availability_does_not_500_on_a_null_timerange_element(self):
        response = self.client.get('/api/v1/meteo/availability', params={'variable': 'B12101'})
        self.assertEqual(response.status_code, 200)
        contexts = response.json()['contexts']
        ctx3 = next(c for c in contexts if c['context']['level_type'] == 1)
        self.assertEqual(ctx3['context']['timerange'], [254, None, 0])
        self.assertEqual(ctx3['count'], 1)

    def test_observations_context_filter_matches_null_timerange_element_exactly(self):
        station_a = self.db.ids['station_a']
        window = dict(variable='B12101', start='2026-08-01T00:10:30+00:00', end='2026-08-01T00:12:00+00:00')

        matched = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations',
                                   params={**window, 'timerange': '254,null,0'}).json()
        self.assertEqual(len(matched['observations']), 1)
        self.assertEqual(matched['observations'][0]['value'], 297.0)
        self.assertEqual(matched['observations'][0]['context']['timerange'], [254, None, 0])

        # A structurally similar but distinct array (no NULL) must not match.
        mismatched = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations',
                                      params={**window, 'timerange': '254,0,0'}).json()
        self.assertEqual(mismatched['observations'], [])

        # Omitting the filter still returns the row (no filter at all).
        omitted = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params=window).json()
        self.assertEqual(len(omitted['observations']), 1)

        # An explicit whole-column NULL must not match a non-null array that
        # merely contains a NULL element.
        whole_null = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations',
                                      params={**window, 'timerange': 'null'}).json()
        self.assertEqual(whole_null['observations'], [])

    def test_layer_selects_context_with_null_timerange_element(self):
        response = self.client.get('/api/v1/meteo/layers/observations', params=dict(
            variable='B12101', at='2026-08-01T00:11:00+00:00', max_age_seconds=60,
            level_type=1, level_value='null', level_type2='null', level_value2='null', timerange='254,null,0'))
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(body['features']), 1)
        properties = body['features'][0]['properties']
        self.assertEqual(properties['value'], 297.0)
        self.assertEqual(properties['context']['timerange'], [254, None, 0])
        self.assertEqual(body['meta']['context']['timerange'], [254, None, 0])

        # The same request with a non-null timerange must find nothing: the
        # context filter never quietly falls back to a "close enough" match.
        other = self.client.get('/api/v1/meteo/layers/observations', params=dict(
            variable='B12101', at='2026-08-01T00:11:00+00:00', max_age_seconds=60,
            level_type=1, level_value='null', level_type2='null', level_value2='null', timerange='254,0,0'))
        self.assertEqual(other.json()['features'], [])


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class NumericValidationTests(unittest.TestCase):
    """Fix 2: NaN/Infinity/int4-overflow/out-of-bounds numeric input is
    rejected with 422 before any query runs, not left to PostgreSQL to
    reject (or silently accept) at execution time.
    """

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
        params = dict(variable='B12101', at='2026-08-01T00:10:00+00:00', max_age_seconds=600,
                      level_type=103, level_value=2000, level_type2='null', level_value2='null',
                      timerange='254,0,0')
        params.update(overrides)
        return self.client.get('/api/v1/meteo/layers/observations', params=params)

    def test_infinite_max_age_seconds_is_rejected(self):
        self.assertEqual(self._layer(max_age_seconds='inf').status_code, 422)
        self.assertEqual(self._layer(max_age_seconds='-inf').status_code, 422)

    def test_nan_max_age_seconds_is_rejected(self):
        self.assertEqual(self._layer(max_age_seconds='nan').status_code, 422)

    def test_negative_max_age_seconds_is_rejected(self):
        self.assertEqual(self._layer(max_age_seconds=-1).status_code, 422)

    def test_max_age_seconds_beyond_interval_arithmetic_bound_is_rejected_not_500(self):
        response = self._layer(max_age_seconds='1e20')
        self.assertEqual(response.status_code, 422)

    def test_timerange_int4_overflow_is_rejected_not_500(self):
        response = self._layer(timerange='254,0,2147483648')
        self.assertEqual(response.status_code, 422)
        response = self._layer(timerange='254,0,-2147483649')
        self.assertEqual(response.status_code, 422)

    def test_timerange_element_int4_boundary_is_accepted(self):
        # Exactly at the int4 bound must still be a well-formed (if
        # non-matching) request, not a validation error.
        response = self._layer(timerange='254,0,2147483647')
        self.assertEqual(response.status_code, 200)

    def test_level_value_nan_is_rejected_not_silently_accepted(self):
        response = self._layer(level_value='nan')
        self.assertEqual(response.status_code, 422)

    def test_level_value_infinity_is_rejected(self):
        response = self._layer(level_value='inf')
        self.assertEqual(response.status_code, 422)

    def test_level_type_int4_overflow_is_rejected_not_500(self):
        response = self._layer(level_type='99999999999')
        self.assertEqual(response.status_code, 422)

    def test_observations_endpoint_also_validates_numeric_context_filters(self):
        station_a = self.db.ids['station_a']
        response = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params=dict(
            variable='B12101', start='2026-08-01T00:00:00+00:00', end='2026-08-01T00:10:00+00:00',
            level_value='nan'))
        self.assertEqual(response.status_code, 422)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class ReadySchemaCompatibilityTests(unittest.TestCase):
    """Fix 3: /ready must catch a schema missing columns the backend's
    queries depend on (e.g. `meteo_variable.wmo_fxy`, added by
    40-meteo-units.sql), not just missing tables.
    """

    @classmethod
    def setUpClass(cls):
        # Deliberately stop before 40-meteo-units.sql: tables exist, but
        # meteo_variable has neither `wmo_fxy` nor `fk_meteo_unit` yet, and
        # there is no meteo_unit table.
        cls.db = DisposableDatabase(migrations=('20-meteo.sql', '30-meteo-context.sql'), seed=False).__enter__()
        cls.app = create_app(cls.db.settings())
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def test_ready_reports_unavailable_for_incompatible_schema(self):
        response = self.client.get('/ready')
        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body, {'status': 'unavailable'})
        self.assertNotIn('wmo_fxy', str(body))
        self.assertNotIn('column', str(body).lower())

    def test_health_is_unaffected_by_schema_compatibility(self):
        response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class ReadyMissingSingleColumnTests(unittest.TestCase):
    """Second-review residual gap: all four required tables present (unlike
    ReadySchemaCompatibilityTests above, which predates 40-meteo-units.sql
    entirely), with only `meteo_variable.wmo_fxy` missing. /ready must still
    catch this narrower, single-column gap.
    """

    @classmethod
    def setUpClass(cls):
        cls.db = DisposableDatabase(seed=False).__enter__()  # full migrations applied
        with psycopg.connect(dbname=cls.db.name, **ADMIN_OPTIONS) as conn:
            conn.execute('ALTER TABLE uhai.meteo_variable DROP COLUMN wmo_fxy')
        cls.app = create_app(cls.db.settings())
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def test_ready_reports_unavailable_when_only_wmo_fxy_is_missing(self):
        response = self.client.get('/ready')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'status': 'unavailable'})

    def test_health_is_unaffected(self):
        response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class UtcNormalizationTests(unittest.TestCase):
    """Fix 4: `at`/`start`/`end` are normalized to UTC (not just validated
    for having *a* UTC offset), and reads do not depend on the connecting
    role's default session time zone.
    """

    @classmethod
    def setUpClass(cls):
        # Force a non-UTC default session time zone for this database only,
        # to prove the API does not implicitly rely on it.
        cls.db = DisposableDatabase(role_timezone='Europe/Rome').__enter__()
        cls.app = create_app(cls.db.settings())
        cls.client = TestClient(cls.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def test_layer_meta_at_is_normalized_to_utc_not_the_original_offset(self):
        # 2026-08-01T02:10:00+02:00 is the same instant as 00:10:00Z, which
        # is exactly station A's latest context-1 reading.
        response = self.client.get('/api/v1/meteo/layers/observations', params=dict(
            variable='B12101', at='2026-08-01T02:10:00+02:00', max_age_seconds=0,
            level_type=103, level_value=2000, level_type2='null', level_value2='null', timerange='254,0,0'))
        body = response.json()
        self.assertEqual(body['meta']['at'], '2026-08-01T00:10:00Z')
        station_a_feature = next(f for f in body['features']
                                  if f['properties']['station_display_name'] == 'Station Alpha')
        self.assertEqual(station_a_feature['properties']['value'], 301.0)
        self.assertEqual(station_a_feature['properties']['age_seconds'], 0)
        self.assertEqual(station_a_feature['properties']['observed_at'], '2026-08-01T00:10:00Z')

    def test_observations_start_end_normalized_to_utc(self):
        station_a = self.db.ids['station_a']
        response = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params=dict(
            variable='B12101', start='2026-08-01T02:00:00+02:00', end='2026-08-01T02:10:00+02:00'))
        body = response.json()
        self.assertEqual(body['start'], '2026-08-01T00:00:00Z')
        self.assertEqual(body['end'], '2026-08-01T00:10:00Z')
        timestamps = [o['observed_at'] for o in body['observations']]
        self.assertEqual(timestamps, ['2026-08-01T00:00:00Z', '2026-08-01T00:05:00Z', '2026-08-01T00:09:00Z'])

    def test_observed_at_is_rendered_in_utc_despite_non_utc_session_default(self):
        station_a = self.db.ids['station_a']
        response = self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params=dict(
            variable='B12101', start='2026-08-01T00:00:00+00:00', end='2026-08-01T00:00:01+00:00'))
        observations = response.json()['observations']
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0]['observed_at'], '2026-08-01T00:00:00Z')


if __name__ == '__main__':
    unittest.main()
