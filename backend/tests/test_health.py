from unittest import mock

from django.test import TestCase


class HealthEndpointTests(TestCase):
    def test_healthz_returns_ok_without_login(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})

    def test_healthz_returns_503_when_database_fails(self):
        with mock.patch("config.views.connection.cursor", side_effect=RuntimeError("down")):
            response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(), {"status": "error", "database": "unavailable"}
        )

    def test_healthz_rejects_post(self):
        self.assertEqual(self.client.post("/healthz/").status_code, 405)
