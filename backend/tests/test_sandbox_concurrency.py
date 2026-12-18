"""Tests for the per-workspace strategy sandbox concurrency limit."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import (
    BacktestExecutionError,
    execute_backtest,
    execute_backtest_run,
)
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder, PaperStrategyLink
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    process_new_candles,
)
from apps.strategies.models import SandboxSlot
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyConcurrencyError,
    run_strategy_version,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


@override_settings(SANDBOX_MAX_CONCURRENT_RUNS_PER_WORKSPACE=1)
class SandboxConcurrencyServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="return [1]")
        self.client = APIClient()

    def fill_slot(self, workspace=None, expires_at=None):
        return SandboxSlot.objects.create(
            workspace=workspace or self.workspace,
            expires_at=expires_at or timezone.now() + timedelta(minutes=1),
        )

    def test_slot_is_released_after_run_and_blocks_when_full(self):
        fake = FakeStrategyRunner()
        run_strategy_version(version=self.version, prices=[100], runner=fake)
        self.assertEqual(SandboxSlot.objects.count(), 0)

        self.fill_slot()
        with self.assertRaises(StrategyConcurrencyError) as ctx:
            run_strategy_version(version=self.version, prices=[100], runner=fake)

        self.assertIn("Too many sandbox runs", str(ctx.exception))
        self.assertEqual(len(fake.calls), 1)

    def test_expired_slot_is_cleared(self):
        self.fill_slot(expires_at=timezone.now() - timedelta(seconds=1))
        runner = FakeStrategyRunner()

        result = run_strategy_version(
            version=self.version, prices=[100, 101], runner=runner
        )

        self.assertEqual(result.signals, [0, 0])
        self.assertEqual(SandboxSlot.objects.count(), 0)

    def test_other_workspace_is_not_blocked(self):
        other_owner = User.objects.create_user(email="other@example.com")
        other_workspace = create_workspace(name="Other", owner=other_owner)
        other_strategy = create_strategy(workspace=other_workspace, name="Other")
        other_version = add_strategy_version(strategy=other_strategy, code="return [1]")
        self.fill_slot()

        result = run_strategy_version(
            version=other_version, prices=[100], runner=FakeStrategyRunner()
        )

        self.assertEqual(result.signals, [0])

    def test_strategy_run_api_returns_429_when_workspace_is_full(self):
        self.fill_slot()
        self.client.force_authenticate(user=self.owner)
        fake = FakeStrategyRunner()
        url = reverse(
            "strategies:version-run",
            kwargs={
                "workspace_id": self.workspace.id,
                "strategy_id": self.strategy.id,
                "version_id": self.version.id,
            },
        )

        with patch("apps.strategies.views.get_runner", return_value=fake):
            response = self.client.post(url, {"prices": [100]}, format="json")

        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn("Too many sandbox runs", response.data["detail"])
        self.assertEqual(fake.calls, [])

    def test_backtest_worker_stores_failed_run_when_workspace_is_full(self):
        self.fill_slot()
        instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        Candle.objects.bulk_create(
            [
                Candle(
                    instrument=instrument,
                    timeframe="1h",
                    timestamp=start + timedelta(hours=index),
                    open=Decimal("100") + index,
                    high=Decimal("100") + index,
                    low=Decimal("100") + index,
                    close=Decimal("100") + index,
                    volume=Decimal("1"),
                )
                for index in range(3)
            ]
        )
        self.client.force_authenticate(user=self.owner)
        fake = FakeStrategyRunner()
        url = reverse(
            "backtesting:list-create",
            kwargs={"workspace_id": self.workspace.id},
        )
        payload = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(instrument.id),
            "timeframe": "1h",
            "start": "2025-01-01T00:00:00Z",
            "end": "2025-01-01T02:00:00Z",
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }

        with patch("apps.backtesting.views.enqueue_backtest"):
            response = self.client.post(url, payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["status"], "pending")
        run = execute_backtest_run(response.data["id"], runner=fake)
        self.assertEqual(fake.calls, [])
        self.assertEqual(run.status, BacktestRun.Status.FAILED)
        self.assertIn("Too many sandbox runs", run.error_message)

    def test_paper_link_records_concurrency_error_and_places_no_order(self):
        instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        Candle.objects.create(
            instrument=instrument,
            timeframe="1h",
            timestamp=start,
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        account = create_account(workspace=self.workspace, name="Main")
        link = create_strategy_link(
            account=account,
            strategy_version=self.version,
            instrument=instrument,
            timeframe="1h",
            quantity=1,
        )
        Candle.objects.create(
            instrument=instrument,
            timeframe="1h",
            timestamp=start + timedelta(hours=1),
            open=Decimal("101"),
            high=Decimal("101"),
            low=Decimal("101"),
            close=Decimal("101"),
            volume=Decimal("1"),
        )
        self.fill_slot()

        processed = process_new_candles(
            instrument=instrument,
            timeframe="1h",
            timestamps=[start + timedelta(hours=1)],
            runner=FakeStrategyRunner(),
        )

        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertIn("Too many sandbox runs", link.last_error)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_execute_backtest_service_raises_concurrency_error(self):
        owner = self.owner
        instrument = Instrument.objects.create(
            symbol="SOLUSDT",
            name="Solana",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="SOL",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        for index in range(2):
            Candle.objects.create(
                instrument=instrument,
                timeframe="1h",
                timestamp=start + timedelta(hours=index),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("1"),
            )
        self.fill_slot()

        with self.assertRaises(BacktestExecutionError) as ctx:
            execute_backtest(
                workspace=self.workspace,
                strategy_version=self.version,
                instrument=instrument,
                timeframe="1h",
                start=start,
                end=start + timedelta(hours=1),
                runner=FakeStrategyRunner(),
                created_by=owner,
            )
        self.assertTrue(ctx.exception.concurrency)
