from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import create_account, create_strategy_link, _process_link_candle
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class PaperConcurrencyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="concurrency@example.com")
        self.workspace = create_workspace(name="Concurrency Desk", owner=self.user)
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
            name="Concurrency Account",
            initial_cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Concurrency Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1m",
            quantity=Decimal("0.001"),
            created_by=self.user,
        )
        self.candle = Candle.objects.create(
            instrument=self.instrument,
            timeframe="1m",
            timestamp=timezone.now(),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        self.runner = FakeStrategyRunner(signals=[1])

    def test_duplicate_candle_processing_does_not_duplicate_orders(self):
        first = _process_link_candle(self.link, self.candle.timestamp, self.runner)
        self.link.refresh_from_db()
        second = _process_link_candle(self.link, self.candle.timestamp, self.runner)
        self.assertFalse(second)
        self.assertEqual(PaperOrder.objects.filter(account=self.account).count(), 1)