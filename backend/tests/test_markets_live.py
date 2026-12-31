"""Tests for on-demand candle refresh from market data providers."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets import live
from apps.markets.adapters.binance import MarketDataProviderError
from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument

PASSWORD = "Vault-9-River-2026!"
NOW = datetime(2025, 1, 2, 10, 30, tzinfo=dt_timezone.utc)


def record(hour, close="105", day=2):
    return CandleRecord(
        timestamp=datetime(2025, 1, day, hour, tzinfo=dt_timezone.utc),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("95"),
        close=Decimal(close),
        volume=Decimal("12.5"),
    )


def recent_record(hours_ago, close="107"):
    """A closed bar relative to the real clock, for endpoint tests."""
    current = timezone.now().replace(minute=0, second=0, microsecond=0)
    return CandleRecord(
        timestamp=current - timedelta(hours=hours_ago),
        open=Decimal("100"),
        high=Decimal("110"),
        low=Decimal("95"),
        close=Decimal(close),
        volume=Decimal("12.5"),
    )


class FakeAdapter:
    provider_name = "fake"

    def __init__(self, records=(), error=None):
        self.records = list(records)
        self.error = error
        self.calls = []

    def fetch_candles(self, *, instrument, timeframe, start, end):
        self.calls.append({"start": start, "end": end, "symbol": instrument.symbol})
        if self.error:
            raise MarketDataProviderError(self.error)
        return [
            row
            for row in self.records
            if start <= row.timestamp <= end
        ]


class LiveRefreshTests(TestCase):
    def setUp(self):
        cache.clear()
        self.btc = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
            tick_size=Decimal("0.01"),
            lot_size=Decimal("0.001"),
        )

    def tearDown(self):
        cache.clear()

    def test_refresh_stores_only_closed_bars(self):
        adapter = FakeAdapter(records=[record(7), record(8, close="106"), record(9, close="107"), record(10, close="999")])

        summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=0, adapters=[adapter]
        )

        self.assertEqual(summary["status"], "refreshed")
        self.assertEqual(summary["inserted"], 3)
        self.assertEqual(summary["provider"], "fake")
        stored = list(
            Candle.objects.filter(instrument=self.btc, timeframe="1h")
            .order_by("timestamp")
            .values_list("timestamp", "close", "source")
        )
        self.assertEqual([row[0].hour for row in stored], [7, 8, 9])
        self.assertEqual(stored[2][1], Decimal("107"))
        self.assertEqual(stored[0][2], "fake")
        # The window covers the lookback bars up to now, never the future.
        self.assertEqual(adapter.calls[0]["start"], NOW.replace(minute=0) - timedelta(hours=4))
        self.assertEqual(adapter.calls[0]["end"], NOW)

    def test_second_refresh_inside_the_interval_is_throttled(self):
        first = FakeAdapter(records=[record(9)])
        second = FakeAdapter(records=[record(9, close="200")])

        first_summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=60, adapters=[first]
        )
        second_summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=60, adapters=[second]
        )

        self.assertEqual(first_summary["status"], "refreshed")
        self.assertEqual(second_summary["status"], "throttled")
        self.assertFalse(second_summary["refreshed"])
        self.assertEqual(second.calls, [])
        self.assertEqual(Candle.objects.get().close, Decimal("105"))

    def test_provider_failure_is_reported_not_raised(self):
        adapter = FakeAdapter(error="Binance API returned HTTP 503.")

        summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=0, adapters=[adapter]
        )

        self.assertEqual(summary["status"], "error")
        self.assertIn("503", summary["error"])
        self.assertFalse(summary["refreshed"])

    def test_failed_provider_lets_the_next_candidate_try(self):
        broken = FakeAdapter(error="primary down")
        working = FakeAdapter(records=[record(9)])

        summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=0, adapters=[broken, working]
        )

        self.assertEqual(summary["status"], "refreshed")
        self.assertEqual(summary["provider"], "fake")
        self.assertEqual(len(broken.calls), 1)
        self.assertEqual(len(working.calls), 1)

    def test_non_fixed_timeframe_is_skipped(self):
        adapter = FakeAdapter(records=[record(9)])

        summary = live.refresh_recent_candles(
            self.btc, "1w", now=NOW, min_interval=0, adapters=[adapter]
        )

        self.assertEqual(summary["status"], "timeframe")
        self.assertEqual(adapter.calls, [])

    def test_fetch_history_returns_the_requested_closed_bars(self):
        adapter = FakeAdapter(records=[record(hour) for hour in range(0, 11)])

        result = live.fetch_candle_history(
            self.btc, "1h", bars=5, now=NOW, adapters=[adapter]
        )

        self.assertEqual(result.inserted, 5)
        expected = [6, 7, 8, 9]
        hours = list(
            Candle.objects.filter(instrument=self.btc, timeframe="1h")
            .order_by("timestamp")
            .values_list("timestamp", flat=True)
        )
        self.assertEqual([value.hour for value in hours][1:], expected)
        self.assertEqual(hours[0].hour, 5)
        self.assertLessEqual(hours[-1], NOW.replace(hour=9, minute=0))

    def test_fetch_history_without_provider_raises(self):
        with self.assertRaises(ValueError):
            live.fetch_candle_history(self.btc, "1h", bars=5, now=NOW, adapters=[])

    def _generated_bars(self, count=6):
        hour = NOW.replace(minute=0)
        return [
            Candle.objects.create(
                instrument=self.btc,
                timeframe="1h",
                timestamp=hour - timedelta(hours=offset),
                open=Decimal("1.15"),
                high=Decimal("1.15"),
                low=Decimal("1.15"),
                close=Decimal("1.15"),
                volume=Decimal("1"),
                source="seed",
            )
            for offset in range(1, count + 1)
        ]

    def test_refresh_replaces_generated_demo_bars_with_provider_history(self):
        # Generated demo bars sit near 1.15 while provider history sits near
        # 100; appending the two would create a false 98% price jump.
        self._generated_bars()
        adapter = FakeAdapter(records=[record(hour) for hour in range(0, 11)])

        summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=0, adapters=[adapter]
        )

        self.assertEqual(summary["status"], "refreshed")
        stored = Candle.objects.filter(instrument=self.btc, timeframe="1h")
        self.assertFalse(stored.filter(source="seed").exists())
        self.assertEqual(stored.count(), 10)
        self.assertEqual(set(stored.values_list("source", flat=True)), {"fake"})
        self.assertEqual(
            stored.order_by("timestamp").first().close, Decimal("105.0000000000")
        )

    def test_refresh_keeps_generated_bars_when_provider_returns_no_history(self):
        self._generated_bars(count=1)
        adapter = FakeAdapter(records=[])

        summary = live.refresh_recent_candles(
            self.btc, "1h", now=NOW, min_interval=0, adapters=[adapter]
        )

        self.assertEqual(summary["status"], "error")
        self.assertFalse(summary["refreshed"])
        stored = Candle.objects.get(instrument=self.btc, timeframe="1h")
        self.assertEqual(stored.source, "seed")
        self.assertEqual(stored.close, Decimal("1.1500000000"))

    def test_fetch_history_with_replace_keeps_rows_when_provider_returns_nothing(self):
        self._generated_bars(count=1)

        result = live.fetch_candle_history(
            self.btc,
            "1h",
            bars=5,
            now=NOW,
            adapters=[FakeAdapter(records=[])],
            replace=True,
        )

        self.assertEqual(result.inserted, 0)
        self.assertEqual(
            Candle.objects.filter(instrument=self.btc, timeframe="1h").count(), 1
        )


class CandleRefreshEndpointTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="trader@example.com", password=PASSWORD)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.btc = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
            tick_size=Decimal("0.01"),
            lot_size=Decimal("0.001"),
        )
        self.url = reverse("markets:candle-list", args=[self.btc.id])

    def tearDown(self):
        cache.clear()

    def test_refresh_parameter_fetches_then_returns_the_new_candle(self):
        adapter = FakeAdapter(records=[recent_record(1, close="107")])
        with mock.patch.object(live, "create_adapter", return_value=adapter), mock.patch.object(
            live,
            "providers_for",
            return_value=[SimpleNamespace(name="binance")],
        ):
            response = self.client.get(
                self.url, {"timeframe": "1h", "limit": 10, "latest": "true", "refresh": "1"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Aegis-Candle-Status"], "refreshed")
        self.assertEqual([row["close"] for row in response.json()], ["107.0000000000"])
        self.assertEqual(len(adapter.calls), 1)

    def test_reads_do_not_refresh_without_the_parameter(self):
        adapter = FakeAdapter(records=[record(9)])
        with mock.patch.object(live, "create_adapter", return_value=adapter):
            response = self.client.get(self.url, {"timeframe": "1h", "latest": "true"})

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("X-Aegis-Candle-Status", response)
        self.assertEqual(adapter.calls, [])

    def test_provider_outage_still_returns_stored_candles(self):
        Candle.objects.create(
            instrument=self.btc,
            timeframe="1h",
            timestamp=datetime(2025, 1, 2, 9, tzinfo=dt_timezone.utc),
            open=Decimal("100"),
            high=Decimal("110"),
            low=Decimal("95"),
            close=Decimal("105"),
            volume=Decimal("12.5"),
        )
        adapter = FakeAdapter(error="provider down")
        with mock.patch.object(live, "create_adapter", return_value=adapter), mock.patch.object(
            live,
            "providers_for",
            return_value=[SimpleNamespace(name="binance")],
        ):
            response = self.client.get(
                self.url, {"timeframe": "1h", "latest": "true", "refresh": "true"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Aegis-Candle-Status"], "error")
        self.assertEqual(len(response.json()), 1)
