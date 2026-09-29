"""Contract tests for /api/v1/meteo/* against a disposable, synthetic
database (see tests/helpers.py). Never run against real meteorological data.
"""
import os
import unittest

from fastapi.testclient import TestClient

from app.main import create_app
from .helpers import DisposableDatabase


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class MeteoApiTests(unittest.TestCase):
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

    # -- variables -----------------------------------------------------

    def test_variables_lists_code_fxy_name_and_unit(self):
        body = self.client.get('/api/v1/meteo/variables').json()
        by_code = {v['code']: v for v in body['variables']}
        self.assertEqual(by_code['B12101']['wmo_fxy'], '012101')
        self.assertEqual(by_code['B12101']['unit']['code'], 'K')
        self.assertEqual(by_code['B10004']['unit']['code'], 'Pa')

    # -- stations --------------------------------------------------------

    def test_stations_is_a_geojson_feature_collection_in_4326(self):
        body = self.client.get('/api/v1/meteo/stations').json()
        self.assertEqual(body['type'], 'FeatureCollection')
        self.assertEqual(len(body['features']), 3)
        alpha = next(f for f in body['features'] if f['properties']['external_id'] == 'A')
        self.assertEqual(alpha['type'], 'Feature')
        self.assertEqual(alpha['geometry']['type'], 'Point')
        self.assertEqual(alpha['geometry']['coordinates'], [11.0, 43.0])

    def test_stations_filters_by_network_and_source(self):
        body = self.client.get('/api/v1/meteo/stations', params={'network': 'alpha'}).json()
        self.assertEqual({f['properties']['external_id'] for f in body['features']}, {'A', 'B'})
        body = self.client.get('/api/v1/meteo/stations', params={'source': 'test', 'network': 'beta'}).json()
        self.assertEqual({f['properties']['external_id'] for f in body['features']}, {'C'})

    def test_stations_filters_by_bbox_and_rejects_invalid_bbox(self):
        body = self.client.get('/api/v1/meteo/stations', params={'bbox': '11.5,43.5,12.5,44.5'}).json()
        self.assertEqual({f['properties']['external_id'] for f in body['features']}, {'C'})
        response = self.client.get('/api/v1/meteo/stations', params={'bbox': '12,44,11,43'})
        self.assertEqual(response.status_code, 422)

    def test_stations_pagination_is_deterministic_and_never_truncates_silently(self):
        first = self.client.get('/api/v1/meteo/stations', params={'limit': 1, 'offset': 0}).json()
        self.assertEqual(first['pagination'], {'limit': 1, 'offset': 0, 'returned': 1, 'has_more': True})
        rest = self.client.get('/api/v1/meteo/stations', params={'limit': 2, 'offset': 1}).json()
        self.assertEqual(rest['pagination'], {'limit': 2, 'offset': 1, 'returned': 2, 'has_more': False})

    def test_get_station_by_pkid_and_404(self):
        station_a = self.db.ids['station_a']
        response = self.client.get(f'/api/v1/meteo/stations/{station_a}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['properties']['display_name'], 'Station Alpha')
        response = self.client.get('/api/v1/meteo/stations/999999')
        self.assertEqual(response.status_code, 404)

    # -- station observations --------------------------------------------

    def _observations(self, **params):
        station_a = self.db.ids['station_a']
        defaults = dict(variable='B12101', start='2026-08-01T00:00:00+00:00', end='2026-08-01T00:10:00+00:00')
        return self.client.get(f'/api/v1/meteo/stations/{station_a}/observations', params={**defaults, **params})

    def test_observations_interval_is_half_open_and_ordered(self):
        body = self._observations().json()
        values = [(o['observed_at'], o['value']) for o in body['observations']]
        self.assertEqual(values, [
            ('2026-08-01T00:00:00Z', 300.0),
            ('2026-08-01T00:05:00Z', 300.5),
            ('2026-08-01T00:09:00Z', 310.0),
        ])
        self.assertEqual(body['variable']['unit_code'], 'K')

    def test_observations_context_filter_separates_measurement_heights(self):
        ctx1_only = self._observations(level_value=2000).json()['observations']
        self.assertEqual(len(ctx1_only), 2)
        self.assertTrue(all(o['context']['level_value'] == 2000 for o in ctx1_only))

    def test_observations_explicit_null_filter_differs_from_omitted(self):
        # No fixture row has a NULL level_value: omitting the filter matches
        # everything, an explicit 'null' filter must match nothing.
        omitted = self._observations().json()['observations']
        explicit_null = self._observations(level_value='null').json()['observations']
        self.assertEqual(len(omitted), 3)
        self.assertEqual(explicit_null, [])

    def test_observations_reliable_tristate(self):
        wide = dict(end='2026-08-01T00:11:00+00:00')
        self.assertEqual(len(self._observations(reliable='true', **wide).json()['observations']), 1)
        self.assertEqual(len(self._observations(reliable='false', **wide).json()['observations']), 1)
        self.assertEqual(len(self._observations(reliable='null', **wide).json()['observations']), 2)

    def test_observations_pagination(self):
        first = self._observations(limit=1, offset=0).json()
        self.assertEqual(first['pagination'], {'limit': 1, 'offset': 0, 'returned': 1, 'has_more': True})
        last = self._observations(limit=1, offset=2).json()
        self.assertEqual(last['pagination'], {'limit': 1, 'offset': 2, 'returned': 1, 'has_more': False})

    def test_observations_invalid_input(self):
        self.assertEqual(self._observations(start='2026-08-01T00:10:00+00:00',
                                             end='2026-08-01T00:00:00+00:00').status_code, 422)
        self.assertEqual(self._observations(variable='B99999').status_code, 422)
        response = self.client.get('/api/v1/meteo/stations/999999/observations',
                                    params=dict(variable='B12101', start='2026-08-01T00:00:00+00:00',
                                                end='2026-08-01T00:10:00+00:00'))
        self.assertEqual(response.status_code, 404)

    # -- availability ------------------------------------------------------

    def test_availability_lists_distinct_contexts_with_time_range(self):
        body = self.client.get('/api/v1/meteo/availability', params={'variable': 'B12101'}).json()
        contexts = {c['context']['level_value']: c for c in body['contexts']}
        self.assertEqual(contexts[2000.0]['count'], 4)
        self.assertEqual(contexts[2000.0]['first_observed_at'], '2026-08-01T00:00:00Z')
        self.assertEqual(contexts[2000.0]['last_observed_at'], '2026-08-01T00:10:00Z')
        self.assertEqual(contexts[10000.0]['count'], 1)

    def test_availability_filters_by_station_and_network(self):
        station_b = self.db.ids['station_b']
        body = self.client.get('/api/v1/meteo/availability',
                                params={'variable': 'B12101', 'station': station_b}).json()
        self.assertEqual(len(body['contexts']), 1)
        self.assertEqual(body['contexts'][0]['count'], 1)
        body = self.client.get('/api/v1/meteo/availability',
                                params={'variable': 'B12101', 'network': 'beta'}).json()
        self.assertEqual(body['contexts'], [])

    # -- layers/observations -----------------------------------------------

    def _layer(self, **params):
        params = dict(variable='B12101', **params)
        return self.client.get('/api/v1/meteo/layers/observations', params=params)

    def test_layer_requires_a_fully_specified_context(self):
        response = self._layer(at='2026-08-01T00:10:00+00:00', max_age_seconds=600,
                                level_type=103, level_type2='null', timerange='254,0,0')
        # level_value omitted entirely -> ambiguous context.
        self.assertEqual(response.status_code, 422)

    def test_layer_selects_latest_within_window_one_per_station(self):
        response = self._layer(at='2026-08-01T00:10:00+00:00', max_age_seconds=600,
                                level_type=103, level_value=2000, level_type2='null',
                                level_value2='null', timerange='254,0,0')
        body = response.json()
        self.assertEqual(body['type'], 'FeatureCollection')
        by_station = {f['properties']['station_display_name']: f['properties'] for f in body['features']}
        self.assertEqual(set(by_station), {'Station Alpha', 'Station Beta'})
        self.assertEqual(by_station['Station Alpha']['value'], 301.0)
        self.assertEqual(by_station['Station Alpha']['age_seconds'], 0)
        self.assertEqual(by_station['Station Alpha']['reliable'], False)
        self.assertEqual(by_station['Station Beta']['value'], 295.15)
        self.assertEqual(by_station['Station Beta']['age_seconds'], 180)
        self.assertEqual(by_station['Station Alpha']['unit_code'], 'K')

    def test_layer_context_separation_ignores_other_heights(self):
        response = self._layer(at='2026-08-01T00:10:00+00:00', max_age_seconds=600,
                                level_type=103, level_value=10000, level_type2='null',
                                level_value2='null', timerange='254,0,0')
        body = response.json()
        self.assertEqual(len(body['features']), 1)
        self.assertEqual(body['features'][0]['properties']['station_display_name'], 'Station Alpha')
        self.assertEqual(body['features'][0]['properties']['value'], 310.0)

    def test_layer_never_selects_a_future_value(self):
        response = self._layer(at='2026-08-01T00:04:00+00:00', max_age_seconds=100000,
                                level_type=103, level_value=2000, level_type2='null',
                                level_value2='null', timerange='254,0,0')
        body = response.json()
        alpha = next(f for f in body['features'] if f['properties']['station_display_name'] == 'Station Alpha')
        self.assertEqual(alpha['properties']['value'], 300.0)

    def test_layer_valid_request_with_no_results_is_an_empty_collection(self):
        response = self._layer(at='2026-08-01T01:00:00+00:00', max_age_seconds=0,
                                level_type=103, level_value=2000, level_type2='null',
                                level_value2='null', timerange='254,0,0')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['features'], [])

    def test_layer_omits_stations_without_a_matching_observation(self):
        response = self._layer(at='2026-08-01T00:10:00+00:00', max_age_seconds=600, network='beta',
                                level_type=103, level_value=2000, level_type2='null',
                                level_value2='null', timerange='254,0,0')
        self.assertEqual(response.json()['features'], [])

    def test_layer_max_features_guard_rejects_instead_of_truncating(self):
        app = create_app(self.db.settings(max_layer_features=1))
        with TestClient(app) as client:
            response = client.get('/api/v1/meteo/layers/observations', params=dict(
                variable='B12101', at='2026-08-01T00:10:00+00:00', max_age_seconds=600,
                level_type=103, level_value=2000, level_type2='null', level_value2='null', timerange='254,0,0'))
        self.assertEqual(response.status_code, 422)
        self.assertIn('narrow', response.json()['detail'])


if __name__ == '__main__':
    unittest.main()
