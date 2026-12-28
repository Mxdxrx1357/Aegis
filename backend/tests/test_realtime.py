"""Tests for real-time Binance kline streaming and paper link discovery."""

import asyncio
import json
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, TransactionTestCase

from apps.accounts.models import User
from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument
from apps.markets.realtime import (
    build_combined_stream_url,
    default_connect,
    ingest_kline_event,
    is_region_blocked_error,
    parse_kline_message,
    reset_stream_event_counts,
    run_stream_supervisor,
    stream_event_counts,
)
from apps.paper_trading.models import PaperStrategyLink
from apps.paper_trading.realtime import (
    discover_paper_kline_streams,
    record_paper_stream_heartbeat_async,
)
from apps.paper_trading.services import create_account
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert, ServiceHeartbeat
from apps.workspaces.services import (
    check_service_health,
    create_workspace,
    record_service_heartbeat,
    service_health,
)
from tests.async_db import CloseAsyncWorkerConnectionsMixin

START_MS = 1735689600000  # 2025-01-01T00:00:00Z


def make_payload(*, symbol="BTCUSDT", interval="1m", closed=True, close="105", start_ms=START_MS):
    return {
        "stream": f"{symbol.lower()}@kline_{interval}",
        "data": {
            "e": "kline",
            "s": symbol,
            "k": {
                "t": start_ms,
                "o": "100",
                "h": "110",
                "l": "90",
                "c": close,
                "v": "12.5",
                "i": interval,
                "x": closed,
            },
        },
    }


class KlineParsingTests(TestCase):
    def test_parse_closed_kline_message(self):
        event = parse_kline_message(json.dumps(make_payload()))

        self.assertIsNotNone(event)
        self.assertEqual(event.symbol, "BTCUSDT")
        self.assertEqual(event.timeframe, "1m")
        self.assertTrue(event.closed)
        self.assertEqual(
            event.record.timestamp,
            datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
        )
        self.assertEqual(event.record.close, Decimal("105"))
        self.assertEqual(event.record.volume, Decimal("12.5"))

    def test_default_connect_returns_async_context_manager(self):
        connection = default_connect("wss://stream.example.test")
        self.assertTrue(hasattr(connection, "__aenter__"))
        self.assertTrue(hasattr(connection, "__aexit__"))

    def test_parse_open_kline_and_bad_messages(self):
        event = parse_kline_message(make_payload(closed=False, interval="4h"))
        self.assertIsNotNone(event)
        self.assertFalse(event.closed)
        self.assertEqual(event.timeframe, "4h")

        self.assertIsNone(parse_kline_message("not json"))
        self.assertIsNone(parse_kline_message({"e": "trade"}))
        self.assertIsNone(parse_kline_message(make_payload(interval="2h")))
        broken = make_payload()
        broken["data"]["k"]["c"] = "bad"
        self.assertIsNone(parse_kline_message(broken))

    def test_build_combined_stream_url(self):
        url = build_combined_stream_url(
            [("BTCUSDT", "1m"), ("ETHUSDT", "1h"), ("BTCUSDT", "1m")],
            base_url="wss://stream.example.test/",
        )
        self.assertEqual(
            url,
            "wss://stream.example.test/stream?streams=btcusdt@kline_1m/ethusdt@kline_1h",
        )
        with self.assertRaises(ValueError):
            build_combined_stream_url([], base_url="wss://stream.example.test")
        with self.assertRaises(ValueError):
            build_combined_stream_url([("BTCUSDT", "2h")], base_url="wss://x.test")


class RealtimeIngestionTests(TestCase):
    def setUp(self):
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )

    def test_closed_event_stores_candle_and_queues_links(self):
        event = parse_kline_message(make_payload())
        with (patch("apps.paper_trading.tasks.run_paper_strategy_links.delay") as delay,):
            with self.captureOnCommitCallbacks(execute=True):
                inserted = ingest_kline_event(event)

        self.assertEqual(inserted, 1)
        self.assertEqual(Candle.objects.filter(instrument=self.instrument).count(), 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.source, "binance:stream")
        self.assertEqual(candle.revision, 1)
        delay.assert_called_once()
        self.assertEqual(delay.call_args.args[1], "1m")

    def test_open_event_and_unknown_symbol_are_ignored(self):
        open_event = parse_kline_message(make_payload(closed=False))
        self.assertEqual(ingest_kline_event(open_event), 0)
        other = parse_kline_message(make_payload(symbol="ETHUSDT"))
        self.assertEqual(ingest_kline_event(other), 0)
        self.assertEqual(Candle.objects.count(), 0)

    def test_repeated_event_updates_candle_without_duplicate(self):
        event = parse_kline_message(make_payload(close="105"))
        ingest_kline_event(event)
        updated = parse_kline_message(make_payload(close="106"))
        self.assertEqual(ingest_kline_event(updated), 0)
        self.assertEqual(Candle.objects.count(), 1)
        candle = Candle.objects.get()
        self.assertEqual(candle.close, Decimal("106"))
        self.assertEqual(candle.source, "binance:stream")
        self.assertEqual(candle.revision, 2)
        revision = candle.revisions.get()
        self.assertEqual(revision.close, Decimal("105"))
        self.assertEqual(revision.source, "binance:stream")


class RealtimeEventDetectionTests(TestCase):
    def setUp(self):
        reset_stream_event_counts()
        self.addCleanup(reset_stream_event_counts)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )

    @staticmethod
    def at(hour, minute, second=0):
        return datetime(2025, 1, 1, hour, minute, second, tzinfo=dt_timezone.utc)

    def ingest(self, payload, now):
        event = parse_kline_message(payload)
        with patch("apps.paper_trading.tasks.run_paper_strategy_links.delay"):
            with self.captureOnCommitCallbacks(execute=True):
                return ingest_kline_event(event, now=now)

    def test_out_of_order_event_is_stored_counted_and_logged(self):
        later = make_payload(start_ms=START_MS + 60_000)
        earlier = make_payload(start_ms=START_MS)
        self.ingest(later, self.at(0, 2, 0))

        with self.assertLogs("apps.markets.realtime", level="WARNING") as logs:
            inserted = self.ingest(earlier, self.at(0, 2, 5))

        self.assertEqual(inserted, 1)
        self.assertEqual(Candle.objects.count(), 2)
        self.assertTrue(any("Out-of-order" in line for line in logs.output))
        counts = stream_event_counts()
        self.assertEqual(counts["late_events"], 1)
        self.assertEqual(counts["duplicate_events"], 0)
        # The older bar can only arrive after a newer bar closed, so it is
        # also past the two-bar delay threshold.
        self.assertEqual(counts["delayed_events"], 1)

    def test_duplicate_redelivery_is_counted_without_a_revision(self):
        payload = make_payload()
        self.ingest(payload, self.at(0, 1, 0))
        inserted = self.ingest(payload, self.at(0, 1, 1))

        self.assertEqual(inserted, 0)
        candle = Candle.objects.get()
        self.assertEqual(candle.revision, 1)
        counts = stream_event_counts()
        self.assertEqual(counts["duplicate_events"], 1)
        self.assertEqual(counts["late_events"], 0)
        self.assertEqual(counts["delayed_events"], 0)

    def test_delayed_arrival_is_counted_relative_to_bar_start(self):
        self.ingest(make_payload(), self.at(0, 1, 0))
        self.assertEqual(stream_event_counts()["delayed_events"], 0)

        # Changed close arriving three minutes after the 1m bar started.
        updated = parse_kline_message(make_payload(close="106"))
        with patch("apps.paper_trading.tasks.run_paper_strategy_links.delay"):
            ingest_kline_event(updated, now=self.at(0, 3, 0))

        counts = stream_event_counts()
        self.assertEqual(counts["delayed_events"], 1)
        self.assertEqual(counts["late_events"], 0)
        self.assertEqual(counts["duplicate_events"], 0)


class PaperStreamDiscoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.account = create_account(workspace=self.workspace, name="Main")
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="x = 1\n")
        self.btc = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.eth = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        self.stock = Instrument.objects.create(
            symbol="AAPL",
            name="Apple",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )

    def make_link(self, *, instrument, timeframe="1m", is_active=True, account=None):
        return PaperStrategyLink.objects.create(
            account=account or self.account,
            strategy_version=self.version,
            instrument=instrument,
            timeframe=timeframe,
            quantity=Decimal("1"),
            is_active=is_active,
        )

    def test_discovery_returns_active_binance_link_streams_only(self):
        self.make_link(instrument=self.btc, timeframe="1m")
        self.make_link(instrument=self.eth, timeframe="1h")
        self.make_link(instrument=self.btc, timeframe="5m", is_active=False)
        self.make_link(instrument=self.stock, timeframe="1m")

        self.assertEqual(
            discover_paper_kline_streams(),
            [("BTCUSDT", "1m"), ("ETHUSDT", "1h")],
        )

        self.account.is_active = False
        self.account.save(update_fields=["is_active"])
        self.assertEqual(discover_paper_kline_streams(), [])


class FakeConnection:
    def __init__(self, messages):
        self.messages = list(messages)
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.closed = True
        return False

    async def recv(self):
        if self.messages:
            return self.messages.pop(0)
        await asyncio.sleep(10)
        return None


class StreamSupervisorTests(TestCase):
    def test_supervisor_connects_and_handles_messages_then_refreshes(self):
        urls = []
        received = []
        message = json.dumps(make_payload())

        def fake_connect(url, **kwargs):
            urls.append(url)
            return FakeConnection([message])

        connections = asyncio.run(
            run_stream_supervisor(
                discover_streams=lambda: [("BTCUSDT", "1m")],
                on_message=received.append,
                base_url="wss://stream.example.test",
                refresh_seconds=0.05,
                reconnect_seconds=0.01,
                connect=fake_connect,
                max_connections=1,
            )
        )

        self.assertEqual(connections, 1)
        self.assertEqual(received, [message])
        self.assertEqual(
            urls,
            ["wss://stream.example.test/stream?streams=btcusdt@kline_1m"],
        )

    def test_supervisor_reconnects_after_connection_error(self):
        attempts = {"count": 0}

        def flaky_connect(url, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise ConnectionError("network down")
            return FakeConnection([])

        connections = asyncio.run(
            run_stream_supervisor(
                discover_streams=lambda: [("BTCUSDT", "1m")],
                on_message=lambda raw: None,
                base_url="wss://stream.example.test",
                refresh_seconds=0.05,
                reconnect_seconds=0.01,
                connect=flaky_connect,
                max_connections=2,
            )
        )

        self.assertEqual(connections, 2)
        self.assertEqual(attempts["count"], 2)

    def test_supervisor_reconnects_when_stream_list_changes(self):
        stream_lists = [
            [("BTCUSDT", "1m")],
            [("BTCUSDT", "1m"), ("ETHUSDT", "1m")],
            [("BTCUSDT", "1m"), ("ETHUSDT", "1m")],
            [("ETHUSDT", "1m")],
        ]
        calls = {"count": 0}

        def discover_streams():
            index = min(calls["count"], len(stream_lists) - 1)
            calls["count"] += 1
            return stream_lists[index]

        urls = []

        def fake_connect(url, **kwargs):
            urls.append(url)
            return FakeConnection([])

        started = __import__("time").monotonic()
        connections = asyncio.run(
            run_stream_supervisor(
                discover_streams=discover_streams,
                on_message=lambda raw: None,
                base_url="wss://stream.example.test",
                refresh_seconds=30.0,
                discovery_seconds=0.01,
                reconnect_seconds=0.01,
                connect=fake_connect,
                max_connections=2,
            )
        )
        elapsed = __import__("time").monotonic() - started

        self.assertEqual(connections, 2)
        self.assertEqual(
            urls,
            [
                "wss://stream.example.test/stream?streams=btcusdt@kline_1m",
                "wss://stream.example.test/stream?streams=btcusdt@kline_1m/ethusdt@kline_1m",
            ],
        )
        # The second connection starts before the 30-second refresh timeout.
        self.assertLess(elapsed, 2.0)


class RegionBlockedStreamTests(TestCase):
    @staticmethod
    def refused(status: int) -> Exception:
        error = ConnectionError(f"server rejected WebSocket connection: HTTP {status}")
        error.response = type("Response", (), {"status_code": status})()
        return error

    def test_region_blocked_error_detects_http_451_only(self):
        self.assertTrue(is_region_blocked_error(self.refused(451)))
        self.assertFalse(is_region_blocked_error(self.refused(403)))
        self.assertFalse(is_region_blocked_error(ConnectionError("network down")))

        legacy = ConnectionError("rejected")
        legacy.status_code = 451
        self.assertTrue(is_region_blocked_error(legacy))

    def test_supervisor_reports_region_block_hint_as_last_error(self):
        details = []

        def refuse(url, **kwargs):
            raise self.refused(451)

        connections = asyncio.run(
            run_stream_supervisor(
                discover_streams=lambda: [("BTCUSDT", "1m")],
                on_message=lambda raw: None,
                base_url="wss://stream.example.test",
                refresh_seconds=30.0,
                discovery_seconds=0.01,
                reconnect_seconds=0.01,
                connect=refuse,
                max_connections=2,
                on_heartbeat=details.append,
                heartbeat_seconds=0.005,
            )
        )

        self.assertEqual(connections, 2)
        last = details[-1]
        self.assertEqual(last["streams"], 1)
        self.assertIn("HTTP 451", last["last_error"])
        self.assertIn("wss://data-stream.binance.vision", last["last_error"])


class RealtimeHeartbeatTests(CloseAsyncWorkerConnectionsMixin, TransactionTestCase):
    def test_supervisor_heartbeat_clears_realtime_service_health_alert(self):
        user = User.objects.create_user(email="heartbeat@example.com")
        workspace = create_workspace(name="Heartbeat desk", owner=user)
        record_service_heartbeat(ServiceHeartbeat.Service.CELERY_WORKER_BEAT, {"ok": True})
        check_service_health()

        alerts = Alert.objects.filter(
            workspace=workspace,
            source_type="service_health",
            source_id="service:realtime_stream",
        )
        self.assertTrue(alerts.filter(is_resolved=False).exists())
        self.assertNotEqual(service_health()["status"], "ok")

        asyncio.run(
            run_stream_supervisor(
                discover_streams=lambda: [("BTCUSDT", "1m")],
                on_message=lambda raw: None,
                base_url="wss://stream.example.test",
                refresh_seconds=0.05,
                reconnect_seconds=0.01,
                connect=lambda url, **kwargs: FakeConnection([]),
                max_connections=1,
                on_heartbeat=record_paper_stream_heartbeat_async,
                heartbeat_seconds=1.0,
            )
        )

        heartbeat = ServiceHeartbeat.objects.get(
            service=ServiceHeartbeat.Service.REALTIME_STREAM
        )
        self.assertEqual(heartbeat.detail["streams"], 1)
        self.assertIn("connection_attempts", heartbeat.detail)
        self.assertIn("recorded_at", heartbeat.detail)
        self.assertEqual(service_health()["status"], "ok")

        check_service_health()
        self.assertFalse(alerts.filter(is_resolved=False).exists())
        self.assertTrue(alerts.filter(is_resolved=True).exists())

    def test_heartbeat_is_recorded_while_no_streams_are_active(self):
        seen = []

        def on_heartbeat(detail):
            seen.append(detail)
            if len(seen) == 2:
                raise asyncio.CancelledError

        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(
                run_stream_supervisor(
                    discover_streams=lambda: [],
                    on_message=lambda raw: None,
                    base_url="wss://stream.example.test",
                    discovery_seconds=0.001,
                    reconnect_seconds=0.001,
                    on_heartbeat=on_heartbeat,
                    heartbeat_seconds=0.0001,
                )
            )

        self.assertEqual(seen[0]["streams"], 0)
        self.assertEqual(seen[0]["connection_attempts"], 0)
        self.assertEqual(seen[0]["last_error"], "")
        self.assertIn("late_events", seen[0])
        self.assertIn("duplicate_events", seen[0])
        self.assertIn("delayed_events", seen[0])

    def test_heartbeat_reports_connection_error_and_stream(self):
        seen = []
        attempts = {"count": 0}

        def flaky_connect(url, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise ConnectionError("network down")
            return FakeConnection([])

        asyncio.run(
            run_stream_supervisor(
                discover_streams=lambda: [("BTCUSDT", "1m")],
                on_message=lambda raw: None,
                base_url="wss://stream.example.test",
                refresh_seconds=0.05,
                reconnect_seconds=0.01,
                connect=flaky_connect,
                max_connections=3,
                on_heartbeat=seen.append,
                heartbeat_seconds=0.0001,
            )
        )

        errors = [detail["last_error"] for detail in seen if detail["last_error"]]
        self.assertIn("network down", errors)
        self.assertEqual(seen[-1]["last_error"], "")
        self.assertEqual(seen[-1]["streams"], 1)

    def test_failing_heartbeat_does_not_stop_the_stream(self):
        received = []
        message = json.dumps(make_payload())

        def broken_heartbeat(detail):
            raise RuntimeError("database down")

        with self.assertLogs("apps.markets.realtime", level="ERROR"):
            connections = asyncio.run(
                run_stream_supervisor(
                    discover_streams=lambda: [("BTCUSDT", "1m")],
                    on_message=received.append,
                    base_url="wss://stream.example.test",
                    refresh_seconds=0.05,
                    reconnect_seconds=0.01,
                    connect=lambda url, **kwargs: FakeConnection([message]),
                    max_connections=1,
                    on_heartbeat=broken_heartbeat,
                    heartbeat_seconds=1.0,
                )
            )

        self.assertEqual(connections, 1)
        self.assertEqual(received, [message])
