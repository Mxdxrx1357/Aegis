"""Service, model and API tests for paper trading."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperFill, PaperOrder
from apps.paper_trading.services import (
    account_snapshot,
    cancel_order,
    create_account,
    place_order,
    process_pending_orders,
)
from apps.workspaces.models import AuditLog, Membership, WorkspaceUsage
from apps.workspaces.services import add_member, create_workspace


def make_instrument(**overrides):
    data = {
        "symbol": "BTCUSDT",
        "name": "Bitcoin / Tether",
        "market": Instrument.Market.CRYPTO,
        "exchange": "BINANCE",
        "base_currency": "BTC",
        "quote_currency": "USDT",
    }
    data.update(overrides)
    return Instrument.objects.create(**data)


def add_candle(instrument, price, hour=0, timeframe="1h"):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe=timeframe,
        timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc) + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class PaperTradingServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def test_create_account_defaults_and_duplicate_name(self):
        account = create_account(workspace=self.workspace, name="Second")

        self.assertEqual(account.cash, Decimal("10000.0000000000"))
        self.assertEqual(account.fee_rate, Decimal("0.001"))
        self.assertEqual(account.base_currency, "USD")

        with self.assertRaises(ValidationError) as ctx:
            create_account(workspace=self.workspace, name="Second")
        self.assertIn("name", ctx.exception.message_dict)

    def test_services_record_audit_events(self):
        filled = place_order(
            account=self.account, instrument=self.instrument, side="buy", quantity=1
        )
        pending = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=1,
            limit_price=Decimal("90"),
            created_by=self.user,
        )
        cancel_order(account=self.account, order=pending, actor=self.user)

        entries = list(
            AuditLog.objects.filter(workspace=self.workspace).order_by("id")
        )
        actions = [entry.action for entry in entries]
        self.assertIn("paper_account.created", actions)
        self.assertEqual(
            [entry.action for entry in entries if entry.target_type == "paper_order"],
            ["paper_order.filled", "paper_order.placed", "paper_order.cancelled"],
        )
        filled_entry = entries[-3]
        self.assertEqual(filled_entry.target_id, str(filled.id))
        self.assertEqual(entries[-1].actor, self.user)

    def test_create_account_rejects_bad_cash_or_fee(self):
        with self.assertRaises(ValidationError) as ctx:
            create_account(workspace=self.workspace, name="Bad", initial_cash=Decimal("0"))
        self.assertIn("initial_cash", ctx.exception.message_dict)

        with self.assertRaises(ValidationError) as ctx:
            create_account(workspace=self.workspace, name="Bad", fee_rate=Decimal("1"))
        self.assertIn("fee_rate", ctx.exception.message_dict)

    def test_market_buy_fills_at_latest_close_with_fee(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
            created_by=self.user,
        )

        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertIsNotNone(order.filled_at)
        fill = order.fills.get()
        self.assertEqual(fill.price, Decimal("100"))
        self.assertEqual(fill.fee, Decimal("0.5"))
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("9499.5"))
        snapshot = account_snapshot(self.account)
        position = snapshot["positions"][0]
        self.assertEqual(position["quantity"], Decimal("5"))
        self.assertEqual(position["average_cost"], Decimal("100"))
        self.assertEqual(position["unrealized_pnl"], Decimal("0"))
        self.assertEqual(snapshot["equity"], Decimal("9999.5"))

    def test_market_buy_with_insufficient_cash_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("101"),
            )

        self.assertIn("quantity", ctx.exception.message_dict)
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("10000"))

    def test_sell_more_than_held_opens_short_position(self):
        place_order(account=self.account, instrument=self.instrument, side="buy", quantity=5)

        order = place_order(
            account=self.account, instrument=self.instrument, side="sell", quantity=6
        )

        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.account.refresh_from_db()
        snapshot = account_snapshot(self.account)
        self.assertEqual(snapshot["positions"][0]["quantity"], Decimal("-1"))
        self.assertEqual(snapshot["positions"][0]["average_cost"], Decimal("100"))
        self.assertEqual(PaperOrder.objects.filter(status="filled").count(), 2)

    def test_sell_reduces_position_and_adds_cash(self):
        place_order(account=self.account, instrument=self.instrument, side="buy", quantity=5)

        order = place_order(
            account=self.account, instrument=self.instrument, side="sell", quantity=2
        )

        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.get().fee, Decimal("0.2"))
        self.account.refresh_from_db()
        # 10000 - 500.5 + (200 - 0.2) = 9699.3
        self.assertEqual(self.account.cash, Decimal("9699.3"))
        snapshot = account_snapshot(self.account)
        self.assertEqual(snapshot["positions"][0]["quantity"], Decimal("3"))

    def test_position_unrealized_pnl_after_price_change(self):
        place_order(account=self.account, instrument=self.instrument, side="buy", quantity=5)
        add_candle(self.instrument, 110, hour=1)
        self.account.refresh_from_db()

        snapshot = account_snapshot(self.account)

        position = snapshot["positions"][0]
        self.assertEqual(position["market_price"], Decimal("110"))
        self.assertEqual(position["market_value"], Decimal("550"))
        self.assertEqual(position["unrealized_pnl"], Decimal("50"))
        self.assertEqual(snapshot["equity"], Decimal("9999.5") - Decimal("500") + Decimal("550"))

    def test_limit_buy_below_market_stays_pending_and_can_be_cancelled(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=5,
            limit_price=Decimal("95"),
        )

        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(order.fills.count(), 0)

        cancelled = cancel_order(account=self.account, order=order)
        self.assertEqual(cancelled.status, PaperOrder.Status.CANCELLED)

        with self.assertRaises(ValidationError):
            cancel_order(account=self.account, order=cancelled)

    def test_limit_buy_at_or_above_market_fills_at_limit(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=5,
            limit_price=Decimal("105"),
        )

        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.get().price, Decimal("105"))
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("9474.475"))  # 10000 - 525 - 0.525

    def test_crossing_limit_order_without_cash_is_stored_rejected(self):
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=200,
                limit_price=Decimal("105"),
            )

        order = PaperOrder.objects.get()
        self.assertEqual(order.status, PaperOrder.Status.REJECTED)
        self.assertEqual(order.fills.count(), 0)

    def test_pending_order_fills_when_price_crosses_later(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=2,
            limit_price=Decimal("95"),
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)

        add_candle(self.instrument, 94, hour=1)
        changed = process_pending_orders(account=self.account)

        self.assertEqual(changed, 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.fills.get().price, Decimal("95"))

    def test_no_market_price_rejects_order(self):
        other = make_instrument(symbol="ETHUSDT", name="Ether")

        with self.assertRaises(ValidationError) as ctx:
            place_order(account=self.account, instrument=other, side="buy", quantity=1)

        self.assertIn("instrument", ctx.exception.message_dict)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_bad_order_inputs_are_rejected(self):
        cases = [
            {"side": "hold", "quantity": 1},
            {"side": "buy", "quantity": 0},
            {"side": "buy", "quantity": 1, "order_type": "limit"},
            {"side": "buy", "quantity": 1, "order_type": "limit", "limit_price": 0},
            {"side": "buy", "quantity": 1, "limit_price": 100},
        ]
        for kwargs in cases:
            with self.assertRaises(ValidationError):
                place_order(account=self.account, instrument=self.instrument, **kwargs)
        self.assertEqual(PaperOrder.objects.count(), 0)


class PaperTradingModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = make_instrument()
        self.account = create_account(workspace=self.workspace, name="Main")

    def test_database_rejects_bad_account_values(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperAccount.objects.create(
                workspace=self.workspace, name="Bad", initial_cash=0, cash=0
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperAccount.objects.create(
                workspace=self.workspace, name="Bad2", initial_cash=100, cash=-1
            )

    def test_database_rejects_limit_order_without_limit_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrder.objects.create(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=1,
                limit_price=None,
            )

    def test_database_rejects_market_order_with_limit_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrder.objects.create(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="market",
                quantity=1,
                limit_price=Decimal("10"),
            )

    def test_fill_requires_positive_price(self):
        order = PaperOrder.objects.create(
            account=self.account, instrument=self.instrument, side="buy", quantity=1
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperFill.objects.create(
                order=order,
                quantity=1,
                price=0,
                fee=0,
                filled_at=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            )


class PaperTradingApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace, name="Main", initial_cash=Decimal("10000")
        )
        self.client = APIClient()

    def accounts_url(self, workspace=None):
        return reverse(
            "paper_trading:account-list-create",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def account_url(self, account=None, workspace=None):
        return reverse(
            "paper_trading:account-detail",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "account_id": (account or self.account).id,
            },
        )

    def orders_url(self, account=None, workspace=None):
        return reverse(
            "paper_trading:order-list-create",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "account_id": (account or self.account).id,
            },
        )

    def cancel_url(self, order, account=None, workspace=None):
        return reverse(
            "paper_trading:order-cancel",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "account_id": (account or self.account).id,
                "order_id": order.id,
            },
        )

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.accounts_url()).status_code, status.HTTP_403_FORBIDDEN)

    def test_non_member_gets_404(self):
        self.client.force_authenticate(user=self.outsider)

        self.assertEqual(self.client.get(self.accounts_url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.account_url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(self.orders_url()).status_code, status.HTTP_404_NOT_FOUND)

    def test_member_can_list_accounts_with_summary(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.accounts_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "Main")
        self.assertEqual(response.data[0]["cash"], "10000.0000000000")
        self.assertEqual(response.data[0]["equity"], "10000.0000000000")
        self.assertEqual(response.data[0]["positions_value"], "0.0000000000")

    def test_owner_creates_account_viewer_cannot(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.post(self.accounts_url(), {"name": "Viewer"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.member)
        response = self.client.post(
            self.accounts_url(),
            {"name": "Second", "initial_cash": "5000", "fee_rate": "0.002"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["cash"], "5000.0000000000")
        self.assertEqual(response.data["equity"], "5000.0000000000")
        self.assertEqual(response.data["created_by_id"], str(self.member.id))

    def test_create_account_rejects_duplicate_name(self):
        self.client.force_authenticate(user=self.member)

        response = self.client.post(self.accounts_url(), {"name": "Main"}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_quota_exceeded_returns_400(self):
        WorkspaceUsage.objects.create(workspace=self.workspace, paper_orders_limit=0)
        self.client.force_authenticate(user=self.member)

        response = self.client.post(
            self.orders_url(),
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "order_type": "market",
                "quantity": "1",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quota", response.data)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_place_market_order_and_view_detail(self):
        self.client.force_authenticate(user=self.member)

        response = self.client.post(
            self.orders_url(),
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "order_type": "market",
                "quantity": "5",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], "filled")
        self.assertEqual(response.data["instrument_symbol"], "BTCUSDT")
        self.assertEqual(len(response.data["fills"]), 1)
        self.assertEqual(response.data["fills"][0]["price"], "100.0000000000")
        self.assertEqual(response.data["fills"][0]["fee"], "0.5000000000")

        detail = self.client.get(self.account_url())
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["cash"], "9499.5000000000")
        self.assertEqual(detail.data["equity"], "9999.5000000000")
        self.assertEqual(detail.data["positions"][0]["symbol"], "BTCUSDT")
        self.assertEqual(detail.data["positions"][0]["quantity"], "5.000000000000")

        listing = self.client.get(self.orders_url())
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data), 1)

    def test_viewer_cannot_place_or_cancel_order(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.post(
            self.orders_url(),
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "quantity": "1",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(PaperOrder.objects.count(), 0)

    def test_order_errors_return_400(self):
        self.client.force_authenticate(user=self.member)
        for payload in (
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "quantity": "9999",
            },
            {
                "instrument_id": str(self.instrument.id),
                "side": "sell",
                "quantity": "0",
            },
            {
                "instrument_id": "00000000-0000-0000-0000-000000000000",
                "side": "buy",
                "quantity": "1",
            },
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "order_type": "limit",
                "quantity": "1",
            },
        ):
            response = self.client.post(self.orders_url(), payload, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_place_and_cancel_limit_order(self):
        self.client.force_authenticate(user=self.owner)
        created = self.client.post(
            self.orders_url(),
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "order_type": "limit",
                "quantity": "1",
                "limit_price": "90",
            },
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["status"], "pending")
        order = PaperOrder.objects.get(pk=created.data["id"])

        cancelled = self.client.post(self.cancel_url(order))
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(cancelled.data["status"], "cancelled")

        again = self.client.post(self.cancel_url(order))
        self.assertEqual(again.status_code, status.HTTP_400_BAD_REQUEST)

    def test_account_from_other_workspace_returns_404(self):
        other = create_workspace(name="Other", owner=self.outsider)
        foreign = create_account(workspace=other, name="Foreign")
        self.client.force_authenticate(user=self.member)

        self.assertEqual(
            self.client.get(self.account_url(account=foreign)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                self.orders_url(account=foreign),
                {
                    "instrument_id": str(self.instrument.id),
                    "side": "buy",
                    "quantity": "1",
                },
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class PaperOrderIdempotencyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="idem@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace, name="Main", initial_cash=Decimal("10000")
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "paper_trading:order-list-create",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
            },
        )

    def place(self, **extra):
        payload = {
            "instrument_id": str(self.instrument.id),
            "side": "buy",
            "order_type": "market",
            "quantity": "1",
        }
        payload.update(extra)
        return self.client.post(self.url, payload, format="json")

    def test_repeated_client_order_id_returns_same_order(self):
        first = self.place(client_order_id="order-123")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertFalse(first.json()["idempotent_replay"])
        second = self.place(client_order_id="order-123")
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertTrue(second.json()["idempotent_replay"])
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(PaperOrder.objects.filter(account=self.account).count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("9899.9000"))

    def test_blank_client_order_id_allows_multiple_orders(self):
        first = self.place()
        second = self.place()
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(first.json()["id"], second.json()["id"])

    def test_client_order_id_too_long_is_rejected(self):
        response = self.place(client_order_id="x" * 121)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
