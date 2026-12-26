"""Small Prometheus text-format metrics collector.

Uses only process memory for request counters and reads DB gauges at scrape
time. This avoids a hard dependency on prometheus_client.
"""

from __future__ import annotations

import threading
from collections import defaultdict

from django.http import HttpResponse
from django.views import View

_LOCK = threading.Lock()
_REQUESTS = defaultdict(int)
_LATENCY_SUM = defaultdict(float)


def _escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def reset_metrics() -> None:
    with _LOCK:
        _REQUESTS.clear()
        _LATENCY_SUM.clear()


def record_request(method: str, status_code: int, duration_seconds: float) -> None:
    key = (method.upper(), str(status_code))
    with _LOCK:
        _REQUESTS[key] += 1
        _LATENCY_SUM[key] += max(duration_seconds, 0.0)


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
        pending_deliveries = AlertDelivery.objects.filter(
            delivered_at__isnull=True
        ).count()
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
    lines = [
        "# HELP aegis_http_requests_total HTTP requests by method and status.",
        "# TYPE aegis_http_requests_total counter",
    ]
    with _LOCK:
        requests_snapshot = dict(_REQUESTS)
        latency_snapshot = dict(_LATENCY_SUM)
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
    return "\n".join(lines) + "\n"


class MetricsView(View):
    """Expose Prometheus text metrics at /metrics/."""

    http_method_names = ["get", "head"]

    def get(self, request, *args, **kwargs):
        return HttpResponse(render_metrics(), content_type="text/plain; version=0.0.4")
