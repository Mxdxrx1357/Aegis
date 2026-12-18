"""Tests for the backtest Celery task and queue helper."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import (
    QUEUE_FAILURE_MESSAGE,
    create_backtest_run,
    execute_backtest_run,
)
from apps.backtesting.tasks import (
    BacktestQueueError,
    enqueue_backtest,
    run_backtest_task,
)
from apps.markets.models import Candle, Instrument
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog
from apps.workspaces.services import create_workspace


class BacktestTaskTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="return [1]")
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        self.start = start
        self.end = start + timedelta(hours=3)
        Candle.objects.bulk_create(
            [
                Candle(
                    instrument=self.instrument,
                    timeframe="1h",
                    timestamp=start + timedelta(hours=index),
                    open=Decimal("100"),
                    high=Decimal("100"),
                    low=Decimal("100"),
                    close=Decimal("100"),
                    volume=Decimal("1"),
                )
                for index in range(4)
            ]
        )

    def make_run(self, **overrides):
        options = {
            "workspace": self.workspace,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "start": self.start,
            "end": self.end,
            "created_by": self.user,
        }
        options.update(overrides)
        return create_backtest_run(**options)

    def test_task_runs_pending_backtest_with_runner(self):
        run = self.make_run()
        fake = FakeStrategyRunner()

        with patch("apps.backtesting.tasks.get_runner", return_value=fake):
            result = run_backtest_task(str(run.id))

        self.assertEqual(result, "completed")
        run.refresh_from_db()
        self.assertEqual(run.status, BacktestRun.Status.COMPLETED)
        self.assertEqual(len(fake.calls), 1)

    def test_task_returns_missing_for_unknown_run(self):
        self.assertEqual(run_backtest_task("00000000-0000-0000-0000-000000000000"), "missing")

    def test_completed_run_is_not_executed_twice(self):
        run = self.make_run()
        fake = FakeStrategyRunner()

        execute_backtest_run(run.id, runner=fake)
        execute_backtest_run(run.id, runner=fake)

        self.assertEqual(len(fake.calls), 1)

    def test_enqueue_sends_run_id_to_celery(self):
        run = self.make_run()

        with patch("apps.backtesting.tasks.run_backtest_task.delay") as delay:
            enqueue_backtest(run)

        delay.assert_called_once_with(str(run.id))

    def test_enqueue_failure_stores_failed_run_and_raises(self):
        run = self.make_run()

        with patch(
            "apps.backtesting.tasks.run_backtest_task.delay",
            side_effect=RuntimeError("broker down"),
        ):
            with self.assertRaises(BacktestQueueError):
                enqueue_backtest(run)

        run.refresh_from_db()
        self.assertEqual(run.status, BacktestRun.Status.FAILED)
        self.assertEqual(run.error_message, QUEUE_FAILURE_MESSAGE)
        self.assertTrue(
            AuditLog.objects.filter(workspace=self.workspace, action="backtest.failed").exists()
        )
