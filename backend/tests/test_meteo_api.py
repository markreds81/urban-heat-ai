"""Contract tests for /api/v1/meteo/* against a disposable database built from
the database/init files with synthetic rows (see tests/helpers.py).
Never run against real meteorological data.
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

    def test_variables_reads_the_operational_catalog_in_catalog_order(self):
        variables = self.client.get('/api/v1/meteo/variables').json()['variables']
        self.assertEqual([(v['code'], v['unit'], v['is_circular']) for v in variables], [
            ('AIR_TEMP', '°C', False), ('REL_HUMIDITY', '%', False), ('ATM_PRESSURE', 'hPa', False),
            ('WIND_SPEED', 'm/s', False), ('WIND_DIRECTION', '°', True), ('PRECIPITATION', 'mm', False),
        ])
        self.assertEqual(variables[0]['display_name'], 'Air temperature')
        self.assertNotIn('name', variables[0])
        self.assertIn('not reduced to mean sea level', variables[2]['description'])

    # -- stations --------------------------------------------------------

    def _stations(self, **params):
        return self.client.get('/api/v1/meteo/stations', params=params)

    def test_stations_is_a_geojson_feature_collection_in_4326(self):
        body = self._stations().json()
        self.assertEqual(body['type'], 'FeatureCollection')
        self.assertEqual(len(body['features']), 3)
        alpha = next(f for f in body['features'] if f['properties']['pkid'] == self.db.ids['station_a'])
        self.assertEqual(alpha['type'], 'Feature')
        self.assertEqual(alpha['geometry'], {'type': 'Point', 'coordinates': [11.0, 43.0]})

    def test_station_source_and_network_are_resolved_through_foreign_keys(self):
        alpha = self.client.get(f"/api/v1/meteo/stations/{self.db.ids['station_a']}").json()['properties']
        self.assertEqual(alpha, {
            'pkid': self.db.ids['station_a'], 'code': 'S1', 'display_name': 'Station Alpha', 'elevation': 120.5,
            'source': {'pkid': self.db.ids['source_a'], 'code': 'SRCA', 'display_name': 'Source A'},
            'network': {'pkid': self.db.ids['network_alpha'], 'code': 'ALPHA', 'display_name': 'Network Alpha'},
        })
        gamma = self.client.get(f"/api/v1/meteo/stations/{self.db.ids['station_c']}").json()['properties']
        self.assertEqual(gamma['source']['code'], 'SRCB')
        self.assertEqual(gamma['network']['code'], 'BETA')

    def test_same_station_code_in_different_networks_are_distinct_stations(self):
        features = self._stations().json()['features']
        s1 = sorted((f['properties']['network']['code'], f['properties']['display_name'])
                    for f in features if f['properties']['code'] == 'S1')
        self.assertEqual(s1, [('ALPHA', 'Station Alpha'), ('BETA', 'Station Gamma')])

    def test_missing_elevation_is_null_not_zero(self):
        beta = self.client.get(f"/api/v1/meteo/stations/{self.db.ids['station_b']}").json()['properties']
        self.assertIsNone(beta['elevation'])

    def test_stations_filters_by_network_and_source_codes(self):
        names = lambda body: {f['properties']['display_name'] for f in body['features']}  # noqa: E731
        self.assertEqual(names(self._stations(network='ALPHA').json()), {'Station Alpha', 'Station Beta'})
        self.assertEqual(names(self._stations(source='SRCB').json()), {'Station Gamma'})
        self.assertEqual(names(self._stations(source='SRCA', network='BETA').json()), set())

    def test_stations_filters_by_bbox_and_rejects_invalid_bbox(self):
        body = self._stations(bbox='11.5,43.5,12.5,44.5').json()
        self.assertEqual({f['properties']['display_name'] for f in body['features']}, {'Station Gamma'})
        self.assertEqual(self._stations(bbox='12,44,11,43').status_code, 422)

    def test_stations_pagination_is_deterministic_and_never_truncates_silently(self):
        first = self._stations(limit=1, offset=0).json()
        self.assertEqual(first['pagination'], {'limit': 1, 'offset': 0, 'returned': 1, 'has_more': True})
        rest = self._stations(limit=2, offset=1).json()
        self.assertEqual(rest['pagination'], {'limit': 2, 'offset': 1, 'returned': 2, 'has_more': False})
        all_pkids = [f['properties']['pkid'] for f in self._stations().json()['features']]
        paged = [f['properties']['pkid'] for f in first['features'] + rest['features']]
        self.assertEqual(paged, all_pkids)
        self.assertEqual(all_pkids, sorted(all_pkids))

    def test_stations_limit_above_maximum_is_rejected(self):
        self.assertEqual(self._stations(limit=10**9).status_code, 422)

    def test_get_station_404(self):
        self.assertEqual(self.client.get('/api/v1/meteo/stations/999999').status_code, 404)

    # -- station observations --------------------------------------------

    def _observations(self, station='station_a', **params):
        defaults = dict(variable='AIR_TEMP', start='2026-08-01T00:00:00+00:00', end='2026-08-01T00:12:00+00:00')
        return self.client.get(f'/api/v1/meteo/stations/{self.db.ids[station]}/observations',
                               params={**defaults, **params})

    def test_observations_return_celsius_temperature_without_conversion(self):
        body = self._observations().json()
        self.assertEqual({k: body['variable'][k] for k in ('code', 'display_name', 'unit', 'is_circular')},
                         {'code': 'AIR_TEMP', 'display_name': 'Air temperature', 'unit': '°C', 'is_circular': False})
        self.assertEqual([(o['observed_at'], o['value']) for o in body['observations']], [
            ('2026-08-01T00:00:00Z', 30.0),
            ('2026-08-01T00:05:00Z', 31.5),
            ('2026-08-01T00:10:00Z', 32.2),
        ])

    def test_observations_only_include_rows_where_the_variable_is_present(self):
        temperature = self._observations().json()['observations']
        humidity = self._observations(variable='REL_HUMIDITY').json()['observations']
        # 00:11 has humidity only, 00:05 temperature only.
        self.assertNotIn('2026-08-01T00:11:00Z', [o['observed_at'] for o in temperature])
        self.assertEqual([(o['observed_at'], o['value']) for o in humidity], [
            ('2026-08-01T00:00:00Z', 40.0),
            ('2026-08-01T00:10:00Z', 45.0),
            ('2026-08-01T00:11:00Z', 50.0),
        ])
        self.assertTrue(all(o['value'] is not None for o in temperature + humidity))

    def test_observations_registered_at_is_preserved_or_null(self):
        observations = self._observations().json()['observations']
        self.assertEqual(observations[0]['registered_at'], '2026-08-01T00:01:30Z')
        self.assertIsNone(observations[1]['registered_at'])

    def test_observations_station_carries_source_and_network(self):
        station = self._observations(station='station_c').json()['station']
        self.assertEqual(station['code'], 'S1')
        self.assertEqual(station['source']['code'], 'SRCB')
        self.assertEqual(station['network']['display_name'], 'Network Beta')

    def test_observations_interval_is_half_open(self):
        body = self._observations(end='2026-08-01T00:10:00+00:00').json()
        self.assertEqual([o['observed_at'] for o in body['observations']],
                         ['2026-08-01T00:00:00Z', '2026-08-01T00:05:00Z'])

    def test_observations_pagination(self):
        first = self._observations(limit=2, offset=0).json()
        self.assertEqual(first['pagination'], {'limit': 2, 'offset': 0, 'returned': 2, 'has_more': True})
        last = self._observations(limit=2, offset=2).json()
        self.assertEqual(last['pagination'], {'limit': 2, 'offset': 2, 'returned': 1, 'has_more': False})
        self.assertEqual([o['observed_at'] for o in first['observations'] + last['observations']],
                         [o['observed_at'] for o in self._observations().json()['observations']])

    def test_observations_carry_their_context(self):
        body = self._observations().json()
        self.assertEqual({o['context_code'] for o in body['observations']}, {'INSTANT_2M'})
        self.assertEqual([c['code'] for c in body['contexts']], ['INSTANT_2M'])

    def test_accumulations_expose_their_period_and_keep_valid_zeros(self):
        body = self._observations(station='station_c', variable='PRECIPITATION',
                                  end='2026-08-01T00:30:00+00:00').json()
        self.assertEqual([(o['observed_at'], o['value']) for o in body['observations']],
                         [('2026-08-01T00:00:00Z', 0.0), ('2026-08-01T00:15:00Z', 1.2)])
        self.assertEqual(body['contexts'][0]['processing'], 'sum')
        self.assertEqual(body['contexts'][0]['period_seconds'], 900)
        self.assertEqual(body['variable']['unit'], 'mm')

    def test_empty_series_is_a_valid_empty_page(self):
        body = self._observations(station='station_b', variable='PRECIPITATION').json()
        self.assertEqual((body['observations'], body['contexts']), ([], []))
        self.assertFalse(body['pagination']['has_more'])

    def test_observations_invalid_input(self):
        self.assertEqual(self._observations(start='2026-08-01T00:10:00+00:00',
                                             end='2026-08-01T00:00:00+00:00').status_code, 422)
        self.assertEqual(self._observations(variable='B12101').status_code, 422)
        self.assertEqual(self._observations(variable='temperature').status_code, 422)
        unknown = self._observations(variable='pressure')
        self.assertEqual(unknown.status_code, 422)
        self.assertIn('AIR_TEMP', unknown.json()['detail'])
        response = self.client.get('/api/v1/meteo/stations/999999/observations',
                                    params=dict(variable='AIR_TEMP', start='2026-08-01T00:00:00+00:00',
                                                end='2026-08-01T00:10:00+00:00'))
        self.assertEqual(response.status_code, 404)

    # -- availability ------------------------------------------------------

    def _availability(self, **params):
        return self.client.get('/api/v1/meteo/availability', params=params).json()

    def test_availability_counts_only_the_selected_variable(self):
        temperature = self._availability(variable='AIR_TEMP')
        self.assertEqual(temperature['count'], 5)
        self.assertEqual(temperature['first_observed_at'], '2026-08-01T00:00:00Z')
        self.assertEqual(temperature['last_observed_at'], '2026-08-01T00:10:00Z')
        humidity = self._availability(variable='REL_HUMIDITY')
        self.assertEqual(humidity['count'], 6)
        self.assertEqual(humidity['last_observed_at'], '2026-08-01T00:11:00Z')

    def test_availability_filters_by_station_network_source_and_bbox(self):
        self.assertEqual(self._availability(variable='AIR_TEMP', station=self.db.ids['station_b'])['count'], 1)
        self.assertEqual(self._availability(variable='REL_HUMIDITY', station=self.db.ids['station_b'])['count'], 2)
        self.assertEqual(self._availability(variable='AIR_TEMP', network='BETA')['count'], 1)
        self.assertEqual(self._availability(variable='AIR_TEMP', source='SRCA')['count'], 4)
        scoped = self._availability(variable='AIR_TEMP', bbox='10.9,42.9,11.1,43.1')
        self.assertEqual(scoped['count'], 3)
        self.assertEqual(scoped['filters']['bbox'], [10.9, 42.9, 11.1, 43.1])
        self.assertEqual((scoped['filters']['spatial_mode'], scoped['filters']['circle']), ('bbox', None))

    def test_availability_with_no_matching_data_has_null_extent(self):
        body = self._availability(variable='AIR_TEMP', network='NOPE')
        self.assertEqual((body['count'], body['first_observed_at'], body['last_observed_at']), (0, None, None))

    # -- layers/observations -----------------------------------------------

    def _layer(self, **params):
        params = {'variable': 'AIR_TEMP', 'at': '2026-08-01T00:10:00+00:00', 'max_age_seconds': 600, **params}
        return self.client.get('/api/v1/meteo/layers/observations', params=params)

    def _layer_by_station(self, **params):
        return {f['properties']['station_display_name']: f for f in self._layer(**params).json()['features']}

    def test_layer_selects_latest_present_value_one_per_station(self):
        by_station = self._layer_by_station()
        self.assertEqual(set(by_station), {'Station Alpha', 'Station Beta', 'Station Gamma'})
        alpha = by_station['Station Alpha']['properties']
        self.assertEqual((alpha['value'], alpha['unit'], alpha['age_seconds']), (32.2, '°C', 0))
        # Beta's 00:07 row has humidity only: its temperature is the 00:03 one.
        beta = by_station['Station Beta']['properties']
        self.assertEqual((beta['value'], beta['observed_at'], beta['age_seconds']),
                         (28.0, '2026-08-01T00:03:00Z', 420))

    def test_layer_humidity_does_not_use_temperature_only_rows(self):
        by_station = self._layer_by_station(variable='REL_HUMIDITY')
        self.assertEqual(by_station['Station Beta']['properties']['value'], 60.0)
        self.assertEqual(by_station['Station Beta']['properties']['unit'], '%')
        # At 00:05 exactly, Alpha has temperature but no humidity.
        exact = self._layer_by_station(variable='REL_HUMIDITY', at='2026-08-01T00:05:00+00:00', max_age_seconds=0)
        self.assertEqual(exact, {})
        exact_temperature = self._layer_by_station(at='2026-08-01T00:05:00+00:00', max_age_seconds=0)
        self.assertEqual(set(exact_temperature), {'Station Alpha'})

    def test_layer_feature_describes_station_source_network_and_timestamps(self):
        feature = self._layer_by_station(at='2026-08-01T00:00:00+00:00', max_age_seconds=0)['Station Alpha']
        self.assertEqual(feature['geometry']['coordinates'], [11.0, 43.0])
        properties = feature['properties']
        self.assertEqual(properties['station_code'], 'S1')
        self.assertEqual(properties['station_elevation'], 120.5)
        self.assertEqual(properties['source'], {'pkid': self.db.ids['source_a'], 'code': 'SRCA',
                                                'display_name': 'Source A'})
        self.assertEqual(properties['network']['code'], 'ALPHA')
        self.assertEqual(properties['registered_at'], '2026-08-01T00:01:30Z')
        self.assertEqual(properties['variable_code'], 'AIR_TEMP')
        self.assertEqual(properties['variable_display_name'], 'Air temperature')
        self.assertEqual(properties['context'], {
            'code': 'INSTANT_2M', 'processing': 'instant', 'period_seconds': None,
            'level_type': 'height_above_ground', 'level_height': 2.0,
            'description': 'Instantaneous value at 2 m above ground (DB-All.e level 103/2000 mm, time range 254)'})
        later = self._layer_by_station()['Station Alpha']['properties']
        self.assertIsNone(later['registered_at'])

    def test_layer_never_selects_a_future_value(self):
        alpha = self._layer_by_station(at='2026-08-01T00:04:00+00:00', max_age_seconds=100000)['Station Alpha']
        self.assertEqual(alpha['properties']['value'], 30.0)

    def test_layer_filters_by_scope_and_echoes_it(self):
        body = self._layer(network='ALPHA', source='SRCA').json()
        self.assertEqual({f['properties']['station_display_name'] for f in body['features']},
                         {'Station Alpha', 'Station Beta'})
        self.assertEqual(body['meta']['scope'], {'network': 'ALPHA', 'source': 'SRCA', 'spatial_mode': 'none',
                                                 'bbox': None, 'circle': None})
        self.assertEqual(body['meta']['variable']['unit'], '°C')
        boxed = self._layer(bbox='11.5,43.5,12.5,44.5').json()
        self.assertEqual([f['properties']['station_display_name'] for f in boxed['features']], ['Station Gamma'])

    def test_layer_valid_request_with_no_results_is_an_empty_collection(self):
        response = self._layer(at='2026-08-01T01:00:00+00:00', max_age_seconds=0)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['features'], [])

    def test_layer_rejects_legacy_or_unknown_variables(self):
        self.assertEqual(self._layer(variable='B12101').status_code, 422)
        self.assertEqual(self._layer(variable='temperature').status_code, 422)

    def test_layer_of_another_variable_never_mixes_rows(self):
        by_station = self._layer_by_station(variable='WIND_DIRECTION')
        self.assertEqual(set(by_station), {'Station Beta'})
        beta = by_station['Station Beta']['properties']
        self.assertEqual((beta['value'], beta['unit'], beta['context']['level_height']), (350.0, '°', 10.0))
        precipitation = self._layer_by_station(variable='PRECIPITATION', at='2026-08-01T00:05:00+00:00')
        self.assertEqual(precipitation['Station Gamma']['properties']['value'], 0.0)

    def test_layer_max_features_guard_rejects_instead_of_truncating(self):
        app = create_app(self.db.settings(max_layer_features=1))
        with TestClient(app) as client:
            response = client.get('/api/v1/meteo/layers/observations', params=dict(
                variable='AIR_TEMP', at='2026-08-01T00:10:00+00:00', max_age_seconds=600))
        self.assertEqual(response.status_code, 422)
        self.assertIn('narrow', response.json()['detail'])


if __name__ == '__main__':
    unittest.main()
