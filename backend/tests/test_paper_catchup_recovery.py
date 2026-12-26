from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import create_account, create_strategy_link, catch_up_strategy_links
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class PaperCatchupRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="recovery@example.com")
        self.workspace = create_workspace(name="Recovery Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Recovery Account",
            initial_cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Recovery Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1m",
            quantity=Decimal("0.001"),
            created_by=self.user,
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1m",
            timestamp=timezone.now(),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )

    def test_full_lifecycle_and_recovery(self):
        runner = FakeStrategyRunner(signals=[1])
        with patch("apps.paper_trading.services.get_runner", return_value=runner):
            catch_up_strategy_links(runner=runner)
            self.link.refresh_from_db()
            self.assertEqual(self.link.last_signal, 1)
            self.assertIsNotNone(self.link.last_candle_at)
            order = PaperOrder.objects.get(account=self.account)
            self.assertEqual(order.status, PaperOrder.Status.FILLED)
            first_count = PaperOrder.objects.filter(account=self.account).count()
            # Repeat: no duplicate order, state unchanged.
            catch_up_strategy_links(runner=runner)
            self.link.refresh_from_db()
            self.assertEqual(self.link.last_signal, 1)
            self.assertEqual(
                PaperOrder.objects.filter(account=self.account).count(), first_count
            )