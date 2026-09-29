"""Contract tests for the temporal-availability endpoints added alongside
the Explore calendar/hour grid and the Details station chart:

- `GET /api/v1/meteo/availability/buckets` (daily/hourly distributions)
- `GET /api/v1/meteo/availability/instant` (exact-at vs within-tolerance
  station counts)
- `GET /api/v1/meteo/availability` (now also accepts an optional `bbox`)

Against the same disposable, synthetic database as test_meteo_api.py (see
tests/helpers.py); never against real meteorological data.
"""
import os
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from .helpers import DisposableDatabase

CTX1 = dict(level_type=103, level_value=2000, level_type2='null', level_value2='null', timerange='254,0,0')
CTX3 = dict(level_type=1, level_value='null', level_type2='null', level_value2='null', timerange='254,null,0')


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class AvailabilityBucketsTests(unittest.TestCase):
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
        params = dict(variable='B12101', **CTX1)
        params.update(overrides)
        return self.client.get('/api/v1/meteo/availability/buckets', params=params)

    # -- station_count vs observation_count ---------------------------------

    def test_station_count_is_distinct_stations_not_observation_count(self):
        # Station A: 3 observations (00:00, 00:05, 00:10). Station B: 1
        # (00:07). One day bucket must report 2 distinct stations, 4 total
        # observations - the two numbers must never be conflated.
        body = self._buckets(granularity='day', start='2026-08-01T00:00:00+00:00',
                              end='2026-08-02T00:00:00+00:00').json()
        self.assertEqual(len(body['buckets']), 1)
        bucket = body['buckets'][0]
        self.assertEqual(bucket['station_count'], 2)
        self.assertEqual(bucket['observation_count'], 4)

    # -- empty buckets, day/month boundaries, exclusive end -----------------

    def test_empty_buckets_are_included_explicitly_with_zero_counts(self):
        body = self._buckets(granularity='day', start='2026-08-01T00:00:00+00:00',
                              end='2026-08-03T00:00:00+00:00').json()
        self.assertEqual([b['start'] for b in body['buckets']],
                          ['2026-08-01T00:00:00Z', '2026-08-02T00:00:00Z'])
        self.assertEqual(body['buckets'][1], {
            'start': '2026-08-02T00:00:00Z', 'end': '2026-08-03T00:00:00Z',
            'station_count': 0, 'observation_count': 0,
        })

    def test_hour_buckets_exclusive_end_and_boundary_placement(self):
        # All fixture observations for CTX1 fall in [00:00, 00:11): hour 0
        # must have them, hour 1 must be empty - an observation exactly at
        # a bucket's end (e.g. one at 01:00:00) would belong to the *next*
        # bucket, never both.
        body = self._buckets(granularity='hour', start='2026-08-01T00:00:00+00:00',
                              end='2026-08-01T02:00:00+00:00').json()
        self.assertEqual(len(body['buckets']), 2)
        self.assertEqual(body['buckets'][0]['end'], '2026-08-01T01:00:00Z')
        self.assertEqual(body['buckets'][0]['station_count'], 2)
        self.assertEqual(body['buckets'][1]['station_count'], 0)

    # -- UTC normalization ---------------------------------------------------

    def test_start_end_are_normalized_to_utc(self):
        # 2026-08-01T02:00:00+02:00 is the same instant as 00:00 UTC.
        body = self._buckets(granularity='day', start='2026-08-01T02:00:00+02:00',
                              end='2026-08-02T02:00:00+02:00').json()
        self.assertEqual(body['start'], '2026-08-01T00:00:00Z')
        self.assertEqual(body['end'], '2026-08-02T00:00:00Z')

    def test_naive_timestamps_are_rejected(self):
        response = self._buckets(granularity='day', start='2026-08-01T00:00:00',
                                  end='2026-08-02T00:00:00')
        self.assertEqual(response.status_code, 422)

    # -- context separation, including a NULL-bearing timerange --------------

    def test_context_separation_never_mixes_two_contexts_in_one_bucket(self):
        # CTX3's only observation is at 00:11, just inside the [00:00,
        # 01:00) hour bucket used here.
        body = self._buckets(granularity='hour', start='2026-08-01T00:00:00+00:00',
                              end='2026-08-01T01:00:00+00:00', **CTX3).json()
        self.assertEqual(body['buckets'][0]['station_count'], 1)
        self.assertEqual(body['buckets'][0]['observation_count'], 1)
        # The same bucket under CTX1 must not include CTX3's observation.
        ctx1_body = self._buckets(granularity='hour', start='2026-08-01T00:00:00+00:00',
                                   end='2026-08-01T01:00:00+00:00').json()
        self.assertEqual(ctx1_body['buckets'][0]['observation_count'], 4)

    def test_requires_a_fully_specified_context(self):
        response = self.client.get('/api/v1/meteo/availability/buckets', params=dict(
            variable='B12101', granularity='day', start='2026-08-01T00:00:00+00:00',
            end='2026-08-02T00:00:00+00:00', level_type=103))
        self.assertEqual(response.status_code, 422)

    # -- geographic scope, consistent with the layer's own bbox filter ------

    def test_bbox_scope_matches_the_layer_filter(self):
        # Station A is at (11.00, 43.00); Station B at (11.20, 43.20). A box
        # around only A must exclude B's observation from the count.
        body = self._buckets(granularity='day', start='2026-08-01T00:00:00+00:00',
                              end='2026-08-02T00:00:00+00:00', bbox='10.9,42.9,11.1,43.1').json()
        self.assertEqual(body['scope']['bbox'], [10.9, 42.9, 11.1, 43.1])
        self.assertEqual(body['buckets'][0]['station_count'], 1)
        self.assertEqual(body['buckets'][0]['observation_count'], 3)

    # -- validation and limits ------------------------------------------------

    def test_invalid_granularity_is_rejected(self):
        response = self._buckets(granularity='minute', start='2026-08-01T00:00:00+00:00',
                                  end='2026-08-02T00:00:00+00:00')
        self.assertEqual(response.status_code, 422)

    def test_range_must_be_an_exact_multiple_of_the_bucket(self):
        response = self._buckets(granularity='day', start='2026-08-01T00:00:00+00:00',
                                  end='2026-08-01T12:00:00+00:00')
        self.assertEqual(response.status_code, 422)

    def test_end_before_start_is_rejected(self):
        response = self._buckets(granularity='day', start='2026-08-02T00:00:00+00:00',
                                  end='2026-08-01T00:00:00+00:00')
        self.assertEqual(response.status_code, 422)

    def test_too_many_buckets_is_rejected_with_a_clear_message(self):
        low_cap_app = create_app(self.db.settings(max_availability_buckets=1))
        with TestClient(low_cap_app) as client:
            response = client.get('/api/v1/meteo/availability/buckets', params=dict(
                variable='B12101', granularity='day', start='2026-08-01T00:00:00+00:00',
                end='2026-08-03T00:00:00+00:00', **CTX1))
        self.assertEqual(response.status_code, 422)
        self.assertIn('limit is 1', response.json()['detail'])


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class InstantAvailabilityTests(unittest.TestCase):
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

    def _instant(self, **overrides):
        params = dict(variable='B12101', **CTX1)
        params.update(overrides)
        return self.client.get('/api/v1/meteo/availability/instant', params=params)

    def test_exact_differs_from_presence_within_window(self):
        # Station A has an exact observation at 00:10; Station B's latest is
        # 00:07, inside the [00:00, 00:10] window but not exactly at 00:10.
        body = self._instant(at='2026-08-01T00:10:00+00:00', max_age_seconds=600).json()
        self.assertEqual(body['exact_station_count'], 1)
        self.assertEqual(body['window_station_count'], 2)

    def test_window_always_includes_exact(self):
        # At max_age_seconds=0 the window collapses to exactly `at`.
        body = self._instant(at='2026-08-01T00:10:00+00:00', max_age_seconds=0).json()
        self.assertEqual(body['exact_station_count'], body['window_station_count'])
        self.assertEqual(body['exact_station_count'], 1)

    def test_tolerance_boundary_is_inclusive(self):
        # Scope to Station B alone (bbox excludes Station A entirely), whose
        # only observation is at 00:07 - isolates the boundary check to a
        # single candidate observation, with nothing else nearby to mask it.
        boundary = dict(at='2026-08-01T00:10:00+00:00', bbox='11.1,43.1,11.3,43.3')
        # Window [00:07:00, 00:10:00]: the observation exactly at the lower
        # boundary (180s = 3 min before `at`) must count.
        body = self._instant(max_age_seconds=180, **boundary).json()
        self.assertEqual(body['window_station_count'], 1)
        # One second less excludes it: window becomes [00:07:01, 00:10:00].
        body = self._instant(max_age_seconds=179, **boundary).json()
        self.assertEqual(body['window_station_count'], 0)

    def test_no_future_values(self):
        # `at` = 00:09: Station A's 00:10 observation is in the future and
        # must never count, even though it is otherwise the closest one.
        body = self._instant(at='2026-08-01T00:09:00+00:00', max_age_seconds=600).json()
        self.assertEqual(body['exact_station_count'], 0)
        self.assertEqual(body['window_station_count'], 2)  # A via 00:00/00:05, B via 00:07

    def test_summary_is_consistent_with_the_layer_it_describes(self):
        params = dict(at='2026-08-01T00:10:00+00:00', max_age_seconds=600, **CTX1)
        summary = self._instant(**params).json()
        layer = self.client.get('/api/v1/meteo/layers/observations',
                                 params=dict(variable='B12101', **params)).json()
        self.assertEqual(len(layer['features']), summary['window_station_count'])

    def test_requires_a_fully_specified_context(self):
        response = self.client.get('/api/v1/meteo/availability/instant', params=dict(
            variable='B12101', at='2026-08-01T00:10:00+00:00', max_age_seconds=600, level_type=103))
        self.assertEqual(response.status_code, 422)

    def test_naive_at_is_rejected(self):
        response = self._instant(at='2026-08-01T00:10:00', max_age_seconds=600)
        self.assertEqual(response.status_code, 422)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class AvailabilityBboxScopeTests(unittest.TestCase):
    """`/availability`'s pre-existing context-list endpoint, extended with
    the same optional `bbox` used by the layer and the new endpoints above.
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

    def test_bbox_narrows_contexts_and_is_echoed_in_filters(self):
        # The box covers only Station A - Station B's single (2000 mm
        # context) observation must disappear from the count, while every
        # one of A's own contexts (including CTX2/CTX3) remains.
        body = self.client.get('/api/v1/meteo/availability',
                                params={'variable': 'B12101', 'bbox': '10.9,42.9,11.1,43.1'}).json()
        self.assertEqual(body['filters']['bbox'], [10.9, 42.9, 11.1, 43.1])
        contexts = {c['context']['level_value']: c for c in body['contexts']}
        self.assertEqual(contexts[2000.0]['count'], 3)  # Station A only: 00:00, 00:05, 00:10
        unscoped = self.client.get('/api/v1/meteo/availability', params={'variable': 'B12101'}).json()
        unscoped_contexts = {c['context']['level_value']: c for c in unscoped['contexts']}
        self.assertEqual(unscoped_contexts[2000.0]['count'], 4)  # Station A (3) + Station B (1)

    def test_omitted_bbox_keeps_previous_unscoped_behaviour(self):
        body = self.client.get('/api/v1/meteo/availability', params={'variable': 'B12101'}).json()
        self.assertIsNone(body['filters']['bbox'])
