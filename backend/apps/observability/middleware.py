import time

from apps.observability import metrics, tracing


class TracingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = getattr(request, "request_id", "")
        with tracing.span(
            "http.request",
            attributes={
                "http.method": request.method,
                "http.target": request.path,
                "http.request_id": str(request_id),
            },
        ) as span:
            try:
                response = self.get_response(request)
            except Exception as exc:  # noqa: BLE001
                try:
                    span.record_exception(exc)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    import sentry_sdk

                    sentry_sdk.capture_exception(exc)
                except Exception:  # noqa: BLE001
                    pass
                raise
            try:
                span.set_attribute("http.status_code", response.status_code)
            except Exception:  # noqa: BLE001
                pass
            return response


class MetricsMiddleware:
    """Count requests and record total request time for /metrics/."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.monotonic()
        status_code = 500
        try:
            response = self.get_response(request)
            status_code = response.status_code
            return response
        finally:
            if not request.path.startswith("/metrics"):
                metrics.record_request(
                    request.method, status_code, time.monotonic() - started
                )
