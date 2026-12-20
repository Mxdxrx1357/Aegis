"""Tests for per-link paper performance and matching-backtest comparison."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperStrategyLink
from apps.paper_trading.performance import link_performance, matching_backtest
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    process_new_candles,
)
from apps.strategies.runner import StrategyRunResult
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


def add_candle(instrument, price, hour, timeframe="1h"):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe=timeframe,
        timestamp=START + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class SequenceRunner:
    def __init__(self, signals):
        self.signals = list(signals)

    def run(self, request):
        return StrategyRunResult(signals=[self.signals.pop(0)])


class LinkPerformanceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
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
        add_candle(self.instrument, 100, 0)
        add_candle(self.instrument, 110, 1)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("100"),
        )
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
        )
        add_candle(self.instrument, 120, 2)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=2)],
            runner=SequenceRunner([1]),
        )
        add_candle(self.instrument, 100, 3)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=SequenceRunner([0]),
        )
        add_candle(self.instrument, 110, 4)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=SequenceRunner([0]),
        )
        self.link.refresh_from_db()

    def make_backtest(self, **overrides):
        data = {
            "workspace": self.workspace,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "start": START,
            "end": START + timedelta(hours=4),
            "initial_capital": Decimal("10000"),
            "fee_rate": Decimal("0.001"),
            "slippage_bps": Decimal("100"),
            "parameters": {},
            "status": BacktestRun.Status.COMPLETED,
            "metrics": {
                "total_return": 0.05,
                "max_drawdown": 0.1,
                "number_of_trades": 2,
            },
            "trades": [
                {
                    "timestamp": (START + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
                    "side": "buy",
                    "quantity": "1",
                    "price": "121.2",
                    "fee": "0.1212",
                },
                {
                    "timestamp": (START + timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
                    "side": "sell",
                    "quantity": "1",
                    "price": "99",
                    "fee": "0.099",
                },
            ],
        }
        data.update(overrides)
        return BacktestRun.objects.create(**data)

    def test_paper_metrics_include_fees_slippage_and_drawdown(self):
        result = link_performance(self.link)
        paper = result["paper"]

        self.assertEqual(paper["capital_base"], "120.0000000000")
        self.assertEqual(paper["fees"], "0.2202000000")
        self.assertEqual(paper["slippage_cost"], "2.2000000000")
        self.assertEqual(paper["final_pnl"], "-22.4202000000")
        self.assertEqual(paper["trade_count"], 2)
        self.assertAlmostEqual(paper["total_return"], -22.4202 / 120, places=10)
        self.assertAlmostEqual(
            paper["max_drawdown"], (120 - 97.5798) / 120, places=10
        )
        self.assertEqual(len(paper["equity_curve"]), 3)
        self.assertEqual(paper["equity_curve"][0]["timestamp"], "2025-01-01T02:00:00Z")
        self.assertEqual(paper["equity_curve"][0]["equity"], "118.6788000000")
        self.assertEqual(paper["equity_curve"][-1]["equity"], "97.5798000000")
        self.assertFalse(result["comparison"]["matched"])
        self.assertIsNone(result["backtest"])

    def test_matching_backtest_compares_side_by_side(self):
        run = self.make_backtest()
        result = link_performance(self.link)

        self.assertTrue(result["comparison"]["matched"])
        self.assertEqual(result["comparison"]["backtest_id"], str(run.id))
        self.assertEqual(result["backtest"]["metrics"]["fees"], "0.2202000000")
        self.assertEqual(result["backtest"]["metrics"]["slippage_cost"], "2.2000000000")
        self.assertEqual(result["backtest"]["metrics"]["max_drawdown"], 0.1)
        differences = result["comparison"]["differences"]
        self.assertAlmostEqual(
            differences["total_return"], -22.4202 / 120 - 0.05, places=10
        )
        self.assertAlmostEqual(
            differences["max_drawdown"], (120 - 97.5798) / 120 - 0.1, places=10
        )
        self.assertEqual(differences["fees"], "0.0000000000")
        self.assertEqual(differences["slippage_cost"], "0.0000000000")
        self.assertEqual(differences["trade_count"], 0)

    def test_matching_backtest_requires_same_configuration_and_costs(self):
        self.make_backtest(parameters={"window": 5})
        self.make_backtest(fee_rate=Decimal("0.002"))
        self.make_backtest(slippage_bps=Decimal("50"))
        self.assertIsNone(matching_backtest(self.link))
        self.assertFalse(link_performance(self.link)["comparison"]["matched"])

    def test_overlapping_matching_backtest_is_preferred(self):
        old = self.make_backtest(
            start=START - timedelta(days=2),
            end=START - timedelta(days=1),
        )
        overlap = self.make_backtest()
        self.assertEqual(matching_backtest(self.link).id, overlap.id)
        self.assertNotEqual(matching_backtest(self.link).id, old.id)

    def test_performance_api_permissions_and_404(self):
        self.make_backtest()
        url = reverse(
            "paper_trading:strategy-link-performance",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
                "link_id": self.link.id,
            },
        )
        client = APIClient()
        client.force_authenticate(user=self.viewer)
        response = client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["paper"]["link_id"], str(self.link.id))
        self.assertTrue(response.data["comparison"]["matched"])
        self.assertEqual(
            response.data["comparison"]["metrics"]["max_drawdown"], 0.1
        )

        client.force_authenticate(user=self.outsider)
        self.assertEqual(client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_link_without_fills_has_zero_metrics(self):
        other_instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        add_candle(other_instrument, 50, 0)
        link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=other_instrument,
            timeframe="1h",
            quantity=Decimal("2"),
        )
        result = link_performance(PaperStrategyLink.objects.get(pk=link.pk))
        paper = result["paper"]
        self.assertEqual(paper["trade_count"], 0)
        self.assertEqual(paper["fees"], "0.0000000000")
        self.assertEqual(paper["slippage_cost"], "0.0000000000")
        self.assertEqual(paper["max_drawdown"], 0.0)
        self.assertEqual(paper["total_return"], 0.0)
        self.assertEqual(paper["capital_base"], "100.0000000000")
