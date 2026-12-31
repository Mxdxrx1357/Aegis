from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.markets import live
from apps.markets.ingestion import CandleRecord
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot, PaperOrder
from apps.strategies.models import Strategy
from apps.workspaces.models import Workspace


class FakeHistoryAdapter:
    """Provider stand-in returning steady bars across the requested window."""

    provider_name = "fake"

    def fetch_candles(self, *, instrument, timeframe, start, end):
        seconds = 3600 if timeframe == "1h" else 86400
        rows = []
        timestamp = start
        while timestamp <= end:
            rows.append(
                CandleRecord(
                    timestamp=timestamp,
                    open=Decimal("100"),
                    high=Decimal("101"),
                    low=Decimal("99"),
                    close=Decimal("100"),
                    volume=Decimal("1"),
                )
            )
            timestamp += timedelta(seconds=seconds)
        return rows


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

    def test_command_seeds_many_instruments_with_chart_history(self):
        call_command("seed_demo", "--synthetic", stdout=StringIO())

        symbols = set(Instrument.objects.values_list("symbol", flat=True))
        self.assertGreaterEqual(len(symbols), 10)
        # Crypto pairs have hourly and daily candles.
        for symbol in ("BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"):
            self.assertGreaterEqual(
                Candle.objects.filter(
                    instrument__symbol=symbol, timeframe="1h"
                ).count(),
                100,
                symbol,
            )
        # US stocks and ETFs are seeded with daily candles only, which is all
        # the equities providers can serve.
        for symbol in ("AAPL", "MSFT", "NVDA", "TSLA", "SPY"):
            self.assertGreaterEqual(
                Candle.objects.filter(
                    instrument__symbol=symbol, timeframe="1d"
                ).count(),
                100,
                symbol,
            )
            self.assertFalse(
                Candle.objects.filter(
                    instrument__symbol=symbol, timeframe="1h"
                ).exists(),
                symbol,
            )

    def test_generated_demo_bars_are_upgraded_to_real_history_when_available(self):
        # Provider offline: every seeded series falls back to generated bars.
        with mock.patch.object(live, "create_adapter", side_effect=RuntimeError("offline")):
            call_command("seed_demo", stdout=StringIO(), stderr=StringIO())
        self.assertTrue(Candle.objects.filter(source="seed").exists())
        self.assertGreaterEqual(
            Candle.objects.filter(
                instrument__symbol="ADAUSDT", timeframe="1h"
            ).count(),
            100,
        )

        # Provider reachable again: the next run replaces generated bars with
        # provider history instead of appending to them.
        with mock.patch.object(live, "create_adapter", return_value=FakeHistoryAdapter()):
            call_command("seed_demo", stdout=StringIO(), stderr=StringIO())

        self.assertFalse(Candle.objects.filter(source="seed").exists())
        for symbol, timeframe in (("ADAUSDT", "1h"), ("AAPL", "1d")):
            stored = Candle.objects.filter(
                instrument__symbol=symbol, timeframe=timeframe
            )
            self.assertGreaterEqual(stored.count(), 100, symbol)
            self.assertEqual(
                set(stored.values_list("source", flat=True)), {"fake"}, symbol
            )

    def test_offline_rerun_keeps_one_generated_window_per_series(self):
        with mock.patch.object(live, "create_adapter", side_effect=RuntimeError("offline")):
            call_command("seed_demo", stdout=StringIO(), stderr=StringIO())
        before = list(
            Candle.objects.filter(instrument__symbol="ADAUSDT", timeframe="1h")
            .order_by("timestamp")
            .values_list("timestamp", "close")
        )

        with mock.patch.object(live, "create_adapter", side_effect=RuntimeError("offline")):
            call_command("seed_demo", stdout=StringIO(), stderr=StringIO())

        after = list(
            Candle.objects.filter(instrument__symbol="ADAUSDT", timeframe="1h")
            .order_by("timestamp")
            .values_list("timestamp", "close")
        )
        self.assertEqual(before, after)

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
