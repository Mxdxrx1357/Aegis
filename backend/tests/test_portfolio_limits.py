"""Tests for workspace portfolio risk and allocation limits."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    place_order,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import (
    add_member,
    create_workspace,
    update_portfolio_limits,
)

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


def add_candle(instrument, price, hour=0):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=START + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class PortfolioLimitTestCase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.other_instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ether / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        add_candle(self.instrument, 100, 0)
        add_candle(self.other_instrument, 50, 0)
        self.account_a = create_account(
            workspace=self.workspace,
            name="Account A",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0"),
        )
        self.account_b = create_account(
            workspace=self.workspace,
            name="Account B",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0"),
        )
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="x = 1\n")
        self.client = APIClient()

    def buy(self, account, quantity, instrument=None):
        return place_order(
            account=account,
            instrument=instrument or self.instrument,
            side="buy",
            quantity=Decimal(str(quantity)),
        )

    def sell(self, account, quantity, instrument=None):
        return place_order(
            account=account,
            instrument=instrument or self.instrument,
            side="sell",
            quantity=Decimal(str(quantity)),
        )

    def assert_blocked(self, key, action):
        with self.assertRaises(ValidationError) as ctx:
            action()
        self.assertIn(key, ctx.exception.message_dict)


class PortfolioExposureLimitTests(PortfolioLimitTestCase):
    def test_gross_exposure_limit_spans_accounts_and_allows_risk_reduction(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_gross_exposure": Decimal("1000")},
        )
        self.buy(self.account_a, 8)
        self.assert_blocked("portfolio_gross", lambda: self.buy(self.account_b, 3))
        self.buy(self.account_b, 2)
        # Reducing either account position always passes.
        self.sell(self.account_a, 8)
        self.assertEqual(self.account_a.orders.filter(status="filled").count(), 2)

    def test_net_exposure_limit_spans_accounts(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_net_exposure": Decimal("300")},
        )
        self.buy(self.account_a, 2)
        self.assert_blocked("portfolio_net", lambda: self.buy(self.account_b, 2))
        # A short order from account B reduces net exposure and passes.
        self.sell(self.account_b, 1)
        snapshot_orders = self.account_b.orders.filter(status="filled")
        self.assertEqual(snapshot_orders.count(), 1)

    def test_instrument_exposure_limit_spans_accounts(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_instrument_exposure": Decimal("1000")},
        )
        self.buy(self.account_a, 6)
        self.assert_blocked("portfolio_instrument", lambda: self.buy(self.account_b, 5))
        self.buy(self.account_b, 4)
        # Other instruments are not affected by the BTC instrument limit.
        self.buy(self.account_a, 1, instrument=self.other_instrument)

    def test_account_allocation_limit_applies_per_account(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_account_exposure": Decimal("500")},
        )
        self.buy(self.account_a, 5)
        self.assert_blocked("portfolio_account", lambda: self.buy(self.account_a, 1))
        self.buy(self.account_b, 5)
        self.sell(self.account_a, 1)

    def test_link_allocation_limit_applies_only_to_link_orders(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_link_exposure": Decimal("500")},
        )
        link = create_strategy_link(
            account=self.account_a,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("6"),
        )
        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account_a,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("6"),
                source_link=link,
                source_candle_at=START,
            )
        self.assertIn("portfolio_link", ctx.exception.message_dict)
        # A manual order is not limited by the link allocation.
        self.buy(self.account_a, 1)
        # A smaller link order fits under the link limit.
        place_order(
            account=self.account_a,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("4"),
            source_link=link,
            source_candle_at=START + timedelta(hours=1),
        )

    def test_workspace_daily_loss_limit_blocks_new_risk_but_allows_sell(self):
        update_portfolio_limits(
            workspace=self.workspace,
            limits={"max_daily_loss": Decimal("50")},
        )
        self.buy(self.account_a, 5)
        add_candle(self.instrument, 80, hour=1)
        self.assert_blocked(
            "portfolio_daily_loss", lambda: self.buy(self.account_a, 1)
        )
        self.sell(self.account_a, 2)

    def test_invalid_limits_are_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            update_portfolio_limits(
                workspace=self.workspace, limits={"max_gross_exposure": Decimal("0")}
            )
        self.assertIn("max_gross_exposure", ctx.exception.message_dict)
        with self.assertRaises(ValidationError):
            update_portfolio_limits(workspace=self.workspace, limits={})


class PortfolioApiTests(PortfolioLimitTestCase):
    def url(self, workspace=None):
        return reverse(
            "paper_trading:portfolio",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def test_portfolio_api_read_update_permissions_and_validation(self):
        self.buy(self.account_a, 4)
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["exposure"]["gross"], "400.0000000000")
        self.assertIsNone(response.data["limits"]["max_gross_exposure"])

        denied = self.client.patch(
            self.url(), {"max_gross_exposure": "1000"}, format="json"
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.member)
        updated = self.client.patch(
            self.url(),
            {
                "max_gross_exposure": "1000",
                "max_account_exposure": "600",
                "max_daily_loss": None,
            },
            format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data["limits"]["max_gross_exposure"], "1000.0000000000")
        self.assertEqual(updated.data["limits"]["max_account_exposure"], "600.0000000000")
        self.assertIsNone(updated.data["limits"]["max_daily_loss"])
        self.assertEqual(
            updated.data["exposure"]["accounts"][0]["account_id"],
            str(self.account_a.id),
        )
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="workspace.portfolio_limits_updated"
            ).exists()
        )
        bad = self.client.patch(
            self.url(), {"max_gross_exposure": "0"}, format="json"
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("max_gross_exposure", bad.data)
        empty = self.client.patch(self.url(), {}, format="json")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_member_gets_404(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertEqual(self.client.get(self.url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(
                self.url(), {"max_gross_exposure": "1000"}, format="json"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
