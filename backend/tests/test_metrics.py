from django.test import Client, TestCase

from apps.observability.metrics import reset_metrics


class MetricsEndpointTests(TestCase):
    def setUp(self):
        reset_metrics()
        self.client = Client()

    def test_metrics_expose_requests_and_gauges(self):
        self.assertEqual(self.client.get("/healthz/").status_code, 200)
        response = self.client.get("/metrics/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('aegis_http_requests_total{method="GET",status="200"}', body)
        self.assertIn("aegis_http_request_duration_seconds_sum", body)
        self.assertIn("aegis_backtests_pending", body)
        self.assertIn("aegis_alerts_open", body)

    def test_metrics_scrape_is_not_counted(self):
        self.client.get("/metrics/")
        body = self.client.get("/metrics/").content.decode()
        self.assertNotIn('method="GET",status="200"} 1\naegis_http', body)
        self.assertIn("aegis_http_requests_total", body)
