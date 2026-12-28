"""Resource bounds on backtest candle ranges and the simulation engine."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.engine import (
    MAX_BACKTEST_CANDLES,
    BacktestInputError,
    Bar,
    simulate,
)
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import create_backtest_run, execute_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
ONE_HOUR = timedelta(hours=1)
ONE_MINUTE = timedelta(minutes=1)
LIMIT_MESSAGE = (
    f"The range has {MAX_BACKTEST_CANDLES + 1} candles. "
    f"Limit it to {MAX_BACKTEST_CANDLES} candles."
)
SIGNAL_LIMIT_MESSAGE = (
    f"The signal range has {MAX_BACKTEST_CANDLES + 1} candles. "
    f"Limit it to {MAX_BACKTEST_CANDLES} candles."
)


def iso(value):
    return value.isoformat().replace("+00:00", "Z")


def bulk_candles(instrument, count, *, timeframe="1h", start=START, step=ONE_HOUR):
    value = Decimal("100")
    Candle.objects.bulk_create(
        [
            Candle(
                instrument=instrument,
                timeframe=timeframe,
                timestamp=start + step * index,
                open=value,
                high=value,
                low=value,
                close=value,
                volume=Decimal("1"),
            )
            for index in range(count)
        ],
        batch_size=1000,
    )


class BacktestCandleLimitTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(
            strategy=self.strategy, code="return [0]"
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.client = APIClient()

    def make_run(self, **overrides):
        options = {
            "workspace": self.workspace,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "start": START,
            "end": START + ONE_HOUR,
            "created_by": self.user,
        }
        options.update(overrides)
        return create_backtest_run(**options)

    def payload(self, **overrides):
        data = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "start": iso(START),
            "end": iso(START + ONE_HOUR * MAX_BACKTEST_CANDLES),
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }
        data.update(overrides)
        return data

    def list_url(self):
        return reverse(
            "backtesting:list-create", kwargs={"workspace_id": self.workspace.id}
        )


class BacktestRangeLimitTests(BacktestCandleLimitTestCase):
    def test_range_over_limit_is_rejected(self):
        bulk_candles(self.instrument, MAX_BACKTEST_CANDLES + 1)
        with self.assertRaises(ValidationError) as caught:
            self.make_run(end=START + ONE_HOUR * MAX_BACKTEST_CANDLES)
        self.assertEqual(caught.exception.message_dict["candles"], [LIMIT_MESSAGE])
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_api_rejects_range_over_limit(self):
        bulk_candles(self.instrument, MAX_BACKTEST_CANDLES + 1)
        self.client.force_authenticate(user=self.user)
        with patch("apps.backtesting.views.enqueue_backtest") as enqueue:
            response = self.client.post(
                self.list_url(), self.payload(), format="json"
            )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["candles"], [LIMIT_MESSAGE])
        enqueue.assert_not_called()
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_range_at_limit_is_accepted_and_runs(self):
        bulk_candles(self.instrument, MAX_BACKTEST_CANDLES)
        run = self.make_run(end=START + ONE_HOUR * (MAX_BACKTEST_CANDLES - 1))
        fake = FakeStrategyRunner()

        result = execute_backtest_run(run.id, runner=fake)

        self.assertEqual(result.status, BacktestRun.Status.COMPLETED)
        self.assertEqual(len(fake.calls), 1)
        run.refresh_from_db()
        self.assertEqual(len(run.candle_snapshot), MAX_BACKTEST_CANDLES)
        self.assertEqual(run.error_message, "")

    def test_worker_fails_run_when_range_grows_over_limit(self):
        # The request is valid with two candles in range.
        bulk_candles(self.instrument, 2, timeframe="1m", step=ONE_MINUTE)
        run = self.make_run(
            timeframe="1m", end=START + ONE_MINUTE * MAX_BACKTEST_CANDLES
        )
        # More candles arrive in the range before the worker picks up the run.
        bulk_candles(
            self.instrument,
            MAX_BACKTEST_CANDLES - 1,
            timeframe="1m",
            start=START + ONE_MINUTE * 2,
            step=ONE_MINUTE,
        )
        fake = FakeStrategyRunner()

        result = execute_backtest_run(run.id, runner=fake)

        result.refresh_from_db()
        self.assertEqual(result.status, BacktestRun.Status.FAILED)
        self.assertEqual(result.error_message, LIMIT_MESSAGE)
        self.assertEqual(fake.calls, [])


class SignalTimeframeLimitTests(BacktestCandleLimitTestCase):
    def test_signal_range_over_limit_is_rejected(self):
        bulk_candles(self.instrument, 2, timeframe="1d", step=timedelta(days=1))
        bulk_candles(
            self.instrument, MAX_BACKTEST_CANDLES + 1, timeframe="1m", step=ONE_MINUTE
        )
        with self.assertRaises(ValidationError) as caught:
            self.make_run(
                timeframe="1d",
                signal_timeframe="1m",
                end=START + ONE_MINUTE * MAX_BACKTEST_CANDLES,
            )
        self.assertEqual(
            caught.exception.message_dict["signal_timeframe"], [SIGNAL_LIMIT_MESSAGE]
        )
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_worker_fails_run_when_signal_range_grows_over_limit(self):
        bulk_candles(self.instrument, 2, timeframe="1d", step=timedelta(days=1))
        bulk_candles(self.instrument, 2, timeframe="1m", step=ONE_MINUTE)
        run = self.make_run(
            timeframe="1d",
            signal_timeframe="1m",
            end=START + ONE_MINUTE * MAX_BACKTEST_CANDLES,
        )
        bulk_candles(
            self.instrument,
            MAX_BACKTEST_CANDLES - 1,
            timeframe="1m",
            start=START + ONE_MINUTE * 2,
            step=ONE_MINUTE,
        )
        fake = FakeStrategyRunner()

        result = execute_backtest_run(run.id, runner=fake)

        result.refresh_from_db()
        self.assertEqual(result.status, BacktestRun.Status.FAILED)
        self.assertEqual(result.error_message, SIGNAL_LIMIT_MESSAGE)
        self.assertEqual(fake.calls, [])


class BacktestEngineCandleLimitTests(SimpleTestCase):
    def make_bars(self, count):
        return [
            Bar(
                timestamp=START + ONE_HOUR * index,
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
            )
            for index in range(count)
        ]

    def test_engine_refuses_more_than_maximum_candles(self):
        count = MAX_BACKTEST_CANDLES + 1
        with self.assertRaisesRegex(
            BacktestInputError,
            f"A backtest supports at most {MAX_BACKTEST_CANDLES} candles.",
        ):
            simulate(
                candles=self.make_bars(count),
                signals=[0] * count,
                initial_capital=Decimal("1000"),
                fee_rate=Decimal("0"),
                slippage_bps=Decimal("0"),
                timeframe="1h",
            )

    def test_engine_accepts_exactly_maximum_candles(self):
        count = MAX_BACKTEST_CANDLES
        result = simulate(
            candles=self.make_bars(count),
            signals=[0] * count,
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            timeframe="1h",
        )
        self.assertEqual(result.final_equity, Decimal("1000"))
        self.assertEqual(len(result.equity_curve), count)
        self.assertEqual(result.trades, [])
