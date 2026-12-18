"""Tests for extended backtest metrics and trade CSV export."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.backtesting.engine import Bar, simulate
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import create_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


def _utc(day):
    return datetime(2025, 1, day, tzinfo=dt_timezone.utc)


def _bars(prices):
    return [
        Bar(
            timestamp=_utc(1) + timedelta(days=index),
            open=Decimal(str(price)),
            high=Decimal(str(price)),
            low=Decimal(str(price)),
            close=Decimal(str(price)),
        )
        for index, price in enumerate(prices)
    ]


class BacktestAnalysisMetricsTests(SimpleTestCase):
    def test_long_trade_extra_metrics(self):
        result = simulate(
            candles=_bars([100, 100, 120]),
            signals=[1, 1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
        )
        metrics = result.metrics
        # Buy and hold from first close to last close.
        self.assertAlmostEqual(metrics["buy_and_hold_return"], 0.2)
        self.assertEqual(metrics["win_rate"], 1.0)
        # In market on bars 1 and 2 out of 3.
        self.assertAlmostEqual(metrics["exposure"], 2 / 3)
        # Buy notional 1000 + sell notional 1200 = 2200 / 1000 capital.
        self.assertAlmostEqual(metrics["turnover"], 2.2)

    def test_losing_trade_reports_zero_win_rate(self):
        result = simulate(
            candles=_bars([100, 100, 80]),
            signals=[1, 1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
        )
        self.assertEqual(result.metrics["win_rate"], 0.0)
        self.assertAlmostEqual(result.metrics["buy_and_hold_return"], -0.2)

    def test_position_flip_resets_average_cost_for_win_rate(self):
        # Buy 10 at 100, sell 20 at 120 (closes long at +200, opens short 10
        # at average cost 120), buy 10 at 110 (closes short at +100).
        result = simulate(
            candles=_bars([100, 100, 120, 120, 110]),
            signals=[1, -1, -1, 0, 0],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
        )
        self.assertEqual([trade.side for trade in result.trades], ["buy", "sell", "buy"])
        self.assertEqual(result.trades[1].quantity, Decimal("20"))
        self.assertEqual(result.metrics["win_rate"], 1.0)

    def test_flat_strategy_has_no_win_rate(self):
        result = simulate(
            candles=_bars([100, 100, 120]),
            signals=[0, 0, 0],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
        )
        self.assertIsNone(result.metrics["win_rate"])
        self.assertEqual(result.metrics["exposure"], 0.0)
        self.assertEqual(result.metrics["turnover"], 0.0)


class BacktestExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password="x")
        self.workspace = create_workspace(name="Export Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(
            hours=3
        )
        for index in range(3):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=start + timedelta(hours=index),
                open=Decimal("100"),
                high=Decimal("102"),
                low=Decimal("99"),
                close=Decimal("100"),
                volume=Decimal("1"),
            )
        strategy = create_strategy(workspace=self.workspace, name="Export Strategy")
        self.version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
        )
        self.run = create_backtest_run(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=start,
            end=start + timedelta(hours=2),
            created_by=self.user,
        )
        self.run.status = BacktestRun.Status.COMPLETED
        self.run.trades = [
            {
                "timestamp": "2025-01-01T00:00:00Z",
                "side": "buy",
                "quantity": "1.000000000000",
                "price": "100.0000000000",
                "fee": "0.1000000000",
            }
        ]
        self.run.save(update_fields=["status", "trades"])

    def test_owner_downloads_trades_csv(self):
        self.client.force_login(self.user)
        url = (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/"
            f"{self.run.id}/trades.csv/"
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        body = response.content.decode()
        self.assertIn("timestamp,side,quantity,price,fee", body)
        self.assertIn("2025-01-01T00:00:00Z,buy,1.000000000000", body)

    def test_outsider_cannot_download_trades_csv(self):
        outsider = User.objects.create_user(email="outsider@example.com", password="x")
        self.client.force_login(outsider)
        url = (
            f"/api/v1/workspaces/{self.workspace.id}/backtests/"
            f"{self.run.id}/trades.csv/"
        )
        self.assertEqual(self.client.get(url).status_code, 404)
