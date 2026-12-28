"""Hand-checked tests for the backtest simulation engine and metrics."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import SimpleTestCase

from apps.backtesting.engine import (
    BacktestInputError,
    Bar,
    periods_per_year_for,
    simulate,
)


def utc(day: int) -> datetime:
    return datetime(2025, 1, day, tzinfo=dt_timezone.utc)


def bars(prices):
    """Build daily bars where open and close both equal each price."""
    return [
        Bar(
            timestamp=utc(1) + timedelta(days=index),
            open=Decimal(str(price)),
            high=Decimal(str(price)),
            low=Decimal(str(price)),
            close=Decimal(str(price)),
        )
        for index, price in enumerate(prices)
    ]


def run(prices, signals, *, capital="1000", fee="0", slippage_bps="0", timeframe="1d"):
    return simulate(
        candles=bars(prices),
        signals=signals,
        initial_capital=Decimal(capital),
        fee_rate=Decimal(fee),
        slippage_bps=Decimal(slippage_bps),
        timeframe=timeframe,
    )


class BacktestEngineTests(SimpleTestCase):
    def test_flat_signals_keep_equity_and_trade_nothing(self):
        result = run([100, 110, 120], [0, 0, 0])

        self.assertEqual(result.final_equity, Decimal("1000"))
        self.assertEqual(result.trades, [])
        self.assertEqual([equity for _, equity in result.equity_curve], [Decimal("1000")] * 3)
        self.assertEqual(result.metrics["total_return"], 0.0)
        self.assertEqual(result.metrics["max_drawdown"], 0.0)
        self.assertEqual(result.metrics["number_of_trades"], 0)

    def test_long_signal_buys_next_open_and_sells_at_final_close(self):
        # Signal 1 on bar 0 buys at bar 1 open (100), holds, sells at last close (120).
        result = run([100, 100, 120], [1, 1, 1])

        self.assertEqual(len(result.trades), 2)
        buy, sell = result.trades
        self.assertEqual((buy.side, buy.price, buy.quantity), ("buy", Decimal("100"), Decimal("10")))
        self.assertEqual((sell.side, sell.price, sell.quantity), ("sell", Decimal("120"), Decimal("10")))
        self.assertEqual(result.final_equity, Decimal("1200"))
        self.assertAlmostEqual(result.metrics["total_return"], 0.2)
        self.assertEqual(result.metrics["number_of_trades"], 2)

    def test_short_signal_profits_when_price_falls(self):
        result = run([100, 100, 80], [-1, -1, -1])

        self.assertEqual(len(result.trades), 2)
        self.assertEqual(result.trades[0].side, "sell")
        self.assertEqual(result.trades[0].quantity, Decimal("10"))
        self.assertEqual(result.trades[1].side, "buy")
        self.assertEqual(result.final_equity, Decimal("1200"))
        self.assertAlmostEqual(result.metrics["total_return"], 0.2)

    def test_fee_is_charged_on_both_sides(self):
        # Initial 10100, price 100, fee 1%: quantity 100, buy cost 10000 + 100 fee.
        result = run([100, 100, 120], [1, 1, 1], capital="10100", fee="0.01")

        self.assertEqual(result.trades[0].quantity, Decimal("100"))
        self.assertEqual(result.trades[0].fee, Decimal("100"))
        self.assertEqual(result.trades[1].fee, Decimal("120"))
        self.assertEqual(result.final_equity, Decimal("11880"))

    def test_slippage_moves_price_against_the_trade(self):
        # Buy at 100 * 1.01 = 101, sell at 120 * 0.99 = 118.8.
        result = run([100, 100, 120], [1, 1, 1], capital="10100", slippage_bps="100")

        self.assertEqual(result.trades[0].quantity, Decimal("100"))
        self.assertEqual(result.trades[0].price, Decimal("101"))
        self.assertEqual(result.trades[1].price, Decimal("118.8"))
        self.assertEqual(result.final_equity, Decimal("11880"))

    def test_last_signal_does_not_trade(self):
        result = run([100, 100, 100], [0, 0, 1])

        self.assertEqual(result.trades, [])
        self.assertEqual(result.final_equity, Decimal("1000"))

    def test_signal_change_closes_and_reopens_position(self):
        # Bar 0 signal 1 -> buy at bar 1 open 100. Bar 1 signal 0 -> sell at bar 2 open 110.
        result = run([100, 100, 110], [1, 0, 0])

        self.assertEqual([trade.side for trade in result.trades], ["buy", "sell"])
        self.assertEqual(result.final_equity, Decimal("1100"))

    def test_losing_long_reports_drawdown(self):
        result = run([100, 100, 80], [1, 1, 1])

        self.assertEqual(result.final_equity, Decimal("800"))
        self.assertAlmostEqual(result.metrics["max_drawdown"], 0.2)
        self.assertLess(result.metrics["total_return"], 0)

    def test_wiped_out_account_reports_full_drawdown_without_crashing(self):
        # Short 10 units at 100; price doubles to 200 and the account is
        # closed at zero. Metrics must still be produced.
        result = run([100, 100, 200], [-1, -1, -1])

        self.assertEqual(result.final_equity, Decimal("0"))
        self.assertEqual(result.metrics["max_drawdown"], 1.0)
        self.assertIsNone(result.metrics["annualized_return"])
        self.assertEqual(result.metrics["number_of_trades"], 2)
        self.assertEqual(result.metrics["total_return"], -1.0)

    def test_metrics_include_risk_ratios_or_none(self):
        result = run([100, 105, 103, 110], [1, 1, 1, 1])

        metrics = result.metrics
        for key in (
            "periods_per_year",
            "initial_capital",
            "final_equity",
            "total_return",
            "annualized_return",
            "annualized_volatility",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "number_of_trades",
        ):
            self.assertIn(key, metrics)
        self.assertEqual(metrics["periods_per_year"], 365)
        self.assertEqual(metrics["initial_capital"], "1000.0000000000")

    def test_validation_errors(self):
        with self.assertRaises(BacktestInputError):
            run([100], [0])  # Fewer than two bars.
        with self.assertRaises(BacktestInputError):
            run([100, 101], [0])  # Signals length mismatch.
        with self.assertRaises(BacktestInputError):
            run([100, 101], [0, 0], capital="0")
        with self.assertRaises(BacktestInputError):
            run([100, 101], [0, 0], fee="1")
        with self.assertRaises(BacktestInputError):
            run([100, 101], [0, 0], slippage_bps="-1")
        with self.assertRaises(BacktestInputError):
            run([100, 101], [0, 0], timeframe="2h")


class SessionAndParticipationTests(SimpleTestCase):
    def test_periods_per_year_for_equity_uses_252_days(self):
        self.assertEqual(periods_per_year_for("1d", "equity"), 252)
        self.assertEqual(periods_per_year_for("1d", "crypto"), 365)
        self.assertEqual(periods_per_year_for("1d"), 365)
        # Intraday equity counts use the 6.5 hour session, not 24 hours.
        self.assertEqual(periods_per_year_for("1h", "equity"), 252 * 6)
        self.assertEqual(periods_per_year_for("1h", "crypto"), 365 * 24)
        self.assertEqual(periods_per_year_for("1d", "forex"), 260)
        self.assertEqual(periods_per_year_for("1h", "forex"), 260 * 24)

    def test_participation_rate_caps_fill_size(self):
        # Bar volume is 5; participation rate 0.5 allows buying at most 2.5 units.
        candle_bars = [
            Bar(
                timestamp=utc(1),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("5"),
            ),
            Bar(
                timestamp=utc(2),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("5"),
            ),
        ]
        result = simulate(
            candles=candle_bars,
            signals=[1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            timeframe="1d",
            max_participation_rate=Decimal("0.5"),
        )
        # Without the cap the buy would be 10 units; with the cap it is 2.5.
        self.assertEqual(result.trades[0].quantity, Decimal("2.5"))



class MarketImpactAndPartialFillTests(SimpleTestCase):
    def test_market_impact_moves_execution_price(self):
        candle_bars = [
            Bar(
                timestamp=utc(1),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
            Bar(
                timestamp=utc(2),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
        ]
        result = simulate(
            candles=candle_bars,
            signals=[1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            timeframe="1d",
            max_participation_rate=Decimal("0.5"),
            market_impact_bps=Decimal("100"),
        )
        self.assertEqual(result.trades[0].price, Decimal("100.5"))



class LimitOrderTests(SimpleTestCase):
    def test_limit_order_fills_when_bar_crosses_limit(self):
        # A 50 bps limit offset places a buy limit below the open. The bar's
        # low crosses it, so the fill happens at the limit price.
        candle_bars = [
            Bar(
                timestamp=utc(1),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
            Bar(
                timestamp=utc(2),
                open=Decimal("100"),
                high=Decimal("101"),
                low=Decimal("99"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
            Bar(
                timestamp=utc(3),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
        ]
        result = simulate(
            candles=candle_bars,
            signals=[1, 1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            timeframe="1d",
            limit_offset_bps=Decimal("50"),
        )
        self.assertEqual(len(result.trades), 2)
        self.assertEqual(result.trades[0].side, "buy")
        self.assertEqual(result.trades[0].price, Decimal("99.5"))

    def test_limit_order_does_not_fill_when_bar_does_not_cross(self):
        candle_bars = [
            Bar(
                timestamp=utc(1),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
            Bar(
                timestamp=utc(2),
                open=Decimal("100"),
                high=Decimal("101"),
                low=Decimal("99.5"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
            Bar(
                timestamp=utc(3),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("10"),
            ),
        ]
        result = simulate(
            candles=candle_bars,
            signals=[1, 1, 1],
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            timeframe="1d",
            limit_offset_bps=Decimal("100"),  # limit at 99.0, bar low 99.5 -> no cross
        )
        # The limit never crosses, so no buy trade is recorded.
        self.assertEqual(result.trades, [])


class MultiTimeframeTests(SimpleTestCase):
    def test_resample_bars_aggregates_ohlcv(self):
        from apps.backtesting.engine import resample_bars

        start = utc(1)
        raw = [
            Bar(start, Decimal("10"), Decimal("12"), Decimal("9"), Decimal("11"), Decimal("5")),
            Bar(start + timedelta(hours=1), Decimal("11"), Decimal("15"), Decimal("10"), Decimal("14"), Decimal("7")),
        ]
        result = resample_bars(raw, "4h")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].open, Decimal("10"))
        self.assertEqual(result[0].close, Decimal("14"))
        self.assertEqual(result[0].high, Decimal("15"))
        self.assertEqual(result[0].low, Decimal("9"))
        self.assertEqual(result[0].volume, Decimal("12"))

    def test_align_signals_waits_for_signal_bar_close(self):
        from apps.backtesting.engine import align_signals

        start = utc(1)
        execution = [
            Bar(start, Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1")),
            Bar(start + timedelta(hours=4), Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1")),
            Bar(start + timedelta(hours=8), Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1")),
        ]
        signal_bars = [
            Bar(start, Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1")),
            Bar(start + timedelta(hours=4), Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1")),
        ]
        aligned = align_signals(execution, signal_bars, [1, -1], signal_timeframe="4h")
        self.assertEqual(aligned[0], 1)
        self.assertEqual(aligned[1], -1)
