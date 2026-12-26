from decimal import Decimal

from django.test import TestCase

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
            timestamp=__import__("django.utils.timezone", fromlist=["now"]).now(),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )

    def test_repeated_catchup_does_not_duplicate_orders(self):
        runner = FakeStrategyRunner(signals=[1])
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "apps.paper_trading.services.get_runner", return_value=runner
        ):
            catch_up_strategy_links(runner=runner)
            first_count = PaperOrder.objects.filter(account=self.account).count()
            catch_up_strategy_links(runner=runner)
            second_count = PaperOrder.objects.filter(account=self.account).count()
        self.assertEqual(first_count, second_count)