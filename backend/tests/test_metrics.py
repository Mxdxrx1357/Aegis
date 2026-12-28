import re
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument, MarketQualityIncident
from apps.observability import metrics
from apps.observability.metrics import (
    process_cpu_seconds,
    process_memory_bytes,
    reset_metrics,
)
from apps.paper_trading.models import (
    PaperExecutionAnomaly,
    PaperOrder,
    PaperRiskDecision,
)
from apps.paper_trading.services import create_account
from apps.workspaces.models import ServiceHeartbeat
from apps.workspaces.services import create_workspace, record_service_heartbeat
from tests.test_paper_oms import make_instrument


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
        self.assertIn("aegis_market_feed_lag_seconds", body)
        self.assertIn("aegis_market_quality_incidents_open", body)
        self.assertIn("aegis_service_heartbeat_age_seconds", body)
        self.assertIn("aegis_realtime_stream_events", body)
        self.assertIn("aegis_paper_orders", body)
        self.assertIn("aegis_paper_risk_decisions_24h", body)
        self.assertIn("aegis_paper_order_fill_latency_seconds_avg", body)
        self.assertIn("aegis_paper_execution_anomalies_24h", body)
        self.assertIn("aegis_process_cpu_seconds_total", body)
        self.assertIn("aegis_process_threads", body)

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


def _metric_value(body: str, name: str, labels: str = "") -> str:
    """Return the value of one metric sample, or raise if it is absent."""
    sample = f"{name}{{{labels}}}" if labels else name
    match = re.search(rf"^{re.escape(sample)} (\S+)$", body, re.MULTILINE)
    if match is None:
        raise AssertionError(f"Metric sample not found: {sample}")
    return match.group(1)


class MarketObservabilityMetricsTests(TestCase):
    def setUp(self):
        reset_metrics()
        self.client = Client()
        self.now = timezone.now()
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="binance",
            base_currency="BTC",
            quote_currency="USDT",
        )

    def _candle(self, instrument, timeframe, timestamp):
        return Candle.objects.create(
            instrument=instrument,
            timeframe=timeframe,
            timestamp=timestamp,
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("90"),
            close=Decimal("105"),
            volume=Decimal("1"),
        )

    def _body(self) -> str:
        response = self.client.get("/metrics/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_feed_lag_measures_latest_bar_close_per_exchange_and_timeframe(self):
        latest = (self.now - timedelta(hours=3)).replace(
            minute=0, second=0, microsecond=0
        )
        self._candle(self.instrument, Candle.Timeframe.H1, latest)
        self._candle(
            self.instrument, Candle.Timeframe.H1, latest - timedelta(hours=5)
        )
        inactive = Instrument.objects.create(
            symbol="ETHUSD",
            name="Ether / Dollar",
            market=Instrument.Market.CRYPTO,
            exchange="kraken",
            base_currency="ETH",
            quote_currency="USD",
            is_active=False,
        )
        self._candle(inactive, Candle.Timeframe.H1, latest)
        body = self._body()
        # closes at latest + 1 hour, so the lag is now - (now - 2h) plus the
        # part of the hour that is not aligned to a bar start.
        lag = int(
            _metric_value(
                body,
                "aegis_market_feed_lag_seconds",
                'exchange="BINANCE",timeframe="1h"',
            )
        )
        self.assertGreaterEqual(lag, 7200)
        self.assertLess(lag, 10800)
        self.assertNotIn('exchange="KRAKEN"', body)

    def test_open_quality_incidents_are_counted_by_reason(self):
        MarketQualityIncident.objects.create(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            reason=MarketQualityIncident.Reason.STALE,
            summary="No bars for two hours.",
        )
        MarketQualityIncident.objects.create(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.D1,
            reason=MarketQualityIncident.Reason.STALE,
            summary="No daily bar.",
        )
        MarketQualityIncident.objects.create(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            reason=MarketQualityIncident.Reason.OUTLIER,
            summary="Price spike.",
        )
        MarketQualityIncident.objects.create(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.M5,
            reason=MarketQualityIncident.Reason.STALE,
            summary="Fixed already.",
            status=MarketQualityIncident.Status.RESOLVED,
        )
        body = self._body()
        self.assertEqual(
            _metric_value(
                body, "aegis_market_quality_incidents_open", 'reason="stale"'
            ),
            "2",
        )
        self.assertEqual(
            _metric_value(
                body, "aegis_market_quality_incidents_open", 'reason="outlier"'
            ),
            "1",
        )
        for reason in MarketQualityIncident.Reason.values:
            _metric_value(
                body, "aegis_market_quality_incidents_open", f'reason="{reason}"'
            )

    def test_heartbeat_age_and_stream_counters(self):
        body = self._body()
        self.assertEqual(
            _metric_value(
                body,
                "aegis_service_heartbeat_age_seconds",
                'service="celery_worker_beat"',
            ),
            "NaN",
        )
        self.assertEqual(_metric_value(body, "aegis_realtime_stream_streams"), "0")
        self.assertEqual(
            _metric_value(
                body, "aegis_realtime_stream_events", 'kind="delayed"'
            ),
            "0",
        )

        record_service_heartbeat(
            ServiceHeartbeat.Service.CELERY_WORKER_BEAT,
            {"worker": "w1"},
            now=self.now - timedelta(seconds=30),
        )
        record_service_heartbeat(
            ServiceHeartbeat.Service.REALTIME_STREAM,
            {
                "streams": 3,
                "connection_attempts": 2,
                "late_events": 1,
                "duplicate_events": 2,
                "delayed_events": 4,
            },
            now=self.now - timedelta(seconds=5),
        )
        body = self._body()
        beat_age = int(
            _metric_value(
                body,
                "aegis_service_heartbeat_age_seconds",
                'service="celery_worker_beat"',
            )
        )
        self.assertGreaterEqual(beat_age, 30)
        self.assertLess(beat_age, 60)
        stream_age = int(
            _metric_value(
                body,
                "aegis_service_heartbeat_age_seconds",
                'service="realtime_stream"',
            )
        )
        self.assertGreaterEqual(stream_age, 5)
        self.assertLess(stream_age, 60)
        self.assertEqual(_metric_value(body, "aegis_realtime_stream_streams"), "3")
        self.assertEqual(
            _metric_value(body, "aegis_realtime_stream_connection_attempts"), "2"
        )
        for kind, expected in (("late", "1"), ("duplicate", "2"), ("delayed", "4")):
            self.assertEqual(
                _metric_value(
                    body, "aegis_realtime_stream_events", f'kind="{kind}"'
                ),
                expected,
            )

    def test_malformed_stream_detail_never_breaks_the_scrape(self):
        record_service_heartbeat(
            ServiceHeartbeat.Service.REALTIME_STREAM,
            {
                "streams": "not-a-number",
                "connection_attempts": None,
                "late_events": -3,
                "duplicate_events": True,
                "delayed_events": "7",
            },
            now=self.now,
        )
        record_service_heartbeat(
            ServiceHeartbeat.Service.CELERY_WORKER_BEAT, None, now=self.now
        )
        ServiceHeartbeat.objects.filter(
            service=ServiceHeartbeat.Service.CELERY_WORKER_BEAT
        ).update(detail=["not", "a", "dict"])
        body = self._body()
        self.assertEqual(
            _metric_value(
                body,
                "aegis_service_heartbeat_age_seconds",
                'service="celery_worker_beat"',
            ),
            "0",
        )
        self.assertEqual(_metric_value(body, "aegis_realtime_stream_streams"), "0")
        self.assertEqual(
            _metric_value(body, "aegis_realtime_stream_connection_attempts"), "0"
        )
        self.assertEqual(
            _metric_value(body, "aegis_realtime_stream_events", 'kind="late"'), "0"
        )
        self.assertEqual(
            _metric_value(body, "aegis_realtime_stream_events", 'kind="duplicate"'),
            "1",
        )
        self.assertEqual(
            _metric_value(body, "aegis_realtime_stream_events", 'kind="delayed"'),
            "7",
        )


class PaperObservabilityMetricsTests(TestCase):
    def setUp(self):
        reset_metrics()
        self.client = Client()
        self.now = timezone.now()
        self.user = User.objects.create_user(
            email="metrics-paper@example.com", password="x"
        )
        self.workspace = create_workspace(name="Metrics Desk", owner=self.user)
        self.instrument = make_instrument()
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
            created_by=self.user,
        )

    def _body(self) -> str:
        response = self.client.get("/metrics/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def _order(self, *, status, filled_at=None, created_at=None):
        order = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
            status=status,
            filled_at=filled_at,
        )
        if created_at is not None:
            PaperOrder.objects.filter(pk=order.pk).update(created_at=created_at)
        return order

    def test_order_counts_emit_every_lifecycle_status(self):
        self._order(status=PaperOrder.Status.PENDING)
        self._order(status=PaperOrder.Status.PENDING)
        self._order(status=PaperOrder.Status.FILLED, filled_at=self.now)
        self._order(status=PaperOrder.Status.CANCELLED)
        body = self._body()
        expected = {
            "pending": "2",
            "partially_filled": "0",
            "filled": "1",
            "cancelled": "1",
            "rejected": "0",
            "expired": "0",
        }
        for status_value in PaperOrder.Status.values:
            self.assertEqual(
                _metric_value(
                    body, "aegis_paper_orders", f'status="{status_value}"'
                ),
                expected[status_value],
            )

    def test_fill_count_and_mean_latency_cover_last_24_hours_only(self):
        # 10 seconds and 30 seconds to fill in the last day: mean 20.
        self._order(
            status=PaperOrder.Status.FILLED,
            created_at=self.now - timedelta(seconds=60),
            filled_at=self.now - timedelta(seconds=50),
        )
        self._order(
            status=PaperOrder.Status.FILLED,
            created_at=self.now - timedelta(seconds=40),
            filled_at=self.now - timedelta(seconds=10),
        )
        # Filled 25 hours ago: excluded from both count and mean.
        self._order(
            status=PaperOrder.Status.FILLED,
            created_at=self.now - timedelta(hours=25, seconds=100),
            filled_at=self.now - timedelta(hours=25),
        )
        body = self._body()
        self.assertEqual(_metric_value(body, "aegis_paper_order_fills_24h"), "2")
        average = float(
            _metric_value(body, "aegis_paper_order_fill_latency_seconds_avg")
        )
        self.assertAlmostEqual(average, 20.0, delta=0.5)

    def test_no_recent_fills_report_zero_average(self):
        self._order(status=PaperOrder.Status.PENDING)
        body = self._body()
        self.assertEqual(_metric_value(body, "aegis_paper_order_fills_24h"), "0")
        self.assertEqual(
            _metric_value(body, "aegis_paper_order_fill_latency_seconds_avg"),
            "0.000",
        )

    def test_risk_decisions_are_counted_by_stage_and_outcome_last_24_hours(self):
        recent = [
            (PaperRiskDecision.Stage.PLACEMENT, PaperRiskDecision.Outcome.ALLOWED),
            (PaperRiskDecision.Stage.PLACEMENT, PaperRiskDecision.Outcome.ALLOWED),
            (PaperRiskDecision.Stage.PLACEMENT, PaperRiskDecision.Outcome.BLOCKED),
            (PaperRiskDecision.Stage.FILL, PaperRiskDecision.Outcome.ALLOWED),
        ]
        for stage, outcome in recent:
            PaperRiskDecision.objects.create(
                account=self.account, stage=stage, outcome=outcome
            )
        # Older than the 24 hour window: excluded.
        PaperRiskDecision.objects.create(
            account=self.account,
            stage=PaperRiskDecision.Stage.FILL,
            outcome=PaperRiskDecision.Outcome.BLOCKED,
            created_at=self.now - timedelta(hours=25),
        )
        body = self._body()
        expected = {
            ("placement", "allowed"): "2",
            ("placement", "blocked"): "1",
            ("fill", "allowed"): "1",
            ("fill", "blocked"): "0",
        }
        for stage in PaperRiskDecision.Stage.values:
            for outcome in PaperRiskDecision.Outcome.values:
                self.assertEqual(
                    _metric_value(
                        body,
                        "aegis_paper_risk_decisions_24h",
                        f'stage="{stage}",outcome="{outcome}"',
                    ),
                    expected[(stage, outcome)],
                )

    def test_execution_anomalies_count_last_24_hours(self):
        PaperExecutionAnomaly.objects.create(
            account=self.account,
            code=PaperExecutionAnomaly.Code.FILL_IN_FUTURE,
            created_at=self.now - timedelta(hours=1),
        )
        PaperExecutionAnomaly.objects.create(
            account=self.account,
            code=PaperExecutionAnomaly.Code.OVERFILL,
            created_at=self.now - timedelta(hours=2),
        )
        PaperExecutionAnomaly.objects.create(
            account=self.account,
            code=PaperExecutionAnomaly.Code.OVERFILL,
            created_at=self.now - timedelta(hours=48),
        )
        body = self._body()
        self.assertEqual(
            _metric_value(body, "aegis_paper_execution_anomalies_24h"), "2"
        )


class ProcessMetricsTests(TestCase):
    def setUp(self):
        reset_metrics()
        self.client = Client()

    def _body(self) -> str:
        response = self.client.get("/metrics/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_cpu_and_thread_gauges_are_numeric_and_cpu_does_not_go_backwards(self):
        first = float(_metric_value(self._body(), "aegis_process_cpu_seconds_total"))
        threads = int(_metric_value(self._body(), "aegis_process_threads"))
        second = float(
            _metric_value(self._body(), "aegis_process_cpu_seconds_total")
        )
        self.assertGreaterEqual(first, 0.0)
        self.assertGreaterEqual(second, first)
        self.assertGreaterEqual(threads, 1)
        self.assertGreaterEqual(process_cpu_seconds(), 0.0)

    def test_memory_gauge_is_exposed_when_the_platform_reports_it(self):
        memory = process_memory_bytes()
        if memory is None:
            self.skipTest("no portable resident memory counter on this platform")
        self.assertGreater(memory, 0)
        body = self._body()
        self.assertIn("aegis_process_resident_memory_bytes", body)
        value = int(
            _metric_value(body, "aegis_process_resident_memory_bytes")
        )
        self.assertGreater(value, 0)
