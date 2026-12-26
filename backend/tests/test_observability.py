from unittest.mock import MagicMock

from django.test import RequestFactory, TestCase

from apps.observability import metrics, tracing
from apps.observability.middleware import MetricsMiddleware, TracingMiddleware


class ObservabilityMetricsTests(TestCase):
    def setUp(self):
        metrics.reset_metrics()

    def test_record_and_render_metrics(self):
        metrics.record_request("GET", 200, 0.12)
        text = metrics.render_metrics()
        self.assertIn("aegis_http_requests_total", text)
        self.assertIn('method="GET"', text)
        self.assertIn('status="200"', text)

    def test_render_metrics_includes_db_gauges_or_empty(self):
        text = metrics.render_metrics()
        # Either DB gauges present or not (migrations may not be applied in test DB, but they are).
        self.assertIn("aegis_metrics_shared_counters", text)

    def test_reset_clears_counters(self):
        metrics.record_request("POST", 500, 0.05)
        metrics.reset_metrics()
        text = metrics.render_metrics()
        self.assertNotIn('method="POST"', text)


class ObservabilityTracingTests(TestCase):
    def setUp(self):
        tracing.reset_tracing()

    def test_noop_span_context_manager(self):
        with tracing.span("test.span", attributes={"k": "v"}) as span:
            span.set_attribute("x", 1)
            span.record_exception(ValueError("boom"))
        # No exception raised.

    def test_set_tracer_injection(self):
        fake_tracer = MagicMock()
        fake_span = MagicMock()
        fake_tracer.start_as_current_span.return_value = fake_span
        tracing.set_tracer(fake_tracer)
        with tracing.span("x") as span:
            pass
        fake_tracer.start_as_current_span.assert_called()
        tracing.reset_tracing()

    def test_get_tracer_returns_noop_by_default(self):
        tracing.reset_tracing()
        tracer = tracing.get_tracer()
        self.assertTrue(hasattr(tracer, "start_as_current_span"))


class ObservabilityMiddlewareTests(TestCase):
    def test_tracing_middleware_calls_get_response(self):
        def get_response(request):
            from django.http import HttpResponse

            return HttpResponse("ok", status=200)

        mw = TracingMiddleware(get_response)
        request = RequestFactory().get("/foo/")
        resp = mw(request)
        self.assertEqual(resp.status_code, 200)

    def test_metrics_middleware_records_request(self):
        metrics.reset_metrics()

        def get_response(request):
            from django.http import HttpResponse

            return HttpResponse("ok", status=204)

        mw = MetricsMiddleware(get_response)
        request = RequestFactory().get("/bar/")
        resp = mw(request)
        self.assertEqual(resp.status_code, 204)
        text = metrics.render_metrics()
        self.assertIn('status="204"', text)