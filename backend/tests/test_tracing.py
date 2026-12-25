from unittest.mock import MagicMock

from django.test import RequestFactory, TestCase

from apps.observability import tracing
from apps.observability.middleware import TracingMiddleware


class FakeSpan:
    def __init__(self):
        self.attributes = {}
        self.exceptions = []

    def set_attribute(self, key, value):
        self.attributes[key] = value

    def record_exception(self, exc):
        self.exceptions.append(exc)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class FakeTracer:
    def __init__(self):
        self.spans = []

    def start_as_current_span(self, name, attributes=None):
        span = FakeSpan()
        span.name = name
        span.initial_attributes = dict(attributes or {})
        self.spans.append(span)
        return span


class TracingTests(TestCase):
    def setUp(self):
        tracing.reset_tracing()
        self.tracer = FakeTracer()
        tracing.set_tracer(self.tracer)

    def tearDown(self):
        tracing.reset_tracing()

    def test_span_records_attributes(self):
        with tracing.span("work", attributes={"a": 1}):
            pass
        self.assertEqual(len(self.tracer.spans), 1)
        self.assertEqual(self.tracer.spans[0].name, "work")
        self.assertEqual(self.tracer.spans[0].initial_attributes, {"a": 1})

    def test_noop_tracer_does_not_raise(self):
        tracing.reset_tracing()
        # Default is noop because OTEL_ENABLED is false in tests.
        with tracing.span("noop"):
            pass

    def test_middleware_records_request_span(self):
        factory = RequestFactory()
        request = factory.get("/healthz/")
        request.request_id = "req-1"

        def get_response(req):
            from django.http import JsonResponse

            return JsonResponse({"ok": True})

        middleware = TracingMiddleware(get_response)
        response = middleware(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.tracer.spans), 1)
        span = self.tracer.spans[0]
        self.assertEqual(span.name, "http.request")
        self.assertEqual(span.initial_attributes["http.method"], "GET")
        self.assertEqual(span.initial_attributes["http.target"], "/healthz/")
        self.assertEqual(span.initial_attributes["http.request_id"], "req-1")
        self.assertEqual(span.attributes["http.status_code"], 200)

    def test_middleware_records_exception(self):
        factory = RequestFactory()
        request = factory.get("/healthz/")
        request.request_id = "req-2"

        def get_response(req):
            raise ValueError("boom")

        middleware = TracingMiddleware(get_response)
        with self.assertRaises(ValueError):
            middleware(request)
        self.assertEqual(len(self.tracer.spans[0].exceptions), 1)