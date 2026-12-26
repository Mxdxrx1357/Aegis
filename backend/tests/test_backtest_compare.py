from datetime import datetime, timezone as dt_timezone
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.markets.models import Instrument
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace


class BacktestCompareTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.version = self.make_version(self.workspace, self.owner, "Momentum")
        self.run_a = self.make_run(return_pct=0.1)
        self.run_b = self.make_run(return_pct=0.2)
        self.client = APIClient()
        self.client.force_authenticate(user=self.viewer)
        self.url = reverse(
            "backtesting:compare", kwargs={"workspace_id": self.workspace.id}
        )

    def make_version(self, workspace, owner, name):
        strategy = create_strategy(workspace=workspace, name=name, created_by=owner)
        return add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [0] * len(prices)\n",
            parameters={},
            created_by=owner,
        )

    def make_run(self, return_pct):
        return BacktestRun.objects.create(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 2, tzinfo=dt_timezone.utc),
            status=BacktestRun.Status.COMPLETED,
            metrics={"total_return": return_pct, "sharpe": 1.2},
            equity_curve=[{"timestamp": "2025-01-01T00:00:00Z", "equity": "10000"}],
            trades=[],
        )

    def test_compare_returns_runs_in_requested_order(self):
        response = self.client.get(f"{self.url}?ids={self.run_b.id},{self.run_a.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        runs = response.json()["runs"]
        self.assertEqual(
            [row["id"] for row in runs], [str(self.run_b.id), str(self.run_a.id)]
        )
        self.assertEqual(runs[0]["metrics"]["total_return"], 0.2)
        self.assertEqual(len(runs[0]["equity_curve"]), 1)

    def test_compare_rejects_bad_id_counts(self):
        one = self.client.get(f"{self.url}?ids={self.run_a.id}")
        self.assertEqual(one.status_code, status.HTTP_400_BAD_REQUEST)
        dup = self.client.get(f"{self.url}?ids={self.run_a.id},{self.run_a.id}")
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)
        many = ",".join(str(uuid4()) for _ in range(6))
        six = self.client.get(f"{self.url}?ids={many}")
        self.assertEqual(six.status_code, status.HTTP_400_BAD_REQUEST)

    def test_compare_rejects_unknown_or_other_workspace_run(self):
        missing = self.client.get(f"{self.url}?ids={self.run_a.id},{uuid4()}")
        self.assertEqual(missing.status_code, status.HTTP_404_NOT_FOUND)
        other_owner = User.objects.create_user(email="other@example.com")
        other = create_workspace(name="Other", owner=other_owner)
        other_run = BacktestRun.objects.create(
            workspace=other,
            strategy_version=self.make_version(other, other_owner, "Other Strategy"),
            instrument=self.instrument,
            timeframe="1h",
            start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 2, tzinfo=dt_timezone.utc),
        )
        cross = self.client.get(f"{self.url}?ids={self.run_a.id},{other_run.id}")
        self.assertEqual(cross.status_code, status.HTTP_404_NOT_FOUND)
