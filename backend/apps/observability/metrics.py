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

import os
import sys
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

# Bar length per candle timeframe. Mirrors the durations used by the
# real-time stream so feed lag has the same meaning on every timeframe.
_FEED_BAR_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
    "1mo": 2592000,
}
_STREAM_EVENT_KEYS = {
    "late": "late_events",
    "duplicate": "duplicate_events",
    "delayed": "delayed_events",
}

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


def _market_gauges() -> list[str]:
    """Gauges for market data feeds, quality incidents and heartbeats."""
    lines: list[str] = []
    try:
        from datetime import timedelta

        from django.db.models import Count, Max
        from django.utils import timezone

        from apps.markets.models import Candle, MarketQualityIncident
        from apps.workspaces.models import ServiceHeartbeat
    except Exception:  # noqa: BLE001 - migrations may not be applied yet.
        return lines
    now = timezone.now()

    # Open quality incidents per reason. Every reason is emitted so the series
    # stays stable while a count is zero.
    try:
        incident_counts = {
            reason: 0 for reason, _label in MarketQualityIncident.Reason.choices
        }
        for row in (
            MarketQualityIncident.objects.filter(
                status=MarketQualityIncident.Status.OPEN
            )
            .values("reason")
            .annotate(total=Count("id"))
        ):
            if row["reason"] in incident_counts:
                incident_counts[row["reason"]] = row["total"]
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        incident_counts = None
    if incident_counts is not None:
        lines.extend(
            [
                "# HELP aegis_market_quality_incidents_open Open market data quality incidents by reason.",
                "# TYPE aegis_market_quality_incidents_open gauge",
            ]
        )
        for reason, total in sorted(incident_counts.items()):
            lines.append(
                f'aegis_market_quality_incidents_open{{reason="{_escape(reason)}"}} {total}'
            )

    # Feed lag: seconds since the latest stored bar closed, per exchange and
    # timeframe. Uses the bar start plus its duration, so a daily bar does not
    # look stale merely because the next day is still in progress.
    try:
        latest_rows = list(
            Candle.objects.filter(instrument__is_active=True)
            .values("instrument__exchange", "timeframe")
            .annotate(latest=Max("timestamp"))
        )
        lag_rows = []
        for row in latest_rows:
            timeframe = row["timeframe"]
            bar_seconds = _FEED_BAR_SECONDS.get(timeframe)
            latest = row["latest"]
            if bar_seconds is None or latest is None:
                continue
            closed_at = latest + timedelta(seconds=bar_seconds)
            lag = max(0, int((now - closed_at).total_seconds()))
            exchange = str(row["instrument__exchange"] or "").upper()
            lag_rows.append((exchange, timeframe, lag))
        lag_rows.sort()
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        lag_rows = None
    if lag_rows is not None:
        lines.extend(
            [
                "# HELP aegis_market_feed_lag_seconds Seconds since the latest stored market data bar closed, by exchange and timeframe.",
                "# TYPE aegis_market_feed_lag_seconds gauge",
            ]
        )
        for exchange, timeframe, lag in lag_rows:
            lines.append(
                f'aegis_market_feed_lag_seconds{{exchange="{_escape(exchange)}",'
                f'timeframe="{_escape(timeframe)}"}} {lag}'
            )

    # Service heartbeat age (NaN when a service never reported) and the
    # real-time stream worker's own counters from its latest heartbeat.
    try:
        heartbeats = {row.service: row for row in ServiceHeartbeat.objects.all()}
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        heartbeats = None
    if heartbeats is not None:
        lines.extend(
            [
                "# HELP aegis_service_heartbeat_age_seconds Seconds since a background service last reported; NaN when it never has.",
                "# TYPE aegis_service_heartbeat_age_seconds gauge",
            ]
        )
        for service in ServiceHeartbeat.Service.values:
            row = heartbeats.get(service)
            if row is None:
                value = "NaN"
            else:
                value = str(max(0, int((now - row.last_seen).total_seconds())))
            lines.append(
                f'aegis_service_heartbeat_age_seconds{{service="{_escape(service)}"}} {value}'
            )
        stream = heartbeats.get(ServiceHeartbeat.Service.REALTIME_STREAM)
        detail = stream.detail if stream is not None else {}
        if not isinstance(detail, dict):
            detail = {}

        def _detail_int(key: str) -> int:
            try:
                return max(0, int(detail.get(key) or 0))
            except (TypeError, ValueError):
                return 0

        lines.extend(
            [
                "# HELP aegis_realtime_stream_streams Market data streams the real-time worker currently follows.",
                "# TYPE aegis_realtime_stream_streams gauge",
                f"aegis_realtime_stream_streams {_detail_int('streams')}",
                "# HELP aegis_realtime_stream_connection_attempts Connection attempts made by the real-time stream worker since it started.",
                "# TYPE aegis_realtime_stream_connection_attempts gauge",
                f"aegis_realtime_stream_connection_attempts {_detail_int('connection_attempts')}",
                "# HELP aegis_realtime_stream_events Real-time stream event anomalies since the stream worker started (reset on restart).",
                "# TYPE aegis_realtime_stream_events gauge",
            ]
        )
        for kind, key in _STREAM_EVENT_KEYS.items():
            lines.append(
                f'aegis_realtime_stream_events{{kind="{kind}"}} {_detail_int(key)}'
            )
    return lines


def _paper_gauges() -> list[str]:
    """Gauges for paper order lifecycle, risk decisions and anomalies."""
    lines: list[str] = []
    try:
        from datetime import timedelta

        from django.db.models import Count
        from django.utils import timezone

        from apps.paper_trading.models import (
            PaperExecutionAnomaly,
            PaperOrder,
            PaperRiskDecision,
        )
    except Exception:  # noqa: BLE001 - migrations may not be applied yet.
        return lines
    now = timezone.now()
    since = now - timedelta(hours=24)

    # Current paper orders by status. Every status is emitted so dashboards
    # see a stable series while a status count is zero.
    try:
        order_counts = {status_value: 0 for status_value in PaperOrder.Status.values}
        for row in (
            PaperOrder.objects.values("status").annotate(total=Count("id"))
        ):
            if row["status"] in order_counts:
                order_counts[row["status"]] = row["total"]
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        order_counts = None
    if order_counts is not None:
        lines.extend(
            [
                "# HELP aegis_paper_orders Paper orders by current lifecycle status.",
                "# TYPE aegis_paper_orders gauge",
            ]
        )
        for status_value, total in sorted(order_counts.items()):
            lines.append(
                f'aegis_paper_orders{{status="{_escape(status_value)}"}} {total}'
            )

    # Risk-limit decisions in the last 24 hours by stage and outcome.
    try:
        decision_counts = {
            (stage, outcome): 0
            for stage in PaperRiskDecision.Stage.values
            for outcome in PaperRiskDecision.Outcome.values
        }
        for row in (
            PaperRiskDecision.objects.filter(created_at__gte=since)
            .values("stage", "outcome")
            .annotate(total=Count("id"))
        ):
            key = (row["stage"], row["outcome"])
            if key in decision_counts:
                decision_counts[key] = row["total"]
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        decision_counts = None
    if decision_counts is not None:
        lines.extend(
            [
                "# HELP aegis_paper_risk_decisions_24h Paper risk-limit decisions in the last 24 hours by stage and outcome.",
                "# TYPE aegis_paper_risk_decisions_24h gauge",
            ]
        )
        for (stage, outcome), total in sorted(decision_counts.items()):
            lines.append(
                f'aegis_paper_risk_decisions_24h{{stage="{_escape(stage)}",'
                f'outcome="{_escape(outcome)}"}} {total}'
            )

    # Order lifecycle timing: fills in the last 24 hours and the mean time
    # from order creation to fill. Latency is computed in Python because
    # SQLite and PostgreSQL differ in how they subtract timestamps.
    try:
        recent_fills = list(
            PaperOrder.objects.filter(
                status=PaperOrder.Status.FILLED, filled_at__gte=since
            ).values_list("created_at", "filled_at")
        )
        durations = [
            max(0.0, (filled - created).total_seconds())
            for created, filled in recent_fills
            if created is not None and filled is not None
        ]
        fill_count = len(durations)
        average_latency = sum(durations) / fill_count if fill_count else 0.0
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        fill_count = None
        average_latency = None
    if fill_count is not None:
        lines.extend(
            [
                "# HELP aegis_paper_order_fills_24h Paper orders filled in the last 24 hours.",
                "# TYPE aegis_paper_order_fills_24h gauge",
                f"aegis_paper_order_fills_24h {fill_count}",
                "# HELP aegis_paper_order_fill_latency_seconds_avg Mean seconds from order creation to fill for orders filled in the last 24 hours (0 when none).",
                "# TYPE aegis_paper_order_fill_latency_seconds_avg gauge",
                f"aegis_paper_order_fill_latency_seconds_avg {average_latency:.3f}",
            ]
        )

    # Execution anomalies recorded in the last 24 hours.
    try:
        anomaly_count = PaperExecutionAnomaly.objects.filter(
            created_at__gte=since
        ).count()
    except Exception:  # noqa: BLE001 - keep the rest of the scrape working.
        anomaly_count = None
    if anomaly_count is not None:
        lines.extend(
            [
                "# HELP aegis_paper_execution_anomalies_24h Paper execution anomalies recorded in the last 24 hours.",
                "# TYPE aegis_paper_execution_anomalies_24h gauge",
                f"aegis_paper_execution_anomalies_24h {anomaly_count}",
            ]
        )
    return lines


def process_cpu_seconds() -> float:
    """Return total user and system CPU seconds used by this process."""
    try:
        times = os.times()
        return max(0.0, float(times.user) + float(times.system))
    except Exception:  # noqa: BLE001 - a missing OS counter must not break scraping.
        return 0.0


def process_memory_bytes() -> int | None:
    """Return this process's resident memory in bytes, or None if unknown.

    Linux reads ``/proc/self/statm``; Windows asks ``GetProcessMemoryInfo``
    for the working set; other POSIX systems fall back to the peak RSS from
    ``getrusage``.
    """
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes

            class _ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            kernel32 = ctypes.windll.kernel32
            psapi = ctypes.windll.psapi
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(_ProcessMemoryCounters),
                wintypes.DWORD,
            ]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            counters = _ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(counters)
            handle = kernel32.GetCurrentProcess()
            if not psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb
            ):
                return None
            return max(0, int(counters.WorkingSetSize))
        except Exception:  # noqa: BLE001 - fall through to the POSIX paths.
            return None
    try:
        with open("/proc/self/statm", encoding="ascii") as handle:
            resident_pages = int(handle.read().split()[1])
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        return max(0, resident_pages * page_size)
    except Exception:  # noqa: BLE001 - not Linux or procfs is unavailable.
        pass
    try:
        import resource

        value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports kilobytes, macOS reports bytes.
        if not sys.platform.startswith("darwin"):
            value *= 1024
        return max(0, value)
    except Exception:  # noqa: BLE001 - no portable memory counter available.
        return None


def _process_gauges() -> list[str]:
    """Gauges for the resources used by the web process answering the scrape."""
    lines = [
        "# HELP aegis_process_cpu_seconds_total User and system CPU seconds used by this process.",
        "# TYPE aegis_process_cpu_seconds_total counter",
        f"aegis_process_cpu_seconds_total {process_cpu_seconds():.3f}",
        "# HELP aegis_process_threads Live Python threads in this process.",
        "# TYPE aegis_process_threads gauge",
        f"aegis_process_threads {threading.active_count()}",
    ]
    memory = process_memory_bytes()
    if memory is not None:
        lines.extend(
            [
                "# HELP aegis_process_resident_memory_bytes Resident memory of this process in bytes.",
                "# TYPE aegis_process_resident_memory_bytes gauge",
                f"aegis_process_resident_memory_bytes {memory}",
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
    lines.extend(_market_gauges())
    lines.extend(_paper_gauges())
    lines.extend(_process_gauges())
    return "\n".join(lines) + "\n"


class MetricsView(View):
    """Expose Prometheus text metrics at /metrics/."""

    http_method_names = ["get", "head"]

    def get(self, request, *args, **kwargs):
        return HttpResponse(render_metrics(), content_type="text/plain; version=0.0.4")
