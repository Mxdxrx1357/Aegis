"""Optional OpenTelemetry tracing.

The module works whether or not the ``opentelemetry`` package is installed.
When ``OTEL_ENABLED`` is false or the package is missing, every span is a
no-op, so callers can use tracing unconditionally. Tests inject a fake tracer
via :func:`set_tracer`.
"""

from __future__ import annotations

import os

OTEL_ENABLED = os.environ.get("OTEL_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
OTEL_SERVICE_NAME = os.environ.get("OTEL_SERVICE_NAME", "aegis").strip() or "aegis"
OTEL_EXPORTER_OTLP_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()


class _NoopSpan:
    def set_attribute(self, key, value):
        return None

    def set_status(self, *args, **kwargs):
        return None

    def record_exception(self, exc):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class _NoopTracer:
    def start_as_current_span(self, name, attributes=None):
        return _NoopSpan()


_tracer = _NoopTracer()
_configured = False


def _build_tracer():
    if not OTEL_ENABLED:
        return _NoopTracer()
    try:
        from opentelemetry import trace as otel_trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
    except Exception:  # noqa: BLE001 - optional dependency.
        return _NoopTracer()
    try:
        resource = Resource.create({"service.name": OTEL_SERVICE_NAME})
        provider = TracerProvider(resource=resource)
        if OTEL_EXPORTER_OTLP_ENDPOINT:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )
                from opentelemetry.sdk.trace.export import BatchSpanProcessor

                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=OTEL_EXPORTER_OTLP_ENDPOINT))
                )
            except Exception:  # noqa: BLE001 - exporter optional.
                pass
        otel_trace.set_tracer_provider(provider)
        return otel_trace.get_tracer(OTEL_SERVICE_NAME)
    except Exception:  # noqa: BLE001
        return _NoopTracer()


def configure_tracing():
    global _tracer, _configured
    if _configured:
        return _tracer
    _tracer = _build_tracer()
    _configured = True
    return _tracer


def get_tracer():
    if not _configured:
        configure_tracing()
    return _tracer


def set_tracer(tracer):
    """Inject a tracer, mainly for tests."""
    global _tracer, _configured
    _tracer = tracer
    _configured = True


def reset_tracing():
    global _tracer, _configured
    _tracer = _NoopTracer()
    _configured = False


def span(name, attributes=None):
    """Return a context manager span. Use as ``with span(...):``."""
    tracer = get_tracer()
    return tracer.start_as_current_span(name, attributes=attributes or {})