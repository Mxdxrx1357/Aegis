from unittest import mock

from django.test import TestCase


class ReadyzEndpointTests(TestCase):
    def test_readyz_returns_ok_with_database_and_redis(self):
        fake_client = mock.MagicMock()
        with mock.patch("redis.from_url", return_value=fake_client):
            response = self.client.get("/readyz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["database"], "ok")
        self.assertEqual(response.json()["redis"], "ok")

    def test_readyz_returns_503_when_redis_fails(self):
        with mock.patch("redis.from_url", side_effect=RuntimeError("down")):
            response = self.client.get("/readyz/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["redis"], "unavailable")