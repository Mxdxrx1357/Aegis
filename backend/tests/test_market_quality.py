"""Tests for candle quality checks and the quality API endpoint."""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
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
            self._candle(hours_ago=4 - index, close=str(100 + index))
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


class CandleQualityMonitorTests(TestCase):
    def setUp(self):
        self.instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        self.now = timezone.now().replace(minute=0, second=0, microsecond=0)

    def add(self, hours_ago, price, volume="1", timestamp=None, close=None):
        when = timestamp or (self.now - timedelta(hours=hours_ago))
        open_price = Decimal(str(price))
        close_value = Decimal(str(close if close is not None else price))
        high = max(open_price, close_value)
        low = min(open_price, close_value)
        return Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=when,
            open=open_price,
            high=high,
            low=low,
            close=close_value,
            volume=Decimal(volume),
        )

    def test_reports_duplicates_outliers_and_clock_drift(self):
        self.add(4, 100, "1")
        self.add(3, 100, "1")  # Repeated identical OHLCV bar.
        self.add(2, 200, "1")  # 100% price outlier.
        self.add(1, 200, "1")
        future = self.add(0, 200, "1", timestamp=self.now + timedelta(hours=2))
        result = check_candle_quality(self.instrument, "1h", now=self.now)
        self.assertEqual(result["status"], "warning")
        self.assertGreaterEqual(result["duplicate_count"], 1)
        self.assertEqual(result["outlier_count"], result["price_jump_count"])
        self.assertGreaterEqual(result["outlier_count"], 1)
        self.assertTrue(result["clock_drift"])
        self.assertEqual(result["clock_drift_count"], 1)
        self.assertTrue(any("future" in warning.lower() for warning in result["warnings"]))
        self.assertTrue(
            any("duplicate" in warning.lower() for warning in result["warnings"])
        )
        self.assertIn(future.timestamp.isoformat().replace("+00:00", "Z"), result["clock_drift_samples"])

    def test_market_quality_status_groups_by_market(self):
        for index in range(4):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=self.now - timedelta(hours=3 - index),
                open=Decimal(str(100 + index)),
                high=Decimal(str(100 + index)),
                low=Decimal(str(100 + index)),
                close=Decimal(str(100 + index)),
                volume=Decimal(str(1 + index)),
            )
        equity = Instrument.objects.create(
            symbol="AAPL",
            name="Apple",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            base_currency="AAPL",
            quote_currency="USD",
        )
        user = User.objects.create_user(email="viewer@example.com")
        self.client.force_login(user)
        url = "/api/v1/instruments/quality/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "error")
        markets = {item["market"]: item for item in payload["markets"]}
        self.assertEqual(markets["CRYPTO"]["status"], "ok")
        self.assertEqual(markets["CRYPTO"]["instrument_count"], 1)
        self.assertEqual(markets["EQUITY"]["status"], "error")
        self.assertEqual(markets["EQUITY"]["instruments"][0]["instrument_id"], str(equity.id))


@override_settings(PAPER_DATA_QUALITY_BLOCK_ENABLED=True)
class PaperDataQualityBlockTests(TestCase):
    def setUp(self):
        from apps.paper_trading.services import create_account
        from apps.workspaces.services import create_workspace

        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0"),
        )

    def add_recent(self):
        from datetime import timezone as dt_timezone
        now = timezone.now().astimezone(dt_timezone.utc).replace(
            minute=0, second=0, microsecond=0
        )
        for index in range(3):
            price = Decimal(str(100 + index))
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=now - timedelta(hours=2 - index),
                open=price,
                high=price,
                low=price,
                close=price,
                volume=Decimal(str(1 + index)),
            )

    def test_bad_or_stale_data_blocks_paper_fill(self):
        from django.core.exceptions import ValidationError
        from apps.paper_trading.services import place_order

        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=self.now_old(),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
            )
        self.assertIn("data_quality", ctx.exception.message_dict)

    def test_fresh_clean_data_allows_paper_fill(self):
        from apps.paper_trading.services import place_order

        self.add_recent()
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(order.status, "filled")

    @staticmethod
    def now_old():
        return timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(days=30)
