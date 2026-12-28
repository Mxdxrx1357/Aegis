"""Hand-checked tests for the shared execution model and vectorized engine."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import SimpleTestCase

from apps.analytics.execution import (
    ExecutionAssumptions,
    periods_per_year_for,
)
from apps.analytics.vectorized import (
    ParameterEvaluation,
    VectorizedResult,
    explore_parameters,
    parameter_combinations,
    simulate_positions,
)
from apps.backtesting.engine import BacktestInputError, Bar, simulate


def utc(day: int) -> datetime:
    return datetime(2025, 1, day, tzinfo=dt_timezone.utc)


def bars_from(opens, closes):
    """Build bar-by-bar engine candles from open and close series."""
    return [
        Bar(
            timestamp=utc(1) + timedelta(days=index),
            open=Decimal(str(open_price)),
            high=Decimal(str(max(open_price, close_price))),
            low=Decimal(str(min(open_price, close_price))),
            close=Decimal(str(close_price)),
        )
        for index, (open_price, close_price) in enumerate(zip(opens, closes))
    ]


class ExecutionAssumptionsTests(SimpleTestCase):
    def test_defaults_and_cost_helpers(self):
        assumptions = ExecutionAssumptions()
        self.assertEqual(assumptions.initial_capital, 1000.0)
        self.assertEqual(assumptions.fee_rate, 0.0)
        self.assertEqual(assumptions.slippage_bps, 0.0)
        self.assertEqual(assumptions.buy_price(100.0), 100.0)
        self.assertEqual(assumptions.sell_price(100.0), 100.0)
        self.assertEqual(assumptions.fee(500.0), 0.0)

        costly = ExecutionAssumptions(
            initial_capital="5000", fee_rate="0.001", slippage_bps="100"
        )
        self.assertEqual(costly.initial_capital, 5000.0)
        self.assertEqual(costly.fee_rate, 0.001)
        self.assertAlmostEqual(costly.slippage, 0.01)
        self.assertAlmostEqual(costly.buy_price(100.0), 101.0)
        self.assertAlmostEqual(costly.sell_price(100.0), 99.0)
        self.assertAlmostEqual(costly.fee(1000.0), 1.0)
        self.assertAlmostEqual(costly.fee(-1000.0), 1.0)

    def test_assumptions_are_validated(self):
        for kwargs in (
            {"initial_capital": 0},
            {"initial_capital": -5},
            {"initial_capital": float("nan")},
            {"initial_capital": True},
            {"initial_capital": "abc"},
            {"fee_rate": -0.01},
            {"fee_rate": 1.0},
            {"fee_rate": float("inf")},
            {"fee_rate": False},
            {"slippage_bps": -1},
            {"slippage_bps": 10000},
            {"slippage_bps": float("nan")},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    ExecutionAssumptions(**kwargs)

    def test_shared_periods_per_year_matches_the_market_calendar(self):
        self.assertEqual(periods_per_year_for("1d", "equity"), 252)
        self.assertEqual(periods_per_year_for("1d", "crypto"), 365)
        self.assertEqual(periods_per_year_for("1h", "equity"), 252 * 6)
        self.assertEqual(periods_per_year_for("1h", "crypto"), 365 * 24)
        self.assertEqual(periods_per_year_for("1w", "crypto"), 52)
        self.assertEqual(periods_per_year_for("1mo", "crypto"), 12)
        self.assertEqual(periods_per_year_for("1d", "unknown"), 365)
        with self.assertRaises(ValueError):
            periods_per_year_for("2h")

    def test_backtesting_engine_keeps_its_input_error_for_unknown_timeframe(self):
        with self.assertRaises(BacktestInputError):
            simulate(
                candles=bars_from([100, 101], [100, 101]),
                signals=[0, 0],
                initial_capital=Decimal("1000"),
                fee_rate=Decimal("0"),
                slippage_bps=Decimal("0"),
                timeframe="2h",
            )


class VectorizedEngineTests(SimpleTestCase):
    def run_engine(self, opens, closes, signals, **kwargs):
        if isinstance(opens, (int, float)):
            opens = [opens] * len(closes)
        return simulate_positions(opens, closes, signals, **kwargs)

    def test_flat_signals_keep_equity_and_trade_nothing(self):
        result = self.run_engine([100, 110, 120], [100, 110, 120], [0, 0, 0])

        self.assertIsInstance(result, VectorizedResult)
        self.assertEqual(result.final_equity, 1000.0)
        self.assertEqual(list(result.equity), [1000.0, 1000.0, 1000.0])
        self.assertEqual(list(result.returns), [0.0, 0.0, 0.0])
        self.assertEqual(result.metrics["number_of_trades"], 0)
        self.assertEqual(result.metrics["total_return"], 0.0)
        self.assertEqual(result.metrics["max_drawdown"], 0.0)
        self.assertEqual(result.metrics["exposure"], 0.0)
        self.assertEqual(result.metrics["turnover"], 0.0)
        self.assertAlmostEqual(result.metrics["buy_and_hold_return"], 0.2)

    def test_long_signal_buys_next_open_and_sells_at_final_close(self):
        result = self.run_engine([100, 100, 120], [100, 100, 120], [1, 1, 1])

        self.assertAlmostEqual(result.final_equity, 1200.0)
        self.assertEqual(result.metrics["number_of_trades"], 2)
        self.assertAlmostEqual(result.metrics["total_return"], 0.2)
        self.assertAlmostEqual(result.metrics["exposure"], 2 / 3)
        self.assertAlmostEqual(result.metrics["turnover"], 2.2)

    def test_short_signal_profits_when_price_falls(self):
        result = self.run_engine([100, 100, 80], [100, 100, 80], [-1, -1, -1])

        self.assertAlmostEqual(result.final_equity, 1200.0)
        self.assertEqual(result.metrics["number_of_trades"], 2)
        self.assertAlmostEqual(result.metrics["total_return"], 0.2)

    def test_fee_is_charged_on_both_sides(self):
        # Initial 10100, price 100, fee 1%: quantity 100, buy fee 100, sell fee 120.
        result = self.run_engine(
            [100, 100, 120],
            [100, 100, 120],
            [1, 1, 1],
            initial_capital=10100.0,
            fee_rate=0.01,
        )

        self.assertAlmostEqual(result.final_equity, 11880.0)
        self.assertEqual(result.metrics["number_of_trades"], 2)

    def test_slippage_moves_price_against_the_trade(self):
        # Buy at 100 * 1.01 = 101, sell at 120 * 0.99 = 118.8.
        result = self.run_engine(
            [100, 100, 120],
            [100, 100, 120],
            [1, 1, 1],
            initial_capital=10100.0,
            slippage_bps=100.0,
        )

        self.assertAlmostEqual(result.final_equity, 11880.0)

    def test_last_signal_does_not_trade(self):
        result = self.run_engine([100, 100, 100], [100, 100, 100], [0, 0, 1])

        self.assertEqual(result.metrics["number_of_trades"], 0)
        self.assertEqual(result.final_equity, 1000.0)

    def test_signal_change_closes_and_reopens_at_next_open(self):
        # Bar 0 signal 1 -> long at bar 1 open 100. Bar 1 signal 0 -> flat at
        # bar 2 open 110. Profit 100 on 10 units.
        result = self.run_engine([100, 100, 110], [100, 100, 110], [1, 0, 0])

        self.assertEqual(result.metrics["number_of_trades"], 2)
        self.assertAlmostEqual(result.final_equity, 1100.0)

    def test_flip_from_long_to_short_marks_equity_at_each_close(self):
        # Bar 0 signal 1 -> long 10 units at bar 1 open 100 (cash 0).
        # Bar 1 closes at 110 -> equity 1100. Signal -1 at bar 1 close.
        # Bar 2 open 120: equity at open 1200. Flatten the 10 long units and
        # short 10 units at 120 -> cash 2400, quantity -10. Bar 2 closes at
        # 100 -> equity 2400 - 1000 = 1400. The short is bought back at the
        # final close 100, so final equity stays 1400.
        result = self.run_engine(
            [100, 100, 120, 120],
            [100, 110, 100, 100],
            [1, -1, -1, -1],
        )

        self.assertEqual(result.metrics["number_of_trades"], 3)
        self.assertAlmostEqual(result.equity[1], 1100.0)
        self.assertAlmostEqual(result.equity[2], 1400.0)
        self.assertAlmostEqual(result.final_equity, 1400.0)

    def test_open_and_close_prices_are_used_separately(self):
        # Enter long at bar 1 open 100; bar 1 closes at 105; exit at bar 2 open.
        result = self.run_engine(
            [100, 100, 90, 90],
            [100, 105, 90, 90],
            [1, 0, 0, 0],
        )

        self.assertAlmostEqual(result.equity[1], 1050.0)
        self.assertAlmostEqual(result.final_equity, 900.0)
        self.assertEqual(result.metrics["number_of_trades"], 2)

    def test_account_that_reaches_zero_stops_trading(self):
        # Short 10 units at 100; price opens at 300 the next day.
        result = self.run_engine([100, 100, 300, 50], [100, 100, 300, 50], [-1, -1, -1, -1])

        self.assertEqual(result.final_equity, 0.0)
        self.assertEqual(list(result.equity), [1000.0, 1000.0, 0.0, 0.0])
        self.assertEqual(result.metrics["max_drawdown"], 1.0)
        self.assertEqual(result.metrics["number_of_trades"], 2)

    def test_account_wiped_at_close_uses_zero_fee_liquidation(self):
        # Short 10 units at 100 (cash 2000); bar 1 closes at 250 -> equity -500.
        result = self.run_engine(
            [100, 100, 60],
            [100, 250, 60],
            [-1, -1, -1],
            initial_capital=1000.0,
            fee_rate=0.001,
        )

        self.assertEqual(list(result.equity), [1000.0, 0.0, 0.0])
        self.assertEqual(result.metrics["number_of_trades"], 2)

    def test_results_are_deterministic_and_repeatable(self):
        opens = [100, 101, 102, 99, 98, 100, 105]
        closes = [101, 100, 100, 98, 100, 104, 103]
        signals = [1, 1, 0, -1, -1, 1, 0]

        first = self.run_engine(opens, closes, signals, fee_rate=0.001, slippage_bps=5)
        second = self.run_engine(opens, closes, signals, fee_rate=0.001, slippage_bps=5)

        self.assertEqual(first.final_equity, second.final_equity)
        self.assertEqual(first.metrics, second.metrics)
        for left, right in zip(first.equity, second.equity):
            self.assertEqual(left, right)

    def test_undefined_ratios_are_none(self):
        result = self.run_engine([100, 100, 100], [100, 100, 100], [1, 1, 1])

        self.assertIsNone(result.metrics["sharpe_ratio"])
        self.assertIsNone(result.metrics["sortino_ratio"])
        self.assertIsNone(result.metrics["calmar_ratio"])
        self.assertEqual(result.metrics["annualized_return"], 0.0)
        self.assertAlmostEqual(result.metrics["annualized_volatility"], 0.0)

    def test_metrics_are_reported_for_a_varied_series(self):
        result = self.run_engine(
            [100, 100, 105, 110, 100, 95, 90],
            [100, 102, 108, 105, 98, 92, 96],
            [1, 1, 0, -1, -1, 0, 0],
            timeframe="1d",
            market="equity",
        )

        metrics = result.metrics
        self.assertEqual(metrics["periods_per_year"], 252)
        self.assertEqual(metrics["final_equity"], result.final_equity)
        self.assertEqual(metrics["number_of_trades"], 4)
        self.assertGreater(metrics["total_return"], 0.0)
        for key in (
            "annualized_return",
            "annualized_volatility",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "buy_and_hold_return",
            "exposure",
            "turnover",
        ):
            self.assertIn(key, metrics)
        self.assertTrue(0.0 <= metrics["exposure"] <= 1.0)

    def test_inputs_are_validated(self):
        with self.assertRaises(ValueError):
            simulate_positions([100], [100], [0])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100], [0, 0])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0])
        with self.assertRaises(ValueError):
            simulate_positions([100, 0], [100, 101], [0, 0])
        with self.assertRaises(ValueError):
            simulate_positions([100, -1], [100, 101], [0, 0])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, 2])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, 0.5])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, float("nan")])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [[0, 0], [0, 0]])
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, 0], timeframe="2h")
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, 0], fee_rate=1.0)
        with self.assertRaises(ValueError):
            simulate_positions([100, 101], [100, 101], [0, 0], slippage_bps=-1)


class VectorizedEngineEquivalenceTests(SimpleTestCase):
    """The vectorized engine must agree with the Decimal bar-by-bar engine."""

    def assert_matches_engine(self, opens, closes, signals, **kwargs):
        capital = kwargs.get("initial_capital", 1000.0)
        fee_rate = kwargs.get("fee_rate", 0.0)
        slippage_bps = kwargs.get("slippage_bps", 0.0)
        timeframe = kwargs.get("timeframe", "1d")
        market = kwargs.get("market", "crypto")

        vectorized = simulate_positions(opens, closes, signals, **kwargs)
        reference = simulate(
            candles=bars_from(opens, closes),
            signals=signals,
            initial_capital=Decimal(str(capital)),
            fee_rate=Decimal(str(fee_rate)),
            slippage_bps=Decimal(str(slippage_bps)),
            timeframe=timeframe,
            market=market,
        )

        self.assertEqual(
            vectorized.metrics["number_of_trades"], reference.metrics["number_of_trades"]
        )
        self.assertEqual(
            vectorized.metrics["periods_per_year"], reference.metrics["periods_per_year"]
        )
        self.assertAlmostEqual(
            vectorized.final_equity, float(reference.final_equity), places=6
        )
        for (_, expected), actual in zip(reference.equity_curve, vectorized.equity):
            self.assertAlmostEqual(float(expected), float(actual), places=6)
        for key in (
            "total_return",
            "max_drawdown",
            "buy_and_hold_return",
            "exposure",
            "turnover",
        ):
            self.assertAlmostEqual(
                vectorized.metrics[key], reference.metrics[key], places=6
            )
        for key in ("annualized_return", "annualized_volatility", "sharpe_ratio", "sortino_ratio", "calmar_ratio"):
            expected = reference.metrics[key]
            actual = vectorized.metrics[key]
            if expected is None or actual is None:
                self.assertEqual(expected is None, actual is None, key)
            else:
                # Ratios are ratios of float64 equity curves whose tiny
                # rounding differences grow with annualisation, so compare
                # with a relative tolerance.
                scale = max(1.0, abs(expected))
                self.assertLessEqual(abs(actual - expected), 1e-6 * scale, key)

    def test_agrees_on_long_short_and_flat_signals(self):
        opens = [100, 101, 104, 103, 98, 95, 97, 102, 108, 107]
        closes = [101, 103, 102, 99, 96, 97, 101, 106, 105, 110]
        signals = [1, 1, 0, -1, -1, 0, 1, 1, 0, 0]
        self.assert_matches_engine(opens, closes, signals)

    def test_agrees_with_fees_and_slippage(self):
        opens = [100, 100, 112, 108, 90, 84, 88, 95]
        closes = [102, 111, 109, 96, 85, 86, 94, 100]
        signals = [1, 1, 1, -1, -1, 1, 0, 0]
        self.assert_matches_engine(
            opens, closes, signals, initial_capital=2500.0, fee_rate=0.0015, slippage_bps=7.5
        )

    def test_agrees_with_open_equal_to_close(self):
        self.assert_matches_engine(
            [100, 100, 120, 120, 80], [100, 100, 120, 120, 80], [1, 1, -1, 0, 0],
            initial_capital=10100.0, fee_rate=0.01, slippage_bps=100.0,
        )

    def test_agrees_when_account_is_wiped_out(self):
        self.assert_matches_engine(
            [100, 100, 300, 50, 60], [100, 100, 300, 50, 60], [-1, -1, -1, 1, 1],
            fee_rate=0.002, slippage_bps=5.0,
        )

    def test_agrees_on_intraday_equity_annualisation(self):
        self.assert_matches_engine(
            [100, 101, 102, 101, 103, 104], [101, 102, 100, 102, 104, 103],
            [1, 1, -1, -1, 1, 1], timeframe="1h", market="equity", fee_rate=0.0005,
        )

    def test_agrees_with_single_bar_style_change_patterns(self):
        # Choppy signals that flip every bar.
        opens = [100, 105, 99, 110, 102, 97, 108, 101]
        closes = [104, 100, 109, 103, 98, 107, 102, 106]
        signals = [1, -1, 1, -1, 1, -1, 1, -1]
        self.assert_matches_engine(opens, closes, signals, fee_rate=0.001, slippage_bps=3.0)


class ParameterExplorationTests(SimpleTestCase):
    def test_parameter_combinations_follow_a_deterministic_order(self):
        grid = {"window": [5, 10], "threshold": [0.1, 0.2, 0.3]}
        combos = parameter_combinations(grid)

        self.assertEqual(
            combos,
            [
                {"threshold": 0.1, "window": 5},
                {"threshold": 0.1, "window": 10},
                {"threshold": 0.2, "window": 5},
                {"threshold": 0.2, "window": 10},
                {"threshold": 0.3, "window": 5},
                {"threshold": 0.3, "window": 10},
            ],
        )
        self.assertEqual(combos, parameter_combinations(grid))
        self.assertEqual(parameter_combinations({"label": "fast"}), [{"label": "fast"}])

    def test_parameter_combinations_reject_empty_grids(self):
        for grid in ({}, {"a": []}, {"a": 5}, "not a grid", {"a": [1], "b": []}):
            with self.subTest(grid=grid):
                with self.assertRaises(ValueError):
                    parameter_combinations(grid)

    def test_explore_parameters_matches_individual_simulations(self):
        opens = [100, 102, 101, 105, 104, 100]
        closes = [102, 101, 104, 104, 101, 103]
        signal_grid = [
            [1, 1, 1, 0, 0, 0],
            [1, 1, 0, 0, -1, -1],
            [0, 0, 0, 0, 0, 0],
        ]
        parameters = [
            {"window": 2, "fast": True},
            {"window": 3, "fast": True},
            {"window": 4, "fast": False},
        ]

        results = explore_parameters(
            opens,
            closes,
            signal_grid,
            parameters=parameters,
            initial_capital=500.0,
            fee_rate=0.001,
            slippage_bps=2.0,
        )

        self.assertEqual(len(results), 3)
        for row, evaluation in enumerate(results):
            self.assertIsInstance(evaluation, ParameterEvaluation)
            single = simulate_positions(
                opens,
                closes,
                signal_grid[row],
                initial_capital=500.0,
                fee_rate=0.001,
                slippage_bps=2.0,
            )
            self.assertEqual(evaluation.parameters, parameters[row])
            self.assertAlmostEqual(evaluation.final_equity, single.final_equity, places=9)
            self.assertEqual(evaluation.metrics, single.metrics)

        self.assertEqual(
            explore_parameters(
                opens, closes, signal_grid, parameters=parameters,
                initial_capital=500.0, fee_rate=0.001, slippage_bps=2.0,
            ),
            results,
        )

    def test_explore_parameters_rejects_mismatched_inputs(self):
        opens = [100, 102, 101]
        closes = [102, 101, 104]
        with self.assertRaises(ValueError):
            explore_parameters(opens, closes, [1, 1, 1], parameters=[{}])
        with self.assertRaises(ValueError):
            explore_parameters(
                opens, closes, [[1, 1, 1], [0, 0, 0]], parameters=[{}]
            )
        with self.assertRaises(ValueError):
            explore_parameters(opens, closes, [[1, 1, 1]], parameters=["bad"])
        with self.assertRaises(ValueError):
            explore_parameters(opens, closes, [[1, 1, 1]], parameters=[{}], timeframe="2h")
        with self.assertRaises(ValueError):
            explore_parameters(
                opens, closes, [[0, 0, 0]], parameters=[{}], fee_rate=2.0
            )
