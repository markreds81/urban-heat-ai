"""Contract tests for the temporal-availability endpoints behind the Explore
calendar/hour grid:

- `GET /api/v1/meteo/availability/buckets` (daily/hourly distributions)
- `GET /api/v1/meteo/availability/instant` (exact-at vs within-tolerance
  station counts)

Against the same disposable, synthetic database as test_meteo_api.py (see
tests/helpers.py); never against real meteorological data.
"""
import os
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from .helpers import DisposableDatabase


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class AvailabilityTests(unittest.TestCase):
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

    def _buckets(self, **overrides):
        params = dict(variable='AIR_TEMP', granularity='day',
                      start='2026-08-01T00:00:00+00:00', end='2026-08-02T00:00:00+00:00')
        params.update(overrides)
        return self.client.get('/api/v1/meteo/availability/buckets', params=params)

    def _instant(self, **overrides):
        params = dict(variable='AIR_TEMP', at='2026-08-01T00:10:00+00:00', max_age_seconds=600)
        params.update(overrides)
        return self.client.get('/api/v1/meteo/availability/instant', params=params)

    # -- buckets: per-variable counts ----------------------------------------

    def test_bucket_counts_depend_on_the_selected_variable(self):
        temperature = self._buckets().json()['buckets'][0]
        humidity = self._buckets(variable='REL_HUMIDITY').json()['buckets'][0]
        # Temperature: A x3, B x1 (00:03), C x1. Humidity: A x3, B x2, C x1.
        self.assertEqual((temperature['station_count'], temperature['observation_count']), (3, 5))
        self.assertEqual((humidity['station_count'], humidity['observation_count']), (3, 6))

    def test_variable_is_echoed_with_its_unit(self):
        body = self._buckets(variable='REL_HUMIDITY').json()
        self.assertEqual((body['variable']['code'], body['variable']['display_name'], body['variable']['unit']),
                         ('REL_HUMIDITY', 'Relative humidity', '%'))

    def test_empty_buckets_are_included_explicitly_with_zero_counts(self):
        body = self._buckets(end='2026-08-03T00:00:00+00:00').json()
        self.assertEqual([b['start'] for b in body['buckets']], ['2026-08-01T00:00:00Z', '2026-08-02T00:00:00Z'])
        self.assertEqual(body['buckets'][1], {
            'start': '2026-08-02T00:00:00Z', 'end': '2026-08-03T00:00:00Z',
            'station_count': 0, 'observation_count': 0,
        })

    def test_hour_buckets_exclusive_end_and_boundary_placement(self):
        body = self._buckets(granularity='hour', end='2026-08-01T02:00:00+00:00').json()
        self.assertEqual(len(body['buckets']), 2)
        self.assertEqual(body['buckets'][0]['end'], '2026-08-01T01:00:00Z')
        self.assertEqual(body['buckets'][0]['station_count'], 3)
        self.assertEqual(body['buckets'][1]['station_count'], 0)

    def test_start_end_are_normalized_to_utc(self):
        body = self._buckets(start='2026-08-01T02:00:00+02:00', end='2026-08-02T02:00:00+02:00').json()
        self.assertEqual(body['start'], '2026-08-01T00:00:00Z')
        self.assertEqual(body['end'], '2026-08-02T00:00:00Z')

    def test_naive_timestamps_are_rejected(self):
        self.assertEqual(self._buckets(start='2026-08-01T00:00:00', end='2026-08-02T00:00:00').status_code, 422)

    def test_scope_filters_and_echo(self):
        body = self._buckets(bbox='10.9,42.9,11.1,43.1').json()
        self.assertEqual(body['scope'], {'network': None, 'source': None, 'spatial_mode': 'bbox',
                                         'bbox': [10.9, 42.9, 11.1, 43.1], 'circle': None})
        self.assertEqual((body['buckets'][0]['station_count'], body['buckets'][0]['observation_count']), (1, 3))
        beta = self._buckets(network='BETA', source='SRCB').json()
        self.assertEqual(beta['buckets'][0]['station_count'], 1)

    def test_invalid_requests_are_rejected(self):
        self.assertEqual(self._buckets(granularity='minute').status_code, 422)
        self.assertEqual(self._buckets(end='2026-08-01T12:00:00+00:00').status_code, 422)
        self.assertEqual(self._buckets(start='2026-08-02T00:00:00+00:00',
                                       end='2026-08-01T00:00:00+00:00').status_code, 422)
        self.assertEqual(self._buckets(variable='B12101').status_code, 422)

    def test_too_many_buckets_is_rejected_with_a_clear_message(self):
        with TestClient(create_app(self.db.settings(max_availability_buckets=1))) as client:
            response = client.get('/api/v1/meteo/availability/buckets', params=dict(
                variable='AIR_TEMP', granularity='day', start='2026-08-01T00:00:00+00:00',
                end='2026-08-03T00:00:00+00:00'))
        self.assertEqual(response.status_code, 422)
        self.assertIn('limit is 1', response.json()['detail'])

    # -- instant: exact vs. tolerance ----------------------------------------

    def test_exact_differs_from_presence_within_window(self):
        body = self._instant().json()
        # Only Alpha has a temperature exactly at 00:10; Beta (00:03) and
        # Gamma (00:09) are inside the window.
        self.assertEqual((body['exact_station_count'], body['window_station_count']), (1, 3))

    def test_exact_match_ignores_rows_without_the_selected_variable(self):
        # 00:07: Beta has humidity only. 00:05: Alpha has temperature only.
        at_0007 = dict(at='2026-08-01T00:07:00+00:00', max_age_seconds=0)
        self.assertEqual(self._instant(**at_0007).json()['exact_station_count'], 0)
        self.assertEqual(self._instant(variable='REL_HUMIDITY', **at_0007).json()['exact_station_count'], 1)
        at_0005 = dict(at='2026-08-01T00:05:00+00:00', max_age_seconds=0)
        self.assertEqual(self._instant(**at_0005).json()['exact_station_count'], 1)
        self.assertEqual(self._instant(variable='REL_HUMIDITY', **at_0005).json()['exact_station_count'], 0)

    def test_tolerance_boundary_is_inclusive(self):
        # Beta alone (bbox), whose only temperature is at 00:03 - 420 s before `at`.
        boundary = dict(bbox='11.1,43.1,11.3,43.3')
        self.assertEqual(self._instant(max_age_seconds=420, **boundary).json()['window_station_count'], 1)
        self.assertEqual(self._instant(max_age_seconds=419, **boundary).json()['window_station_count'], 0)

    def test_no_future_values(self):
        body = self._instant(at='2026-08-01T00:02:00+00:00', max_age_seconds=600).json()
        self.assertEqual((body['exact_station_count'], body['window_station_count']), (0, 1))

    def test_summary_is_consistent_with_the_layer_it_describes(self):
        for variable in ('AIR_TEMP', 'REL_HUMIDITY'):
            params = dict(variable=variable, at='2026-08-01T00:10:00+00:00', max_age_seconds=420)
            summary = self._instant(**params).json()
            layer = self.client.get('/api/v1/meteo/layers/observations', params=params).json()
            self.assertEqual(len(layer['features']), summary['window_station_count'], variable)

    def test_naive_at_is_rejected(self):
        self.assertEqual(self._instant(at='2026-08-01T00:10:00').status_code, 422)


if __name__ == '__main__':
    unittest.main()
