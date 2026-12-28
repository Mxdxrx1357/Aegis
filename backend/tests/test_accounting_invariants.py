"""Accounting invariant tests for paper trading.

After any sequence of fills, the account cash plus the market value of its
positions must equal the reported equity. These tests guard the money math
that the rest of the platform depends on.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from django.test import TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import (
    account_snapshot,
    create_account,
    place_order,
    process_pending_orders,
)
from apps.workspaces.services import create_workspace


def make_instrument():
    return Instrument.objects.create(
        symbol="BTCUSDT",
        name="Bitcoin / Tether",
        market=Instrument.Market.CRYPTO,
        exchange="BINANCE",
        base_currency="BTC",
        quote_currency="USDT",
    )


def add_candle(instrument, price, hour=0):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class AccountingInvariantTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="acctinv@example.com")
        self.workspace = create_workspace(name="AcctInv Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def _check_invariant(self):
        self.account.refresh_from_db()
        snap = account_snapshot(self.account)
        lhs = snap["cash"] + snap["positions_value"]
        self.assertEqual(lhs, snap["equity"])

    def test_empty_account_invariant(self):
        self._check_invariant()

    def test_buy_then_sell_invariant(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("2"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account)
        self._check_invariant()

        place_order(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.SELL,
            quantity=Decimal("1"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account)
        self._check_invariant()

    def test_multiple_buys_invariant(self):
        for qty in (Decimal("1"), Decimal("2"), Decimal("0.5")):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side=PaperOrder.Side.BUY,
                quantity=qty,
                created_by=self.user,
            )
            process_pending_orders(account=self.account)
            self._check_invariant()

    def test_round_trip_returns_cash_minus_fees(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("3"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account)
        place_order(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.SELL,
            quantity=Decimal("3"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account)
        self.account.refresh_from_db()
        snap = account_snapshot(self.account)
        # After round trip, position value is zero, so equity == cash.
        self.assertEqual(snap["positions_value"], Decimal("0"))
        self.assertEqual(snap["cash"], snap["equity"])
        self.assertLess(snap["cash"], Decimal("10000"))  # fees reduce cash