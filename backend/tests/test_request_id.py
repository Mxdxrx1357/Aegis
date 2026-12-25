from django.test import TestCase


class RequestIdMiddlewareTests(TestCase):
    def test_echoes_supplied_request_id(self):
        response = self.client.get("/healthz/", HTTP_X_REQUEST_ID="abc-123")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Request-ID"], "abc-123")

    def test_generates_request_id_when_missing(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["X-Request-ID"])
        self.assertEqual(len(response["X-Request-ID"]), 32)

    def test_rejects_unsafe_request_id(self):
        response = self.client.get(
            "/healthz/", HTTP_X_REQUEST_ID="bad\r\nvalue"
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response["X-Request-ID"], "bad\r\nvalue")
        self.assertEqual(len(response["X-Request-ID"]), 32)