from apps.observability.tracing import get_tracer


class TracingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tracer = get_tracer()
        request_id = getattr(request, "request_id", "")
        span = tracer.start_as_current_span(
            "http.request",
            attributes={
                "http.method": request.method,
                "http.target": request.path,
                "http.request_id": str(request_id),
            },
        )
        with span:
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