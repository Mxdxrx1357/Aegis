"""Database-level integrity constraint tests for paper trading (P0-D).

These tests bypass the Python guards in the models and services on purpose:
they prove the database schema itself rejects bad rows. They run on SQLite
locally and on PostgreSQL 16 in the ``backend-postgres`` CI job, so both
backends are held to the same constraints.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import (
    PaperAccount,
    PaperLedgerEntry,
    PaperOrder,
)
from apps.paper_trading.services import create_account, place_order
from apps.workspaces.services import create_workspace


class PaperDbIntegrityBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="integrity@example.com")
        self.workspace = create_workspace(name="Integrity Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        price = Decimal("100")
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("10"),
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def make_order(self, **overrides):
        data = dict(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.MARKET,
            quantity=Decimal("1"),
            status=PaperOrder.Status.PENDING,
        )
        data.update(overrides)
        return PaperOrder.objects.create(**data)


class PaperOrderFilledAtConstraintTests(PaperDbIntegrityBase):
    def test_filled_order_without_filled_at_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_order(status=PaperOrder.Status.FILLED, filled_at=None)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_filled_order_with_filled_at_is_accepted(self):
        filled_at = timezone.now()
        order = self.make_order(status=PaperOrder.Status.FILLED, filled_at=filled_at)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.filled_at, filled_at)

    def test_unfilled_orders_may_omit_filled_at(self):
        for status_value in (
            PaperOrder.Status.PENDING,
            PaperOrder.Status.PARTIALLY_FILLED,
            PaperOrder.Status.CANCELLED,
            PaperOrder.Status.REJECTED,
            PaperOrder.Status.EXPIRED,
        ):
            with self.subTest(status=status_value):
                order = self.make_order(status=status_value)
                self.assertIsNone(order.filled_at)

    def test_queryset_update_cannot_mark_an_order_filled_without_filled_at(self):
        order = self.make_order()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrder.objects.filter(pk=order.pk).update(
                status=PaperOrder.Status.FILLED
            )
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.PENDING)

    def test_queryset_update_cannot_erase_filled_at_from_a_filled_order(self):
        order = self.make_order(
            status=PaperOrder.Status.FILLED, filled_at=timezone.now()
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrder.objects.filter(pk=order.pk).update(filled_at=None)
        order.refresh_from_db()
        self.assertIsNotNone(order.filled_at)

    def test_placed_market_order_satisfies_the_constraint(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertIsNotNone(order.filled_at)


class PaperLedgerBalanceConstraintTests(PaperDbIntegrityBase):
    def ledger_payload(self, **overrides):
        data = dict(
            account=self.account,
            sequence=99,
            entry_type=PaperLedgerEntry.EntryType.ADJUSTMENT,
            amount=Decimal("-1"),
            balance_after=Decimal("-0.0000000001"),
        )
        data.update(overrides)
        return data

    def test_ledger_entry_with_negative_balance_after_is_rejected(self):
        before = PaperLedgerEntry.objects.filter(account=self.account).count()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperLedgerEntry.objects.create(**self.ledger_payload())
        self.assertEqual(
            PaperLedgerEntry.objects.filter(account=self.account).count(), before
        )

    def test_ledger_entry_with_zero_balance_after_is_accepted(self):
        entry = PaperLedgerEntry.objects.create(
            **self.ledger_payload(balance_after=Decimal("0"))
        )
        entry.refresh_from_db()
        self.assertEqual(entry.balance_after, Decimal("0"))

    def test_queryset_update_cannot_push_a_ledger_balance_negative(self):
        entry = PaperLedgerEntry.objects.filter(account=self.account).order_by("sequence").first()
        original = entry.balance_after
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperLedgerEntry.objects.filter(pk=entry.pk).update(
                balance_after=Decimal("-1")
            )
        entry.refresh_from_db()
        self.assertEqual(entry.balance_after, original)


class PaperAccountAndOrderConstraintTests(PaperDbIntegrityBase):
    def test_account_cash_cannot_go_negative_at_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperAccount.objects.filter(pk=self.account.pk).update(
                cash=Decimal("-0.01")
            )
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("10000"))

    def test_client_order_id_is_unique_per_account_when_present(self):
        first = self.make_order(client_order_id="key-1")
        self.assertIsNotNone(first.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_order(client_order_id="key-1")
        # Blank client order ids do not collide with each other.
        self.make_order(client_order_id="")
        self.make_order(client_order_id="")
        self.assertEqual(
            PaperOrder.objects.filter(account=self.account).count(), 3
        )