"""Health/readiness contract. No live database is required: /health never
touches it, and the /ready-unavailable case points at a deliberately closed
port instead of a real server.
"""
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class HealthTests(unittest.TestCase):
    def test_health_does_not_touch_the_database(self):
        app = create_app(Settings(pg_host='127.0.0.1', pg_port='1'))
        with TestClient(app) as client:
            response = client.get('/health')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_ready_reports_unavailable_without_leaking_details(self):
        app = create_app(Settings(pg_host='127.0.0.1', pg_port='1'))
        with TestClient(app) as client:
            response = client.get('/ready')
        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body, {'status': 'unavailable'})
        self.assertNotIn('password', str(body).lower())


if __name__ == '__main__':
    unittest.main()
