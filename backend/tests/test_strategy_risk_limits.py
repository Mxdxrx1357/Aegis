from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.brokers.models import BrokerConnection, BrokerStrategyLink
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperStrategyLink
from apps.paper_trading.services import place_order, create_strategy_link
from apps.strategies.services import create_strategy, add_strategy_version
from apps.workspaces.services import create_workspace, add_member
from apps.workspaces.models import Membership


def make_user(email):
    return User.objects.create_user(email=email, password="pass")


class PerStrategyRiskLimitsTests(TestCase):
    def setUp(self):
        self.user = make_user("risk@example.com")
        self.workspace = create_workspace(name="W", owner=self.user)
        self.strategy = create_strategy(workspace=self.workspace, name="S", created_by=self.user)
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters): return [1]",
            parameters={},
            created_by=self.user,
        )
        self.instrument = Instrument.objects.create(symbol="TEST", name="Test", market="CRYPTO", exchange="X")
        Candle.objects.create(
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            timestamp="2024-01-01T00:00:00Z",
            open=Decimal("10"),
            high=Decimal("10"),
            low=Decimal("10"),
            close=Decimal("10"),
            volume=Decimal("100"),
        )
        self.account = PaperAccount.objects.create(
            workspace=self.workspace, name="A", initial_cash=Decimal("1000"), cash=Decimal("1000")
        )

    def test_paper_link_max_order_value_blocks_large_order(self):
        link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            quantity=Decimal("1"),
            max_order_value=Decimal("5"),
            created_by=self.user,
        )
        with self.assertRaises(Exception):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                source_link=link,
            )

    def test_broker_link_stores_risk_limits(self):
        conn = BrokerConnection.objects.create(
            workspace=self.workspace, name="B", provider=BrokerConnection.PROVIDER_SIMULATED, mode="paper"
        )
        link = BrokerStrategyLink.objects.create(
            connection=conn,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe=Candle.Timeframe.H1,
            quantity=Decimal("1"),
            max_order_value=Decimal("5"),
            max_position_value=Decimal("50"),
        )
        self.assertEqual(link.max_order_value, Decimal("5"))
        self.assertEqual(link.max_position_value, Decimal("50"))

    def test_shared_helper_fails_closed_without_price(self):
        from apps.strategies.link_risk import check_strategy_link_risk_limits

        with self.assertRaises(ValidationError):
            check_strategy_link_risk_limits(
                max_order_value=Decimal("5"),
                max_position_value=None,
                quantity=Decimal("1"),
                side="buy",
                price=None,
                current_quantity=Decimal("0"),
            )

    def test_shared_helper_allows_no_price_without_limits(self):
        from apps.strategies.link_risk import check_strategy_link_risk_limits

        check_strategy_link_risk_limits(
            max_order_value=None,
            max_position_value=None,
            quantity=Decimal("1"),
            side="buy",
            price=None,
            current_quantity=Decimal("0"),
        )
