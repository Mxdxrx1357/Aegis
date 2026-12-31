from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot, PaperOrder
from apps.strategies.models import Strategy
from apps.workspaces.models import Workspace


class SeedDemoCommandTests(TestCase):
    def test_command_creates_demo_data(self):
        out = StringIO()
        call_command("seed_demo", "--synthetic", stdout=out)

        user = User.objects.get(email="demo@aegis.test")
        self.assertTrue(user.check_password("Vault-9-River-2026!"))
        workspace = Workspace.objects.get(name="Demo Desk")
        self.assertEqual(workspace.memberships.get(user=user).role, "owner")
        self.assertTrue(Instrument.objects.filter(symbol="BTCUSDT").exists())
        self.assertGreaterEqual(
            Candle.objects.filter(
                instrument__symbol="BTCUSDT", timeframe="1h"
            ).count(),
            200,
        )
        strategy = Strategy.objects.get(workspace=workspace, name="Momentum")
        self.assertEqual(strategy.versions.count(), 1)
        account = PaperAccount.objects.get(workspace=workspace, name="Paper Desk")
        self.assertEqual(account.orders.count(), 2)
        self.assertEqual(
            PaperOrder.objects.filter(account=account, status="filled").count(), 1
        )
        self.assertEqual(account.strategy_links.count(), 1)
        self.assertEqual(
            PaperEquitySnapshot.objects.filter(account=account).count(), 3
        )
        run = BacktestRun.objects.get(workspace=workspace, status="completed")
        self.assertEqual(run.strategy_version, strategy.versions.get())
        self.assertGreater(len(run.equity_curve), 2)
        self.assertIn("buy_and_hold_return", run.metrics)
        self.assertIn("Demo data is ready.", out.getvalue())

    def test_command_is_idempotent(self):
        call_command("seed_demo", "--synthetic", stdout=StringIO())
        workspace = Workspace.objects.get(name="Demo Desk")
        counts = (
            User.objects.count(),
            Workspace.objects.count(),
            Instrument.objects.count(),
            Candle.objects.count(),
            Strategy.objects.count(),
            PaperAccount.objects.count(),
            PaperOrder.objects.count(),
        )
        call_command("seed_demo", "--synthetic", stdout=StringIO())
        self.assertEqual(
            counts,
            (
                User.objects.count(),
                Workspace.objects.count(),
                Instrument.objects.count(),
                Candle.objects.count(),
                Strategy.objects.count(),
                PaperAccount.objects.count(),
                PaperOrder.objects.count(),
            ),
        )
        self.assertEqual(workspace.memberships.count(), 1)
