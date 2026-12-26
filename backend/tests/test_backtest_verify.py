from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import execute_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import add_member, create_workspace


class BacktestVerifyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.owner,
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        rows = []
        for index, price in enumerate([100, 101, 102, 103]):
            value = Decimal(str(price))
            rows.append(
                Candle(
                    instrument=self.instrument,
                    timeframe="1h",
                    timestamp=start + timedelta(hours=index),
                    open=value,
                    high=value,
                    low=value,
                    close=value,
                    volume=Decimal("1"),
                )
            )
        Candle.objects.bulk_create(rows)
        self.client = APIClient()

    def _create_run(self, fake):
        self.client.force_authenticate(user=self.owner)
        payload = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "start": "2025-01-01T00:00:00Z",
            "end": "2025-01-01T23:00:00Z",
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }
        with patch("apps.backtesting.views.enqueue_backtest") as enqueue:
            enqueue.side_effect = lambda run: execute_backtest_run(run.id, runner=fake)
            response = self.client.post(
                f"/api/v1/workspaces/{self.workspace.id}/backtests/",
                payload,
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        return BacktestRun.objects.get(pk=response.json()["id"])

    def _verify_url(self, run):
        return f"/api/v1/workspaces/{self.workspace.id}/backtests/{run.id}/verify/"

    def test_run_stores_engine_version_and_data_hash(self):
        run = self._create_run(FakeStrategyRunner(signals=[1, 1, 1, 1]))
        self.assertTrue(run.engine_version)
        self.assertEqual(len(run.data_hash), 64)
        self.assertEqual(run.metrics, BacktestRun.objects.get(pk=run.pk).metrics)

    def test_verify_same_inputs_matches(self):
        run = self._create_run(FakeStrategyRunner(signals=[1, 1, 1, 1]))
        self.client.force_authenticate(user=self.owner)
        with patch(
            "apps.backtesting.tasks.get_runner",
            return_value=FakeStrategyRunner(signals=[1, 1, 1, 1]),
        ):
            response = self.client.post(self._verify_url(run))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertTrue(data["matched"])
        self.assertEqual(data["changed_fields"], [])
        self.assertFalse(data["data_changed"])
        self.assertFalse(data["engine_changed"])
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="backtest.verified"
            ).exists()
        )

    def test_verify_detects_changed_data_and_results(self):
        run = self._create_run(FakeStrategyRunner(signals=[1, 1, 1, 1]))
        last = Candle.objects.filter(instrument=self.instrument).order_by("-timestamp").first()
        last.close = Decimal("120")
        last.high = Decimal("120")
        last.save()
        self.client.force_authenticate(user=self.owner)
        with patch(
            "apps.backtesting.tasks.get_runner",
            return_value=FakeStrategyRunner(signals=[1, 1, 1, 1]),
        ):
            response = self.client.post(self._verify_url(run))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()
        self.assertFalse(data["matched"])
        self.assertTrue(data["data_changed"])
        self.assertIn("equity_curve", data["changed_fields"])

    def test_viewer_cannot_verify(self):
        run = self._create_run(FakeStrategyRunner(signals=[1, 1, 1, 1]))
        self.client.force_authenticate(user=self.viewer)
        response = self.client.post(self._verify_url(run))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
