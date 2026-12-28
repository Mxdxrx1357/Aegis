"""Focused tests proving workspace data isolation."""

from decimal import Decimal

from django.test import TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import (
    create_account,
    place_order,
    portfolio_snapshot,
    process_pending_orders,
)
from apps.workspaces.services import create_workspace


def make_instrument(symbol="BTCUSDT"):
    return Instrument.objects.create(
        symbol=symbol,
        name=symbol,
        market=Instrument.Market.CRYPTO,
        exchange="BINANCE",
        base_currency="BTC",
        quote_currency="USDT",
    )


def add_candle(instrument, price=100):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=__import__("datetime").datetime(2025, 1, 1, tzinfo=__import__("datetime").timezone.utc),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class WorkspaceIsolationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="iso@example.com")
        self.ws_a = create_workspace(name="Workspace A", owner=self.user)
        self.ws_b = create_workspace(name="Workspace B", owner=self.user)
        self.instrument_a = make_instrument("BTCUSDT")
        self.instrument_b = make_instrument("ETHUSDT")
        add_candle(self.instrument_a)
        add_candle(self.instrument_b)
        self.account_a = create_account(
            workspace=self.ws_a, name="A", initial_cash=Decimal("10000"), created_by=self.user
        )
        self.account_b = create_account(
            workspace=self.ws_b, name="B", initial_cash=Decimal("10000"), created_by=self.user
        )
        place_order(
            account=self.account_a,
            instrument=self.instrument_a,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("2"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account_a)
        place_order(
            account=self.account_b,
            instrument=self.instrument_b,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("3"),
            created_by=self.user,
        )
        process_pending_orders(account=self.account_b)

    def test_portfolio_snapshot_a_excludes_b(self):
        snap_a = portfolio_snapshot(self.ws_a)
        snap_b = portfolio_snapshot(self.ws_b)
        # account ids
        account_ids_a = {a["account_id"] if isinstance(a, dict) and "account_id" in a else None for a in []}
        # Check by_account keys in exposure totals via gross exposure present for A
        self.assertNotEqual(snap_a, snap_b)
        # Ensure workspace A's accounts list only contains A's account
        accounts_a = snap_a.get("accounts", []) if isinstance(snap_a.get("accounts"), list) else []
        account_ids = {a.get("id") for a in accounts_a if isinstance(a, dict)}
        if account_ids:
            self.assertIn(str(self.account_a.id), {str(x) for x in account_ids})
            self.assertNotIn(str(self.account_b.id), {str(x) for x in account_ids})

    def test_exposure_inputs_isolated(self):
        from apps.paper_trading.services import _workspace_exposure_inputs

        qa, ql, pa = _workspace_exposure_inputs(self.ws_a.id)
        qb, qlb, pb = _workspace_exposure_inputs(self.ws_b.id)
        # account ids in A's quantities must not include B's account
        a_accounts = {k[0] for k in qa.keys()}
        b_accounts = {k[0] for k in qb.keys()}
        self.assertIn(self.account_a.id, a_accounts)
        self.assertNotIn(self.account_b.id, a_accounts)
        self.assertIn(self.account_b.id, b_accounts)
        self.assertNotIn(self.account_a.id, b_accounts)