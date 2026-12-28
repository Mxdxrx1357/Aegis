"""Hand-checked tests for the event-driven simulation engine (ADR 0054)."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import SimpleTestCase

from apps.analytics.execution import ExecutionAssumptions
from apps.analytics.vectorized import simulate_positions
from apps.backtesting.engine import BacktestInputError, Bar, simulate
from apps.backtesting.event_engine import (
    ENGINE_VERSION,
    OrderStatus,
    RejectionReason,
    replay_fills,
    simulate_events,
)


def utc(day: int) -> datetime:
    return datetime(2025, 1, day, tzinfo=dt_timezone.utc)


def bars(prices, volumes=None):
    """Daily bars where open = high = low = close = price."""
    result = []
    for index, price in enumerate(prices):
        volume = 0 if volumes is None else volumes[index]
        result.append(
            Bar(
                timestamp=utc(1) + timedelta(days=index),
                open=Decimal(str(price)),
                high=Decimal(str(price)),
                low=Decimal(str(price)),
                close=Decimal(str(price)),
                volume=Decimal(str(volume)),
            )
        )
    return result


def bar(timestamp, open_, high, low, close, volume=1000):
    return Bar(
        timestamp=timestamp,
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=Decimal(str(volume)),
    )


def run_events(prices, signals, **kwargs):
    return simulate_events(candles=bars(prices), signals=signals, **kwargs)


def statuses(order_events, order_id=None):
    return [
        event.status
        for event in order_events
        if order_id is None or event.order_id == order_id
    ]


class EventEngineTests(SimpleTestCase):
    def test_flat_signals_keep_cash_and_emit_no_orders(self):
        result = run_events([100, 110, 120], [0, 0, 0])

        self.assertEqual(result.final_equity, Decimal("1000"))
        self.assertEqual(result.fills, [])
        self.assertEqual(result.order_events, [])
        self.assertEqual(
            [snapshot.equity for snapshot in result.portfolio],
            [Decimal("1000")] * 3,
        )
        self.assertEqual(result.metrics["number_of_trades"], 0)
        self.assertEqual(result.metrics["total_return"], 0.0)
        self.assertEqual(result.engine_version, ENGINE_VERSION)

    def test_long_order_walks_the_full_lifecycle(self):
        result = run_events([100, 100, 120], [1, 1, 1], initial_capital=1000)

        self.assertEqual(len(result.fills), 2)
        entry, exit_ = result.fills
        self.assertEqual(entry.order_id, "O000001")
        self.assertEqual((entry.side, entry.quantity, entry.price), ("buy", Decimal("10"), Decimal("100")))
        self.assertEqual(exit_.order_id, "O000002")
        self.assertEqual((exit_.side, exit_.quantity, exit_.price), ("sell", Decimal("10"), Decimal("120")))
        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.FILLED,
            ],
        )
        self.assertEqual(
            statuses(result.order_events, "O000002"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.FILLED,
            ],
        )
        self.assertEqual(result.order_events[-1].reason, "final_liquidation")
        self.assertEqual(result.final_equity, Decimal("1200"))

    def test_portfolio_snapshots_track_cash_position_and_realized_pnl(self):
        result = run_events([100, 100, 120], [1, 1, 1], initial_capital=1000)

        first, second, third = result.portfolio
        self.assertEqual((first.cash, first.position, first.equity, first.realized_pnl), (Decimal("1000"), Decimal("0"), Decimal("1000"), Decimal("0")))
        self.assertEqual((second.cash, second.position, second.equity, second.realized_pnl), (Decimal("0"), Decimal("10"), Decimal("1000"), Decimal("0")))
        self.assertEqual((third.cash, third.position, third.equity, third.realized_pnl), (Decimal("1200"), Decimal("0"), Decimal("1200"), Decimal("200")))
        self.assertEqual([equity for _, equity in result.equity_curve], [Decimal("1000"), Decimal("1000"), Decimal("1200")])

    def test_short_signal_profits_when_price_falls(self):
        result = run_events([100, 100, 80], [-1, -1, -1])

        self.assertEqual([fill.side for fill in result.fills], ["sell", "buy"])
        self.assertEqual(result.fills[0].quantity, Decimal("10"))
        self.assertEqual(result.final_equity, Decimal("1200"))
        self.assertEqual(result.portfolio[-1].realized_pnl, Decimal("200"))

    def test_flip_closes_and_reopens_in_one_order(self):
        result = run_events([100, 100, 120, 120], [1, -1, -1, -1])

        self.assertEqual(len(result.fills), 3)
        self.assertEqual([fill.side for fill in result.fills], ["buy", "sell", "buy"])
        self.assertEqual(result.fills[1].quantity, Decimal("20"))
        self.assertEqual(result.fills[1].price, Decimal("120"))
        # Long 10 @100 closed at 120 (+200); fresh short 10 @120 closed at
        # the final close 120 (0), so the flipped position ends flat at 1200.
        self.assertEqual(result.final_equity, Decimal("1200"))
        # The flip is one order for 20 units; the final closing trade is a
        # separate liquidation order.
        self.assertEqual(result.fills[1].order_id, "O000002")
        self.assertEqual(result.fills[2].order_id, "O000003")
        self.assertEqual(statuses(result.order_events, "O000002"), [
            OrderStatus.CREATED,
            OrderStatus.VALIDATED,
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.FILLED,
        ])
        self.assertEqual(result.order_events[-1].reason, "final_liquidation")

    def test_event_sequence_is_strictly_increasing_without_gaps(self):
        result = run_events([100, 100, 120, 110, 90, 95], [1, 1, -1, -1, 1, 0])

        sequences = sorted(
            [event.sequence for event in result.order_events]
            + [fill.sequence for fill in result.fills]
        )
        self.assertEqual(sequences, list(range(1, len(sequences) + 1)))
        self.assertEqual(
            [fill.sequence for fill in result.fills],
            sorted(fill.sequence for fill in result.fills),
        )

    def test_replay_fills_reproduces_final_cash_and_position(self):
        result = run_events(
            [100, 100, 120, 110, 90, 95],
            [1, 1, -1, -1, 1, 0],
            initial_capital=1000,
            fee_rate=0.001,
            slippage_bps=5,
        )

        cash, position = replay_fills(result.fills, initial_capital=Decimal("1000"))
        self.assertEqual(cash, result.final_equity)
        self.assertEqual(position, Decimal("0"))
        with self.assertRaises(ValueError):
            replay_fills(
                [type(result.fills[0])(
                    sequence=1,
                    timestamp=utc(1),
                    order_id="O1",
                    side="hold",
                    quantity=Decimal("1"),
                    price=Decimal("1"),
                    fee=Decimal("0"),
                )],
                initial_capital=Decimal("1000"),
            )

    def test_partial_fills_keep_the_remainder_working(self):
        volumes = [0, 40, 100, 100, 100]
        result = simulate_events(
            candles=bars([100, 100, 100, 100, 100], volumes),
            signals=[1, 1, 1, 1, 1],
            initial_capital=1000,
            max_participation_rate=0.1,
        )

        self.assertEqual(len(result.fills), 3)
        first, second, closing = result.fills
        self.assertEqual(first.order_id, second.order_id)
        self.assertEqual((first.quantity, second.quantity), (Decimal("4"), Decimal("6")))
        self.assertEqual(closing.order_id, "O000002")
        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
            ],
        )
        partial = [e for e in result.order_events if e.status == OrderStatus.PARTIALLY_FILLED][0]
        self.assertEqual(partial.fill_quantity, Decimal("4"))
        self.assertEqual(partial.filled_quantity, Decimal("4"))
        self.assertEqual(partial.order_quantity, Decimal("10"))
        self.assertEqual(result.final_equity, Decimal("1000"))

    def test_zero_volume_under_participation_cap_rejects_and_retries(self):
        volumes = [0, 0, 100, 100]
        result = simulate_events(
            candles=bars([100, 100, 100, 100], volumes),
            signals=[1, 1, 1, 1],
            max_participation_rate=0.1,
        )

        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.REJECTED,
            ],
        )
        rejected = [e for e in result.order_events if e.status == OrderStatus.REJECTED][0]
        self.assertEqual(rejected.reason, RejectionReason.NO_LIQUIDITY)
        self.assertEqual(result.fills[0].order_id, "O000002")
        self.assertEqual(result.fills[0].quantity, Decimal("10"))
        self.assertEqual(result.final_equity, Decimal("1000"))

    def test_limit_order_rests_until_the_bar_range_crosses_it(self):
        candles = [
            bar(utc(1), 100, 101, 99, 100),
            bar(utc(2), 100, 102, 100, 101),
            bar(utc(3), 101, 102, 98, 100),
            bar(utc(4), 100, 103, 99, 102),
        ]
        result = simulate_events(
            candles=candles,
            signals=[1, 1, 1, 1],
            initial_capital=1000,
            limit_offset_bps=100,
        )

        self.assertEqual(len(result.fills), 2)
        entry, exit_ = result.fills
        self.assertEqual(entry.order_id, "O000001")
        self.assertEqual(entry.price, Decimal("99"))
        self.assertEqual(entry.quantity, Decimal("1000") / Decimal("99"))
        self.assertEqual(entry.timestamp, utc(3))
        self.assertEqual(exit_.price, Decimal("102"))
        expected = Decimal("1000") / Decimal("99") * Decimal("102")
        self.assertEqual(result.final_equity, expected)
        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.FILLED,
            ],
        )
        equity_at_bar2 = result.portfolio[1].equity
        self.assertEqual(equity_at_bar2, Decimal("1000"))

    def test_time_to_live_expires_an_unfilled_limit_order(self):
        candles = [
            bar(utc(1), 100, 101, 99, 100),
            bar(utc(2), 100, 102, 100, 101),
            bar(utc(3), 101, 102, 98, 100),
            bar(utc(4), 100, 103, 99, 102),
        ]
        result = simulate_events(
            candles=candles,
            signals=[1, 1, 1, 1],
            initial_capital=1000,
            limit_offset_bps=100,
            order_time_to_live_bars=1,
        )

        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.EXPIRED,
            ],
        )
        self.assertEqual(result.order_events[4].reason, "time_to_live")
        entry = result.fills[0]
        self.assertEqual(entry.order_id, "O000002")
        self.assertEqual(entry.price, Decimal("101") * Decimal("0.99"))
        self.assertEqual(entry.timestamp, utc(3))

    def test_new_target_cancels_a_working_limit_order(self):
        candles = [
            bar(utc(1), 100, 101, 99, 100),
            bar(utc(2), 100, 102, 100, 101),
            bar(utc(3), 101, 102, 100, 101),
        ]
        result = simulate_events(
            candles=candles,
            signals=[1, 0, 0],
            initial_capital=1000,
            limit_offset_bps=100,
        )

        self.assertEqual(result.fills, [])
        self.assertEqual(result.final_equity, Decimal("1000"))
        self.assertEqual(
            statuses(result.order_events, "O000001"),
            [
                OrderStatus.CREATED,
                OrderStatus.VALIDATED,
                OrderStatus.SUBMITTED,
                OrderStatus.ACKNOWLEDGED,
                OrderStatus.CANCELLED,
            ],
        )
        self.assertEqual(result.order_events[-1].reason, "superseded")

    def test_wiped_out_short_is_liquidated_at_zero_and_halted(self):
        result = run_events([100, 100, 200, 300], [-1, -1, -1, 1])

        self.assertEqual(len(result.fills), 2)
        closing = result.fills[1]
        self.assertEqual((closing.side, closing.quantity, closing.price, closing.fee), ("buy", Decimal("10"), Decimal("200"), Decimal("0")))
        self.assertEqual(result.order_events[-1].reason, "insolvency")
        self.assertEqual(result.order_events[-1].status, OrderStatus.FILLED)
        self.assertEqual(result.final_equity, Decimal("0"))
        self.assertEqual([equity for _, equity in result.equity_curve], [Decimal("1000"), Decimal("1000"), Decimal("0"), Decimal("0")])
        last = result.portfolio[-1]
        self.assertEqual((last.cash, last.position, last.equity), (Decimal("0"), Decimal("0"), Decimal("0")))
        self.assertEqual(result.metrics["max_drawdown"], 1.0)
        self.assertIsNone(result.metrics["annualized_return"])
        self.assertEqual(sum(1 for e in result.order_events if e.timestamp == utc(4)), 0)

    def test_insolvent_open_gap_liquidates_at_close_with_zero_fee(self):
        candles = [
            bar(utc(1), 100, 100, 100, 100),
            bar(utc(2), 100, 110, 100, 110),
            bar(utc(3), 250, 260, 250, 255),
        ]
        result = simulate_events(
            candles=candles, signals=[-1, 0, 0], initial_capital=1000
        )

        entry, closing = result.fills
        self.assertEqual((entry.side, entry.price), ("sell", Decimal("100")))
        self.assertEqual((closing.side, closing.quantity, closing.price, closing.fee), ("buy", Decimal("10"), Decimal("255"), Decimal("0")))
        self.assertEqual(result.order_events[-1].reason, "insolvency")
        self.assertEqual(result.portfolio[1].equity, Decimal("900"))
        self.assertEqual(result.portfolio[2].equity, Decimal("0"))
        self.assertEqual(result.final_equity, Decimal("0"))

    def test_market_impact_moves_price_against_the_fill(self):
        # equity 1000, open 100, size 10 units, impact 100 bps * (10 / 1000) = 0.1%.
        candles = bars([100, 100, 100], volumes=[0, 1000, 1000])
        result = simulate_events(
            candles=candles,
            signals=[1, 1, 1],
            initial_capital=1000,
            market_impact_bps=100,
        )

        entry, exit_ = result.fills
        # 100 bps * (10 / 1000) = 0.0001, i.e. one basis point of impact.
        expected_entry = Decimal("100") * (Decimal("1") + Decimal("0.0001"))
        expected_exit = Decimal("100") * (Decimal("1") - Decimal("0.0001"))
        self.assertEqual(entry.price, expected_entry)
        self.assertEqual(exit_.price, expected_exit)
        self.assertEqual(entry.quantity, Decimal("10"))
        # Size used the unimpacted open, so impact costs 0.10 on each side.
        self.assertEqual(result.final_equity, Decimal("999.8"))

    def test_partial_fill_with_impact_recomputes_on_the_filled_quantity(self):
        # Cap allows 4 units of the 10-unit order; impact uses 4 / 40 * 100 bps.
        candles = bars([100, 100, 100], volumes=[0, 40, 100])
        result = simulate_events(
            candles=candles,
            signals=[1, 1, 1],
            initial_capital=1000,
            max_participation_rate=0.1,
            market_impact_bps=100,
        )

        entry = result.fills[0]
        self.assertEqual(entry.quantity, Decimal("4"))
        # 100 bps * (4 / 40) = 0.001.
        self.assertEqual(entry.price, Decimal("100") * (Decimal("1") + Decimal("0.001")))
        self.assertEqual(result.fills[1].order_id, entry.order_id)
        self.assertEqual(result.fills[1].quantity, Decimal("6"))

    def test_fees_and_slippage_are_charged_on_every_fill(self):
        result = run_events(
            [100, 100, 120], [1, 1, 1], initial_capital=10100, fee_rate=0.01
        )
        self.assertEqual(result.fills[0].quantity, Decimal("100"))
        self.assertEqual(result.fills[0].fee, Decimal("100"))
        self.assertEqual(result.fills[1].fee, Decimal("120"))
        self.assertEqual(result.final_equity, Decimal("11880"))

        slipped = run_events(
            [100, 100, 120], [1, 1, 1], initial_capital=10100, slippage_bps=100
        )
        self.assertEqual(slipped.fills[0].price, Decimal("101"))
        self.assertEqual(slipped.fills[1].price, Decimal("118.8"))
        self.assertEqual(slipped.final_equity, Decimal("11880"))

    def test_identical_inputs_produce_identical_results(self):
        arguments = dict(
            candles=bars(
                [100, 102, 98, 105, 97, 110, 90, 95, 101, 99],
                [10, 500, 250, 0, 100, 400, 300, 200, 500, 100],
            ),
            signals=[1, 1, -1, -1, 0, 1, 1, -1, 0, 1],
            assumptions=ExecutionAssumptions(initial_capital=2500, fee_rate=0.001, slippage_bps=5),
            max_participation_rate=0.2,
            market_impact_bps=25,
            limit_offset_bps=20,
            order_time_to_live_bars=2,
        )
        first = simulate_events(**arguments)
        second = simulate_events(**arguments)

        self.assertEqual(first, second)
        self.assertEqual(first.order_events, second.order_events)
        self.assertEqual(first.fills, second.fills)
        self.assertEqual(first.portfolio, second.portfolio)

    def test_engine_uses_shared_execution_assumptions(self):
        assumptions = ExecutionAssumptions(initial_capital=500, fee_rate=0.001, slippage_bps=10)
        result = simulate_events(
            candles=bars([100, 100, 110]), signals=[1, 1, 1], assumptions=assumptions
        )

        self.assertIs(result.assumptions, assumptions)
        # 500 / (100 * 1.001 * 1.001) units, bought at 100.1 and sold at 110 * 0.999.
        entry, exit_ = result.fills
        self.assertEqual(entry.price, Decimal("100.1"))
        self.assertEqual(exit_.price, Decimal("109.89"))
        quantity = Decimal("500") / (Decimal("100") * Decimal("1.001") * Decimal("1.001"))
        self.assertEqual(entry.quantity, quantity)
        entry_notional = quantity * Decimal("100.1")
        exit_notional = quantity * Decimal("109.89")
        expected = (
            Decimal("500")
            - entry_notional
            - entry_notional * Decimal("0.001")
            + exit_notional
            - exit_notional * Decimal("0.001")
        )
        self.assertEqual(result.final_equity, expected)

    def test_validation_errors_are_reported(self):
        unit = bars([100, 100])
        cases = [
            dict(candles=bars([100]), signals=[0]),
            dict(candles=unit, signals=[0]),
            dict(candles=unit, signals=[0, 2]),
            dict(candles=unit, signals=[0, 0.5]),
            dict(candles=unit, signals=[0, True]),
            dict(candles=unit, signals=[0, 0], initial_capital=0),
            dict(candles=unit, signals=[0, 0], fee_rate=1.0),
            dict(candles=unit, signals=[0, 0], slippage_bps=-1),
            dict(candles=unit, signals=[0, 0], max_participation_rate=0),
            dict(candles=unit, signals=[0, 0], max_participation_rate=1.5),
            dict(candles=unit, signals=[0, 0], market_impact_bps=-1),
            dict(candles=unit, signals=[0, 0], limit_offset_bps=10000),
            dict(candles=unit, signals=[0, 0], order_time_to_live_bars=0),
            dict(candles=unit, signals=[0, 0], order_time_to_live_bars=True),
            dict(
                candles=unit,
                signals=[0, 0],
                assumptions=ExecutionAssumptions(),
                initial_capital=1000,
            ),
            dict(
                candles=bars([100, -5]), signals=[0, 0]
            ),
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(BacktestInputError):
                    simulate_events(**kwargs)

    def test_bars_must_be_consistent(self):
        broken = [
            Bar(utc(1), Decimal("100"), Decimal("90"), Decimal("95"), Decimal("100")),
            Bar(utc(2), Decimal("100"), Decimal("100"), Decimal("100"), Decimal("100")),
        ]
        with self.assertRaises(BacktestInputError):
            simulate_events(candles=broken, signals=[0, 0])
        with self.assertRaises(BacktestInputError):
            simulate_events(
                candles=bars([100, 100], volumes=[-1, 0]), signals=[0, 0]
            )
        with self.assertRaises(BacktestInputError):
            simulate_events(candles=bars([100, 100]), signals=[0, 0], timeframe="bogus")


class EventEngineEquivalenceTests(SimpleTestCase):
    def assert_matches_bar_engine(self, prices, signals, **kwargs):
        candles = bars(prices)
        assumptions = ExecutionAssumptions(
            initial_capital=kwargs.pop("initial_capital", 1000),
            fee_rate=kwargs.pop("fee_rate", 0),
            slippage_bps=kwargs.pop("slippage_bps", 0),
        )
        timeframe = kwargs.pop("timeframe", "1d")
        event = simulate_events(
            candles=candles, signals=signals, assumptions=assumptions, timeframe=timeframe
        )
        reference = simulate(
            candles=candles,
            signals=signals,
            initial_capital=Decimal(str(assumptions.initial_capital)),
            fee_rate=Decimal(str(assumptions.fee_rate)),
            slippage_bps=Decimal(str(assumptions.slippage_bps)),
            timeframe=timeframe,
        )
        self.assertEqual(len(event.fills), len(reference.trades))
        for event_fill, trade in zip(event.fills, reference.trades):
            self.assertEqual(event_fill.side, trade.side)
            self.assertEqual(event_fill.timestamp, trade.timestamp)
            self.assertEqual(event_fill.quantity, trade.quantity)
            self.assertEqual(event_fill.price, trade.price)
            self.assertEqual(event_fill.fee, trade.fee)
        self.assertEqual(event.final_equity, reference.final_equity)
        self.assertEqual(
            [equity for _, equity in event.equity_curve],
            [equity for _, equity in reference.equity_curve],
        )
        vector = simulate_positions(
            [float(price) for price in prices],
            [float(price) for price in prices],
            signals,
            initial_capital=assumptions.initial_capital,
            fee_rate=assumptions.fee_rate,
            slippage_bps=assumptions.slippage_bps,
            timeframe=timeframe,
        )
        for key in (
            "total_return",
            "buy_and_hold_return",
            "max_drawdown",
            "sharpe_ratio",
            "sortino_ratio",
            "calmar_ratio",
            "exposure",
            "turnover",
            "number_of_trades",
        ):
            expected = reference.metrics[key]
            actual = event.metrics[key]
            if actual is None or expected is None:
                self.assertEqual(actual is None, expected is None, key)
            else:
                scale = max(1.0, abs(expected))
                self.assertLessEqual(abs(actual - expected), 1e-9 * scale, key)
            vector_value = vector.metrics[key]
            if actual is not None and vector_value is not None:
                scale = max(1.0, abs(vector_value))
                self.assertLessEqual(abs(actual - vector_value), 1e-6 * scale, key)
        return event, reference

    def test_matches_bar_and_vectorized_engines_when_costs_are_zero(self):
        self.assert_matches_bar_engine([100, 100, 120, 120], [1, 1, 1, 1])

    def test_matches_on_short_and_flip(self):
        self.assert_matches_bar_engine([100, 100, 80, 90, 70], [-1, -1, -1, 1, 1])

    def test_matches_on_flat_signal_series(self):
        self.assert_matches_bar_engine([100, 110, 120], [0, 0, 0])

    def test_matches_with_fees_and_slippage(self):
        self.assert_matches_bar_engine(
            [100, 100, 120, 90, 130], [1, 1, -1, -1, 1], fee_rate=0.001, slippage_bps=25
        )

    def test_matches_on_wiped_out_short(self):
        event, _ = self.assert_matches_bar_engine(
            [100, 100, 300, 50, 60], [-1, -1, -1, 1, 1], fee_rate=0.002, slippage_bps=5
        )
        self.assertEqual(event.final_equity, Decimal("0"))

    def test_matches_across_alternating_signals_and_costs(self):
        prices = [100, 103, 99, 104, 97, 110, 95, 102, 98, 108]
        signals = [1, -1, 0, 1, 1, -1, 0, 1, -1, 1]
        self.assert_matches_bar_engine(
            prices, signals, initial_capital=1234.5, fee_rate=0.0005, slippage_bps=3
        )
