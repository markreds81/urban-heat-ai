"""Contract tests for the "Around Arezzo" circular filter (`radius_km`) on
every station-scoped endpoint, against a disposable database with synthetic
stations placed around the conventional centre (app.geo.AREZZO_CENTER_LON_LAT).
Never run against real meteorological data.
"""
import os
import unittest

from fastapi.testclient import TestClient

from app.geo import AREZZO_CENTER_LON_LAT
from app.main import create_app
from .helpers import DisposableDatabase, ts

CENTER_LON, CENTER_LAT = AREZZO_CENTER_LON_LAT
AT = '2026-08-01T12:00:00+00:00'

# (code, network code, lon, lat, observations: (variable, ISO instant, value)).
# Networks come from database/init/03-data.sql. Distances from the centre are
# geodesic (WGS84): NEAR about 5 km north, EDGE about 20 km east, FAR (Florence)
# about 60 km north-west.
STATIONS = (
    ('CENTER', 'STA', CENTER_LON, CENTER_LAT,
     (('AIR_TEMP', '2026-08-01T12:00:00', 30.0), ('REL_HUMIDITY', '2026-08-01T12:00:00', 40.0))),
    ('NEAR', 'AQ', CENTER_LON, CENTER_LAT + 0.045, (('AIR_TEMP', '2026-08-01T11:55:00', 29.0),)),
    ('EDGE', 'AQ', CENTER_LON + 0.247, CENTER_LAT, (('AIR_TEMP', '2026-08-01T11:00:00', 28.0),)),
    ('FAR', 'SIR', 11.2558, 43.7696, (('AIR_TEMP', '2026-08-01T12:00:00', 31.0),)),
)


@unittest.skipUnless(os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for a disposable PostgreSQL test database')
class AroundArezzoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = DisposableDatabase(seed=False).__enter__()
        with cls.db.connect() as conn:
            for code, network, lon, lat, observations in STATIONS:
                station = conn.execute('''
                    INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, geom)
                    SELECT pkid, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)
                    FROM uhai.meteo_network WHERE code = %s RETURNING pkid''',
                    (code, code, lon, lat, network)).fetchone()[0]
                for variable, observed_at, value in observations:
                    conn.execute('''
                        INSERT INTO uhai.meteo_observation
                            (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value)
                        SELECT %s, v.pkid, c.pkid, %s, %s FROM uhai.meteo_variable v, uhai.meteo_context c
                        WHERE v.code = %s AND c.code = 'INSTANT_UNKNOWN_LEVEL' ''',
                        (station, ts(observed_at), value, variable))
            # Geodesic distance of EDGE from the centre, in metres, computed
            # by PostGIS exactly as the filter does (WGS84 spheroid).
            cls.edge_metres = conn.execute('''
                SELECT ST_Distance(s.geom::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography)
                FROM uhai.meteo_station s WHERE s.code = 'EDGE' ''', (CENTER_LON, CENTER_LAT)).fetchone()[0]
        cls.client = TestClient(create_app(cls.db.settings()))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.db.__exit__(None, None, None)

    def _get(self, path, **params):
        return self.client.get(f'/api/v1/meteo{path}', params=params)

    def _station_codes(self, **params):
        body = self._get('/stations', **params).json()
        return {feature['properties']['code'] for feature in body['features']}

    def _layer_codes(self, **params):
        query = dict(variable='AIR_TEMP', at=AT, max_age_seconds=7200)
        query.update(params)
        body = self._get('/layers/observations', **query).json()
        return {feature['properties']['station_code'] for feature in body['features']}

    def test_inside_outside_and_centre(self):
        self.assertEqual(self._station_codes(radius_km=30), {'CENTER', 'NEAR', 'EDGE'})
        self.assertEqual(self._station_codes(radius_km=0.001), {'CENTER'})
        self.assertEqual(self._station_codes(radius_km=100), {'CENTER', 'NEAR', 'EDGE', 'FAR'})

    def test_decimal_radius(self):
        self.assertAlmostEqual(self.edge_metres, 20_000, delta=200)  # sanity check of the fixture
        self.assertEqual(self._station_codes(radius_km=5.5), {'CENTER', 'NEAR'})
        self.assertEqual(self._station_codes(radius_km=4.5), {'CENTER'})

    def test_border_is_included_within_numerical_precision(self):
        # 1 mm beyond / short of the exact geodesic distance of EDGE.
        edge_km = self.edge_metres / 1000
        self.assertIn('EDGE', self._station_codes(radius_km=edge_km + 1e-6))
        self.assertNotIn('EDGE', self._station_codes(radius_km=edge_km - 1e-6))

    def test_without_radius_the_whole_network_is_returned(self):
        self.assertEqual(self._station_codes(), {'CENTER', 'NEAR', 'EDGE', 'FAR'})

    def test_invalid_radius_is_rejected(self):
        for value in ('0', '-1', 'nan', 'NaN', 'inf', '-inf', '', 'abc', '1000.5'):
            with self.subTest(radius_km=value):
                self.assertEqual(self._get('/stations', radius_km=value).status_code, 422)
                self.assertEqual(self._get('/layers/observations', variable='AIR_TEMP', at=AT,
                                           max_age_seconds=60, radius_km=value).status_code, 422)
        self.assertEqual(self._get('/stations', radius_km=1000).status_code, 200)

    def test_bbox_and_radius_together_are_rejected_everywhere(self):
        both = dict(bbox='11,43,12,44', radius_km=30)
        requests = (
            ('/stations', {}),
            ('/availability', dict(variable='AIR_TEMP')),
            ('/availability/buckets', dict(variable='AIR_TEMP', granularity='day',
                                           start='2026-08-01T00:00:00+00:00', end='2026-08-02T00:00:00+00:00')),
            ('/availability/instant', dict(variable='AIR_TEMP', at=AT, max_age_seconds=60)),
            ('/layers/observations', dict(variable='AIR_TEMP', at=AT, max_age_seconds=60)),
        )
        for path, params in requests:
            with self.subTest(path=path):
                response = self._get(path, **params, **both)
                self.assertEqual(response.status_code, 422)
                self.assertIn('mutually exclusive', response.json()['detail'])

    def test_same_stations_in_every_endpoint(self):
        radius = dict(radius_km=25)
        expected = {'CENTER', 'NEAR', 'EDGE'}
        self.assertEqual(self._station_codes(**radius), expected)
        self.assertEqual(self._layer_codes(**radius), expected)
        availability = self._get('/availability', variable='AIR_TEMP', **radius).json()
        self.assertEqual(availability['count'], 3)
        buckets = self._get('/availability/buckets', variable='AIR_TEMP', granularity='day',
                            start='2026-08-01T00:00:00+00:00', end='2026-08-02T00:00:00+00:00', **radius).json()
        self.assertEqual((buckets['buckets'][0]['station_count'], buckets['buckets'][0]['observation_count']), (3, 3))
        instant = self._get('/availability/instant', variable='AIR_TEMP', at=AT, max_age_seconds=7200,
                            **radius).json()
        self.assertEqual((instant['exact_station_count'], instant['window_station_count']), (1, 3))

    def test_scope_echo_describes_the_applied_circle(self):
        expected = {'network': None, 'source': None, 'spatial_mode': 'circle', 'bbox': None,
                    'circle': {'center': [CENTER_LON, CENTER_LAT], 'radius_km': 12.5, 'crs': 'EPSG:4326'}}
        layer = self._get('/layers/observations', variable='AIR_TEMP', at=AT, max_age_seconds=60,
                          radius_km=12.5).json()
        self.assertEqual(layer['meta']['scope'], expected)
        instant = self._get('/availability/instant', variable='AIR_TEMP', at=AT, max_age_seconds=60,
                            radius_km=12.5).json()
        self.assertEqual(instant['scope'], expected)
        buckets = self._get('/availability/buckets', variable='AIR_TEMP', granularity='hour',
                            start='2026-08-01T00:00:00+00:00', end='2026-08-01T01:00:00+00:00', radius_km=12.5).json()
        self.assertEqual(buckets['scope'], expected)
        filters = self._get('/availability', variable='AIR_TEMP', radius_km=12.5).json()['filters']
        self.assertEqual(filters, {**expected, 'station': None})

    def test_combines_with_source_network_variable_and_tolerance(self):
        self.assertEqual(self._station_codes(radius_km=30, network='AQ'), {'NEAR', 'EDGE'})
        self.assertEqual(self._station_codes(radius_km=30, source='SKYTEL'), {'CENTER'})
        self.assertEqual(self._station_codes(radius_km=30, source='MH'), set())
        self.assertEqual(self._layer_codes(radius_km=30, variable='REL_HUMIDITY'), {'CENTER'})
        # EDGE's only reading is one hour old: outside a 10-minute tolerance.
        self.assertEqual(self._layer_codes(radius_km=30, max_age_seconds=600), {'CENTER', 'NEAR'})
        self.assertEqual(self._layer_codes(radius_km=30, network='AQ', max_age_seconds=600), {'NEAR'})

    def test_station_detail_and_history_ignore_the_scope(self):
        far = self._get('/stations', radius_km=100).json()['features']
        far_pkid = next(f['properties']['pkid'] for f in far if f['properties']['code'] == 'FAR')
        self.assertEqual(self._get(f'/stations/{far_pkid}').status_code, 200)
        history = self._get(f'/stations/{far_pkid}/observations', variable='AIR_TEMP',
                            start='2026-08-01T00:00:00+00:00', end='2026-08-02T00:00:00+00:00').json()
        self.assertEqual(len(history['observations']), 1)


if __name__ == '__main__':
    unittest.main()
