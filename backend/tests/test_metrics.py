from unittest import mock

from django.test import Client, TestCase

from apps.observability import metrics
from apps.observability.metrics import reset_metrics


class _FakePipeline:
    def __init__(self, client):
        self.client = client
        self.calls = []

    def hincrby(self, key, field, amount):
        self.calls.append(("hincrby", key, field, amount))
        return self

    def hincrbyfloat(self, key, field, amount):
        self.calls.append(("hincrbyfloat", key, field, amount))
        return self

    def execute(self):
        for name, key, field, amount in self.calls:
            getattr(self.client, name)(key, field, amount)
        return []


class FakeRedis:
    """In-memory stand-in for the Redis hash commands used by metrics."""

    def __init__(self):
        self.hashes: dict[str, dict[str, str]] = {}
        self.fail = False
        self.closed = False

    def hincrby(self, key, field, amount):
        if self.fail:
            raise ConnectionError("redis down")
        bucket = self.hashes.setdefault(key, {})
        bucket[field] = str(int(bucket.get(field, "0")) + amount)
        return int(bucket[field])

    def hincrbyfloat(self, key, field, amount):
        if self.fail:
            raise ConnectionError("redis down")
        bucket = self.hashes.setdefault(key, {})
        bucket[field] = str(float(bucket.get(field, "0.0")) + amount)
        return float(bucket[field])

    def pipeline(self):
        return _FakePipeline(self)

    def hgetall(self, key):
        if self.fail:
            raise ConnectionError("redis down")
        return dict(self.hashes.get(key, {}))

    def delete(self, *keys):
        if self.fail:
            raise ConnectionError("redis down")
        for key in keys:
            self.hashes.pop(key, None)

    def close(self):
        self.closed = True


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
        self.assertIn("aegis_sandbox_runs_running", body)
        self.assertIn('aegis_sandbox_runs_24h{status="succeeded"}', body)

    def test_metrics_scrape_is_not_counted(self):
        self.client.get("/metrics/")
        body = self.client.get("/metrics/").content.decode()
        self.assertNotIn('method="GET",status="200"} 1\naegis_http', body)
        self.assertIn("aegis_http_requests_total", body)

    def test_process_memory_fallback_is_documented_by_gauge(self):
        with mock.patch(
            "apps.observability.metrics._get_redis", return_value=None
        ):
            self.client.get("/healthz/")
            body = self.client.get("/metrics/").content.decode()
        self.assertIn("aegis_metrics_shared_counters 0", body)

    def test_shared_redis_counters_are_used_across_workers(self):
        fake = FakeRedis()
        with mock.patch(
            "apps.observability.metrics._get_redis", return_value=fake
        ):
            self.client.get("/healthz/")
            body = self.client.get("/metrics/").content.decode()
            self.assertIn("aegis_metrics_shared_counters 1", body)
            self.assertIn('aegis_http_requests_total{method="GET",status="200"} 1', body)
            # A second worker reads the same counters from the shared store.
            reset_local = metrics._REQUESTS
            metrics._REQUESTS = metrics.defaultdict(int)
            try:
                second = self.client.get("/metrics/").content.decode()
            finally:
                metrics._REQUESTS = reset_local
            self.assertIn('aegis_http_requests_total{method="GET",status="200"} 1', second)

    def test_redis_failure_falls_back_to_process_memory(self):
        fake = FakeRedis()
        fake.fail = True
        with mock.patch(
            "apps.observability.metrics._get_redis", return_value=fake
        ):
            self.client.get("/healthz/")
            body = self.client.get("/metrics/").content.decode()
        self.assertIn("aegis_metrics_shared_counters 0", body)
        self.assertIn('aegis_http_requests_total{method="GET",status="200"} 1', body)
