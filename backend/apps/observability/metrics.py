"""Small Prometheus text-format metrics collector.

Request counters and request-time sums are stored in Redis when
``EVENTS_REDIS_URL`` is a ``redis://`` URL. All web workers share those
counters, so the values do not reset per worker and do not depend on which
worker serves ``/metrics/``. When no Redis URL is set (for example in tests)
or Redis cannot be reached, the counters stay in process memory. In that
mode each worker keeps its own counters and a restart resets them. The
``aegis_metrics_shared_counters`` gauge shows if the shared Redis counters
were used for the last scrape (1 = shared, 0 = process memory).

Database gauges are read at scrape time. This avoids a hard dependency on
prometheus_client.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from django.http import HttpResponse
from django.views import View

_LOCK = threading.Lock()
_REQUESTS = defaultdict(int)
_LATENCY_SUM = defaultdict(float)

_REQUESTS_KEY = "aegis:metrics:http_requests"
_LATENCY_KEY = "aegis:metrics:http_latency_seconds"
_RETRY_SECONDS = 5.0

_redis_client = None
_redis_lock = threading.Lock()
_redis_unavailable_until = 0.0


def _redis_url() -> str:
    try:
        from django.conf import settings

        url = getattr(settings, "EVENTS_REDIS_URL", "")
    except Exception:  # noqa: BLE001 - keep metrics usable without settings
        return ""
    url = str(url or "").strip()
    return url if url.startswith(("redis://", "rediss://")) else ""


def _get_redis(*, force: bool = False):
    """Return a shared Redis client, or None when no shared store is usable."""
    global _redis_client, _redis_unavailable_until
    url = _redis_url()
    if not url:
        return None
    with _redis_lock:
        if time.monotonic() < _redis_unavailable_until and not force:
            return None
        if _redis_client is None:
            try:
                import redis

                _redis_client = redis.Redis.from_url(
                    url, socket_connect_timeout=0.25, socket_timeout=0.25
                )
            except Exception:  # noqa: BLE001 - fall back to process memory
                _redis_unavailable_until = time.monotonic() + _RETRY_SECONDS
                return None
        return _redis_client


def _mark_redis_failed() -> None:
    global _redis_client, _redis_unavailable_until
    with _redis_lock:
        if _redis_client is not None:
            try:
                _redis_client.close()
            except Exception:  # noqa: BLE001
                pass
        _redis_client = None
        _redis_unavailable_until = time.monotonic() + _RETRY_SECONDS


def _escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def reset_metrics() -> None:
    with _LOCK:
        _REQUESTS.clear()
        _LATENCY_SUM.clear()
    client = _get_redis()
    if client is not None:
        try:
            client.delete(_REQUESTS_KEY, _LATENCY_KEY)
        except Exception:  # noqa: BLE001 - local counters are cleared already
            _mark_redis_failed()


def record_request(method: str, status_code: int, duration_seconds: float) -> None:
    method = method.upper()
    status_code = str(status_code)
    duration = max(duration_seconds, 0.0)
    client = _get_redis()
    if client is not None:
        field = f"{method}:{status_code}"
        try:
            pipe = client.pipeline()
            pipe.hincrby(_REQUESTS_KEY, field, 1)
            pipe.hincrbyfloat(_LATENCY_KEY, field, duration)
            pipe.execute()
            return
        except Exception:  # noqa: BLE001 - keep the request counted locally
            _mark_redis_failed()
    key = (method, status_code)
    with _LOCK:
        _REQUESTS[key] += 1
        _LATENCY_SUM[key] += duration


def _redis_snapshots():
    """Return (requests, latency, shared) where shared means Redis was read."""
    client = _get_redis()
    if client is None:
        return {}, {}, False
    try:
        requests_raw = client.hgetall(_REQUESTS_KEY) or {}
        latency_raw = client.hgetall(_LATENCY_KEY) or {}
    except Exception:  # noqa: BLE001
        _mark_redis_failed()
        return {}, {}, False
    requests = {}
    for raw_field, raw_count in requests_raw.items():
        field = raw_field.decode() if isinstance(raw_field, bytes) else str(raw_field)
        count = float(raw_count.decode() if isinstance(raw_count, bytes) else raw_count)
        method, _, status_code = field.partition(":")
        requests[(method, status_code)] = int(count)
    latency = {}
    for raw_field, raw_total in latency_raw.items():
        field = raw_field.decode() if isinstance(raw_field, bytes) else str(raw_field)
        total = float(raw_total.decode() if isinstance(raw_total, bytes) else raw_total)
        method, _, status_code = field.partition(":")
        latency[(method, status_code)] = total
    return requests, latency, True


def _sandbox_run_gauges() -> list[str]:
    """Gauges for strategy sandbox runs: active now and the last 24 hours."""
    try:
        from datetime import timedelta

        from django.utils import timezone

        from apps.strategies.models import SandboxRunRecord

        now = timezone.now()
        since = now - timedelta(hours=24)
        running = SandboxRunRecord.objects.filter(
            status=SandboxRunRecord.Status.RUNNING
        ).count()
        recent = SandboxRunRecord.objects.filter(started_at__gte=since)
        counts = {
            status_value: recent.filter(status=status_value).count()
            for status_value in (
                SandboxRunRecord.Status.SUCCEEDED,
                SandboxRunRecord.Status.FAILED,
                SandboxRunRecord.Status.DENIED,
            )
        }
    except Exception:  # noqa: BLE001 - migrations may not be applied yet.
        return []
    lines = [
        "# HELP aegis_sandbox_runs_running Sandbox strategy runs active right now.",
        "# TYPE aegis_sandbox_runs_running gauge",
        f"aegis_sandbox_runs_running {running}",
        "# HELP aegis_sandbox_runs_24h Sandbox strategy runs started in the last 24 hours by final status.",
        "# TYPE aegis_sandbox_runs_24h gauge",
    ]
    for status_value, count in counts.items():
        lines.append(f'aegis_sandbox_runs_24h{{status="{status_value}"}} {count}')
    return lines


def _db_gauges() -> list[str]:
    lines: list[str] = []
    try:
        from apps.backtesting.models import BacktestRun
        from apps.workspaces.models import Alert, AlertDelivery

        pending = BacktestRun.objects.filter(
            status__in=[BacktestRun.Status.PENDING, BacktestRun.Status.RUNNING]
        ).count()
        failed = BacktestRun.objects.filter(status=BacktestRun.Status.FAILED).count()
        open_alerts = Alert.objects.filter(is_resolved=False).count()
        pending_deliveries = AlertDelivery.objects.filter(status="pending").count()
    except Exception:  # noqa: BLE001 - migrations may not be applied yet.
        return lines
    lines.extend(
        [
            "# HELP aegis_backtests_pending Backtest runs that are queued or running.",
            "# TYPE aegis_backtests_pending gauge",
            f"aegis_backtests_pending {pending}",
            "# HELP aegis_backtests_failed Total failed backtest runs.",
            "# TYPE aegis_backtests_failed gauge",
            f"aegis_backtests_failed {failed}",
            "# HELP aegis_alerts_open Open workspace alerts.",
            "# TYPE aegis_alerts_open gauge",
            f"aegis_alerts_open {open_alerts}",
            "# HELP aegis_alert_deliveries_pending Alert deliveries not yet sent.",
            "# TYPE aegis_alert_deliveries_pending gauge",
            f"aegis_alert_deliveries_pending {pending_deliveries}",
        ]
    )
    return lines


def render_metrics() -> str:
    with _LOCK:
        requests_snapshot = defaultdict(int, _REQUESTS)
        latency_snapshot = defaultdict(float, _LATENCY_SUM)
    shared_requests, shared_latency, shared = _redis_snapshots()
    for key, count in shared_requests.items():
        requests_snapshot[key] += count
    for key, total in shared_latency.items():
        latency_snapshot[key] += total
    lines = [
        "# HELP aegis_metrics_shared_counters 1 when request counters come from the shared Redis store, 0 when they are per-process.",
        "# TYPE aegis_metrics_shared_counters gauge",
        f"aegis_metrics_shared_counters {1 if shared else 0}",
        "# HELP aegis_http_requests_total HTTP requests by method and status.",
        "# TYPE aegis_http_requests_total counter",
    ]
    for (method, status_code), count in sorted(requests_snapshot.items()):
        labels = f'method="{_escape(method)}",status="{_escape(status_code)}"'
        lines.append(f"aegis_http_requests_total{{{labels}}} {count}")
    lines.extend(
        [
            "# HELP aegis_http_request_duration_seconds_sum Total request time.",
            "# TYPE aegis_http_request_duration_seconds_sum counter",
        ]
    )
    for (method, status_code), total in sorted(latency_snapshot.items()):
        labels = f'method="{_escape(method)}",status="{_escape(status_code)}"'
        lines.append(f"aegis_http_request_duration_seconds_sum{{{labels}}} {total:.6f}")
    lines.extend(_db_gauges())
    lines.extend(_sandbox_run_gauges())
    return "\n".join(lines) + "\n"


class MetricsView(View):
    """Expose Prometheus text metrics at /metrics/."""

    http_method_names = ["get", "head"]

    def get(self, request, *args, **kwargs):
        return HttpResponse(render_metrics(), content_type="text/plain; version=0.0.4")
