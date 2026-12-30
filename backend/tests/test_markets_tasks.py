"""Tests for the scheduled Binance candle sync task.

The tests never make a network call and need no broker: they call the task
function and the sync service directly with a fake adapter.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings

from apps.markets.adapters import MarketDataProviderError
from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument
from apps.markets.tasks import (
    sync_binance_candles,
    sync_equities_candles,
    sync_tracked_binance_candles,
    sync_tracked_equities_candles,
)
from config.celery import app as celery_app


def utc(year, month, day, hour=0, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


def make_instrument(**overrides) -> Instrument:
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


def make_record(timestamp, **overrides) -> CandleRecord:
    data = {
        "timestamp": timestamp,
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("95"),
        "close": Decimal("105"),
        "volume": Decimal("12.5"),
    }
    data.update(overrides)
    return CandleRecord(**data)


class FakeAdapter:
    """Adapter that returns fixed records and records each call."""

    def __init__(self, records_by_timeframe=None, errors=None):
        self.records_by_timeframe = records_by_timeframe or {}
        self.errors = errors or {}
        self.calls: list[tuple[str, str, datetime, datetime]] = []

    def fetch_candles(self, *, instrument, timeframe, start, end):
        self.calls.append((instrument.symbol, timeframe, start, end))
        error = self.errors.get(instrument.symbol)
        if error is not None:
            raise error
        return list(self.records_by_timeframe.get(timeframe, []))


class SyncTrackedBinanceCandlesTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()
        self.now = utc(2025, 3, 10, 12, 34)
        self.lookback = timedelta(days=2)

    def sync(self, adapter, **overrides):
        options = {
            "adapter": adapter,
            "now": self.now,
            "timeframes": ["1h", "1d"],
            "lookback": self.lookback,
        }
        options.update(overrides)
        return sync_tracked_binance_candles(**options)

    def test_fetches_configured_timeframes_with_aligned_windows(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12))],
                "1d": [make_record(utc(2025, 3, 10))],
            }
        )

        summary = self.sync(adapter)

        self.assertEqual(
            adapter.calls,
            [
                ("BTCUSDT", "1h", utc(2025, 3, 8, 12), utc(2025, 3, 10, 12)),
                ("BTCUSDT", "1d", utc(2025, 3, 8), utc(2025, 3, 10)),
            ],
        )
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(summary["updated"], 0)
        self.assertEqual(summary["rejected"], 0)
        self.assertEqual(summary["failed"], [])
        self.assertEqual(Candle.objects.filter(timeframe="1h").count(), 1)
        self.assertEqual(Candle.objects.filter(timeframe="1d").count(), 1)

    def test_skips_inactive_and_non_binance_instruments(self):
        make_instrument(symbol="ETHUSDT", base_currency="ETH", is_active=False)
        make_instrument(
            symbol="AAPL",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        adapter = FakeAdapter(records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]})

        self.sync(adapter)

        self.assertEqual([call[0] for call in adapter.calls], ["BTCUSDT", "BTCUSDT"])
        self.assertEqual(Candle.objects.count(), 1)

    def test_second_sync_updates_existing_candles(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12), close=Decimal("105"))],
                "1d": [],
            }
        )
        self.sync(adapter)
        adapter.records_by_timeframe["1h"] = [
            make_record(utc(2025, 3, 10, 12), close=Decimal("107"))
        ]

        summary = self.sync(adapter)

        self.assertEqual(summary["inserted"], 0)
        self.assertEqual(summary["updated"], 1)
        candle = Candle.objects.get(timeframe="1h")
        self.assertEqual(candle.close, Decimal("107"))

    def test_invalid_rows_are_counted_and_not_written(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12), high=Decimal("101"))],
                "1d": [],
            }
        )

        summary = self.sync(adapter)

        self.assertEqual(summary["inserted"], 0)
        self.assertEqual(summary["rejected"], 1)
        self.assertEqual(Candle.objects.count(), 0)

    def test_provider_error_does_not_stop_other_instruments(self):
        make_instrument(symbol="ETHUSDT", base_currency="ETH")
        adapter = FakeAdapter(
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))], "1d": []},
            errors={"ETHUSDT": MarketDataProviderError("Invalid symbol.")},
        )

        summary = self.sync(adapter)

        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(len(summary["failed"]), 2)
        self.assertEqual({entry["instrument"] for entry in summary["failed"]}, {"BINANCE:ETHUSDT"})
        self.assertIn("Invalid symbol", summary["failed"][0]["error"])
        self.assertEqual(Candle.objects.filter(instrument__symbol="BTCUSDT").count(), 1)
        self.assertEqual(Candle.objects.filter(instrument__symbol="ETHUSDT").count(), 0)

    def test_primary_provider_error_uses_fallback_adapter(self):
        primary = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Binance unavailable.")}
        )
        fallback = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12))],
                "1d": [make_record(utc(2025, 3, 10))],
            }
        )
        fallback.provider_name = "kraken"

        summary = self.sync(primary, fallback_adapter=fallback)

        self.assertEqual(summary["failed"], [])
        self.assertEqual(summary["fallback_used"], 2)
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(len(primary.calls), 2)
        self.assertEqual(len(fallback.calls), 2)
        self.assertEqual([call[1] for call in fallback.calls], ["1h", "1d"])
        # The fallback is asked for the same instrument and window.
        self.assertEqual(fallback.calls[0][2:], primary.calls[0][2:])
        self.assertEqual(
            set(Candle.objects.values_list("source", flat=True)), {"kraken"}
        )

    def test_fallback_error_reports_both_providers(self):
        primary = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Binance unavailable.")}
        )
        fallback = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Kraken unavailable.")}
        )

        summary = self.sync(primary, fallback_adapter=fallback)

        self.assertEqual(summary["fallback_used"], 0)
        self.assertEqual(summary["inserted"], 0)
        self.assertEqual(len(summary["failed"]), 2)
        for entry in summary["failed"]:
            self.assertIn("Binance unavailable.", entry["error"])
            self.assertIn("fallback failed: Kraken unavailable.", entry["error"])
        self.assertEqual(Candle.objects.count(), 0)

    def test_fallback_value_error_is_reported_as_provider_failure(self):
        primary = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Binance unavailable.")}
        )
        fallback = FakeAdapter(errors={"BTCUSDT": ValueError("bad candle payload")})

        summary = self.sync(primary, fallback_adapter=fallback)

        self.assertEqual(summary["fallback_used"], 0)
        self.assertEqual(len(summary["failed"]), 2)
        self.assertIn("fallback failed: bad candle payload", summary["failed"][0]["error"])

    def test_naive_now_raises(self):
        with self.assertRaises(ValueError):
            self.sync(FakeAdapter(), now=datetime(2025, 3, 10, 12))


class SyncBinanceCandlesTaskTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument()

    def test_task_uses_binance_adapter_and_ingests_candles(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12))],
                "1d": [make_record(utc(2025, 3, 10))],
            }
        )
        with patch(
            "apps.markets.tasks.create_adapter", return_value=adapter
        ) as create:
            summary = sync_binance_candles()

        self.assertEqual(
            [call.args[0] for call in create.call_args_list], ["binance", "kraken"]
        )
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(Candle.objects.count(), 2)

    def test_task_uses_kraken_fallback_when_binance_fails(self):
        primary = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Binance unavailable.")}
        )
        fallback = FakeAdapter(
            records_by_timeframe={
                "1h": [make_record(utc(2025, 3, 10, 12))],
                "1d": [make_record(utc(2025, 3, 10))],
            }
        )
        def factory(name, **kwargs):
            return {"binance": primary, "kraken": fallback}[name]

        with patch(
            "apps.markets.tasks.create_adapter", side_effect=factory
        ) as create:
            summary = sync_binance_candles()

        self.assertEqual(
            [call.args[0] for call in create.call_args_list], ["binance", "kraken"]
        )
        self.assertEqual(summary["fallback_used"], 2)
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(summary["failed"], [])
        self.assertEqual(len(fallback.calls), 2)
        self.assertEqual(Candle.objects.count(), 2)

    @override_settings(MARKET_DATA_FALLBACK_ENABLED=False)
    def test_task_skips_fallback_when_disabled(self):
        primary = FakeAdapter(
            errors={"BTCUSDT": MarketDataProviderError("Binance unavailable.")}
        )
        fallback = FakeAdapter(
            records_by_timeframe={"1h": [make_record(utc(2025, 3, 10, 12))]}
        )
        with patch(
            "apps.markets.tasks.create_adapter", return_value=primary
        ) as create:
            summary = sync_binance_candles()

        create.assert_called_once_with("binance")
        self.assertEqual(summary["fallback_used"], 0)
        self.assertEqual(fallback.calls, [])
        self.assertEqual(len(summary["failed"]), 2)
        self.assertEqual(Candle.objects.count(), 0)

    def test_task_is_registered_and_scheduled_every_15_minutes(self):
        entry = settings.CELERY_BEAT_SCHEDULE["sync-binance-candles"]
        self.assertEqual(entry["task"], sync_binance_candles.name)
        self.assertEqual(entry["schedule"], 900)
        self.assertIn(sync_binance_candles.name, celery_app.tasks)


class SyncTrackedEquitiesCandlesTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument(
            symbol="AAPL",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        self.now = utc(2025, 3, 10, 12, 34)
        self.lookback = timedelta(days=2)

    def sync(self, adapter, **overrides):
        options = {
            "adapter": adapter,
            "now": self.now,
            "timeframes": ["1d", "1w"],
            "lookback": self.lookback,
        }
        options.update(overrides)
        return sync_tracked_equities_candles(**options)

    def test_fetches_configured_timeframes_with_aligned_windows(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1d": [make_record(utc(2025, 3, 10))],
                "1w": [make_record(utc(2025, 3, 10))],
            }
        )

        summary = self.sync(adapter)

        self.assertEqual(
            adapter.calls,
            [
                ("AAPL", "1d", utc(2025, 3, 8), utc(2025, 3, 10)),
                ("AAPL", "1w", utc(2025, 3, 3), utc(2025, 3, 10)),
            ],
        )
        self.assertEqual(summary["inserted"], 2)
        self.assertEqual(summary["updated"], 0)
        self.assertEqual(summary["rejected"], 0)
        self.assertEqual(summary["failed"], [])
        self.assertEqual(Candle.objects.filter(timeframe="1d").count(), 1)
        self.assertEqual(Candle.objects.filter(timeframe="1w").count(), 1)

    def test_skips_inactive_and_non_equity_instruments(self):
        make_instrument(symbol="ETHUSDT", base_currency="ETH", is_active=False)
        make_instrument(symbol="BTCUSDT", base_currency="BTC")
        adapter = FakeAdapter(records_by_timeframe={"1d": [make_record(utc(2025, 3, 10))]})

        self.sync(adapter)

        self.assertEqual([call[0] for call in adapter.calls], ["AAPL", "AAPL"])
        self.assertEqual(Candle.objects.count(), 1)

    def test_provider_error_does_not_stop_other_instruments(self):
        make_instrument(
            symbol="MSFT",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )
        adapter = FakeAdapter(
            records_by_timeframe={"1d": [make_record(utc(2025, 3, 10))]},
            errors={"MSFT": MarketDataProviderError("Invalid symbol.")},
        )

        summary = self.sync(adapter)

        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(len(summary["failed"]), 2)
        self.assertEqual({entry["instrument"] for entry in summary["failed"]}, {"NASDAQ:MSFT"})
        self.assertIn("Invalid symbol", summary["failed"][0]["error"])
        self.assertEqual(Candle.objects.filter(instrument__symbol="AAPL").count(), 1)
        self.assertEqual(Candle.objects.filter(instrument__symbol="MSFT").count(), 0)

    def test_naive_now_raises(self):
        with self.assertRaises(ValueError):
            self.sync(FakeAdapter(), now=datetime(2025, 3, 10, 12))


class SyncEquitiesCandlesTaskTests(TestCase):
    def setUp(self):
        self.instrument = make_instrument(
            symbol="AAPL",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="",
            quote_currency="USD",
        )

    def test_task_uses_configured_equities_adapter_and_ingests_candles(self):
        adapter = FakeAdapter(
            records_by_timeframe={
                "1d": [make_record(utc(2025, 3, 10))],
                "1w": [make_record(utc(2025, 3, 10))],
            }
        )
        with patch(
            "apps.markets.tasks.create_adapter", return_value=adapter
        ) as create:
            summary = sync_equities_candles()

        self.assertEqual(
            [call.args[0] for call in create.call_args_list],
            ["yahoo", "stooq"],
        )
        self.assertEqual(summary["inserted"], 1)
        self.assertEqual(Candle.objects.count(), 1)

    def test_task_is_registered_and_scheduled_daily(self):
        entry = settings.CELERY_BEAT_SCHEDULE["sync-equities-candles"]
        self.assertEqual(entry["task"], sync_equities_candles.name)
        self.assertEqual(entry["schedule"], 86400)
        self.assertIn(sync_equities_candles.name, celery_app.tasks)
