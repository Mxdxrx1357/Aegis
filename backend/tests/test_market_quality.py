"""Tests for candle quality checks and the quality API endpoint."""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.markets.quality import check_candle_quality


class CandleQualityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com", password="x")
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.now = timezone.now().replace(minute=0, second=0, microsecond=0)

    def _candle(self, hours_ago: int, close: str):
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=self.now - timedelta(hours=hours_ago),
            open=Decimal(close),
            high=Decimal(close),
            low=Decimal(close),
            close=Decimal(close),
            volume=Decimal("1"),
        )

    def test_contiguous_fresh_candles_are_ok(self):
        for index in range(5):
            self._candle(hours_ago=4 - index, close="100")
        result = check_candle_quality(self.instrument, "1h", now=self.now + timedelta(minutes=30))
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["candle_count"], 5)
        self.assertEqual(result["missing_candles"], 0)
        self.assertFalse(result["stale"])
        self.assertEqual(result["price_jump_count"], 0)

    def test_gap_stale_and_price_jump_raise_warnings(self):
        self._candle(hours_ago=50, close="100")
        self._candle(hours_ago=5, close="200")
        result = check_candle_quality(self.instrument, "1h", now=self.now)
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["missing_candles"], 44)
        self.assertTrue(result["stale"])
        self.assertEqual(result["price_jump_count"], 1)
        self.assertTrue(any("missing" in warning for warning in result["warnings"]))
        self.assertTrue(any("stale" in warning for warning in result["warnings"]))
        self.assertTrue(any("move above" in warning for warning in result["warnings"]))

    def test_empty_range_is_error(self):
        result = check_candle_quality(self.instrument, "1h", now=self.now)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["candle_count"], 0)
        self.assertIsNone(result["latest_timestamp"])

    def test_quality_endpoint_requires_login_and_timeframe(self):
        url = f"/api/v1/instruments/{self.instrument.id}/quality/"
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 400)
        response = self.client.get(url + "?timeframe=1h")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "error")
        self.assertEqual(self.client.get(url + "?timeframe=9h").status_code, 400)
