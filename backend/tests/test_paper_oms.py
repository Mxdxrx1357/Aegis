"""Order-management lifecycle tests for simulated paper orders (M4)."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder, PaperOrderEvent
from apps.paper_trading.oms import (
    ORDER_STATUS_TRANSITIONS,
    can_transition,
    is_terminal,
    record_order_event,
    transition_order,
)
from apps.paper_trading.services import (
    cancel_order,
    create_account,
    place_order,
    process_pending_orders,
)
from apps.workspaces.models import AuditLog, Membership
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


def add_candle(instrument, price, hour=0, volume="1"):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc) + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal(str(volume)),
    )


def event_types(order):
    return list(
        order.events.order_by("sequence").values_list("event_type", flat=True)
    )


class PaperOmsBaseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="oms@example.com")
        self.workspace = create_workspace(name="OMS Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )


class OrderStateMachineTests(PaperOmsBaseTests):
    def test_transition_matrix(self):
        for current in ORDER_STATUS_TRANSITIONS:
            self.assertEqual(is_terminal(current), not ORDER_STATUS_TRANSITIONS[current])
        self.assertTrue(can_transition("pending", "partially_filled"))
        self.assertTrue(can_transition("pending", "filled"))
        self.assertTrue(can_transition("pending", "cancelled"))
        self.assertTrue(can_transition("pending", "rejected"))
        self.assertTrue(can_transition("pending", "expired"))
        self.assertTrue(can_transition("partially_filled", "partially_filled"))
        self.assertTrue(can_transition("partially_filled", "filled"))
        self.assertTrue(can_transition("partially_filled", "expired"))
        for terminal in ("filled", "cancelled", "rejected", "expired"):
            self.assertFalse(can_transition(terminal, "pending"))
            self.assertFalse(can_transition(terminal, "filled"))
            self.assertFalse(can_transition(terminal, "cancelled"))
            self.assertFalse(can_transition("pending", "pending"))
        self.assertFalse(can_transition("unknown", "filled"))

    def test_transition_order_appends_events_and_blocks_terminal_changes(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("105"),
        )
        # A crossing limit order fills immediately through the lifecycle.
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        events = list(order.events.order_by("sequence"))
        self.assertEqual(
            [event.sequence for event in events], [1, 2, 3, 4, 5]
        )
        with self.assertRaises(ValidationError) as caught:
            transition_order(order, PaperOrder.Status.CANCELLED)
        self.assertIn("status", caught.exception.message_dict)
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.events.count(), 5)

        pending = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        event = transition_order(
            pending,
            PaperOrder.Status.PARTIALLY_FILLED,
            fill_quantity=Decimal("0.5"),
            price=Decimal("90"),
            fee=Decimal("0.045"),
            extra_update_fields=("filled_at",),
        )
        self.assertEqual(event.sequence, 5)
        self.assertEqual(event.from_status, "pending")
        self.assertEqual(event.to_status, "partially_filled")
        self.assertEqual(event.fill_quantity, Decimal("0.5"))
        self.assertEqual(event.fee, Decimal("0.045"))
        self.assertEqual(pending.status, PaperOrder.Status.PARTIALLY_FILLED)

        final = transition_order(pending, PaperOrder.Status.FILLED)
        self.assertEqual(final.sequence, 6)
        self.assertEqual(final.from_status, "partially_filled")
        self.assertEqual(pending.events.count(), 6)

    def test_record_order_event_rejects_unknown_type(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        with self.assertRaises(ValueError):
            record_order_event(order, "teleported")

    def test_events_are_append_only_and_sequences_are_unique(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        event = order.events.first()
        event.reason = "tampered"
        with self.assertRaises(ValueError):
            event.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrderEvent.objects.create(
                order=order,
                sequence=1,
                event_type=PaperOrderEvent.EventType.CREATED,
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaperOrderEvent.objects.create(
                order=order,
                sequence=99,
                event_type="unknown",
            )


class PaperOrderLifecycleTests(PaperOmsBaseTests):
    def test_market_fill_records_full_lifecycle(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("5"),
            created_by=self.user,
        )

        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        events = list(order.events.order_by("sequence"))
        self.assertEqual(
            [event.event_type for event in events],
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        self.assertEqual([event.sequence for event in events], [1, 2, 3, 4, 5])
        self.assertEqual(events[0].from_status, "")
        self.assertEqual(events[0].to_status, "pending")
        for event in events[1:4]:
            self.assertEqual(event.from_status, "pending")
            self.assertEqual(event.to_status, "pending")
        filled = events[-1]
        self.assertEqual(filled.from_status, "pending")
        self.assertEqual(filled.to_status, "filled")
        self.assertEqual(filled.fill_quantity, Decimal("5"))
        self.assertEqual(filled.price, Decimal("100"))
        self.assertEqual(filled.fee, Decimal("0.5"))

    def test_pending_limit_is_acknowledged_then_cancelled(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(event_types(order), ["created", "validated", "submitted", "acknowledged"])

        cancelled = cancel_order(account=self.account, order=order, actor=self.user)
        self.assertEqual(cancelled.status, PaperOrder.Status.CANCELLED)
        events = list(cancelled.events.order_by("sequence"))
        self.assertEqual(events[-1].event_type, "cancelled")
        self.assertEqual(events[-1].from_status, "pending")
        self.assertEqual(events[-1].to_status, "cancelled")
        self.assertEqual(cancelled.fills.count(), 0)

        with self.assertRaises(ValidationError):
            cancel_order(account=self.account, order=cancelled)
        self.assertEqual(cancelled.events.count(), 5)

    def test_partial_fills_record_each_execution(self):
        self.account.volume_limit_pct = Decimal("100")
        self.account.save(update_fields=["volume_limit_pct"])

        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )

        self.assertEqual(order.status, PaperOrder.Status.PARTIALLY_FILLED)
        partial = order.events.order_by("-sequence").first()
        self.assertEqual(partial.event_type, "partially_filled")
        self.assertEqual(partial.from_status, "pending")
        self.assertEqual(partial.to_status, "partially_filled")
        self.assertEqual(partial.fill_quantity, Decimal("1"))
        self.assertEqual(partial.price, Decimal("100"))
        self.assertEqual(partial.fee, Decimal("0.1"))

        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(
            event_types(order),
            [
                "created",
                "validated",
                "submitted",
                "acknowledged",
                "partially_filled",
                "filled",
            ],
        )
        final = order.events.order_by("-sequence").first()
        self.assertEqual(final.from_status, "partially_filled")
        self.assertEqual(final.to_status, "filled")
        self.assertEqual(final.fill_quantity, Decimal("1"))
        self.assertEqual(order.fills.count(), 2)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, Decimal("9799.8"))

        self.assertEqual(process_pending_orders(account=self.account), 0)
        order.refresh_from_db()
        self.assertEqual(order.events.count(), 6)

    def test_partially_filled_order_can_cancel_remainder(self):
        self.account.volume_limit_pct = Decimal("100")
        self.account.save(update_fields=["volume_limit_pct"])
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
        )
        self.assertEqual(order.status, PaperOrder.Status.PARTIALLY_FILLED)

        cancelled = cancel_order(account=self.account, order=order)

        self.assertEqual(cancelled.status, PaperOrder.Status.CANCELLED)
        last = cancelled.events.order_by("-sequence").first()
        self.assertEqual(last.event_type, "cancelled")
        self.assertEqual(last.from_status, "partially_filled")
        self.assertEqual(last.to_status, "cancelled")
        self.assertEqual(cancelled.fills.count(), 1)
        events_after_cancel = cancelled.events.count()
        self.assertEqual(process_pending_orders(account=self.account), 0)
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.events.count(), events_after_cancel)
        self.assertEqual(cancelled.fills.count(), 1)

    def test_delayed_market_order_is_acknowledged_then_filled(self):
        delayed = create_account(
            workspace=self.workspace,
            name="Delayed",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            fill_delay_seconds=60,
        )
        order = place_order(
            account=delayed, instrument=self.instrument, side="buy", quantity=Decimal("1")
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(
            event_types(order), ["created", "validated", "submitted", "acknowledged"]
        )

        self.assertEqual(process_pending_orders(account=delayed), 0)
        self.assertEqual(order.events.count(), 4)

        PaperOrder.objects.filter(pk=order.pk).update(
            not_before=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(process_pending_orders(account=delayed), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(
            event_types(order),
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        self.assertEqual(process_pending_orders(account=delayed), 0)
        self.assertEqual(order.events.count(), 5)

    def test_crossing_limit_rejection_records_rejected_event(self):
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                order_type="limit",
                quantity=Decimal("200"),
                limit_price=Decimal("105"),
            )

        order = PaperOrder.objects.get(account=self.account)
        self.assertEqual(order.status, PaperOrder.Status.REJECTED)
        self.assertEqual(
            order.reject_reason, "Insufficient cash or position at fill time."
        )
        events = list(order.events.order_by("sequence"))
        self.assertEqual(
            [event.event_type for event in events],
            ["created", "validated", "submitted", "acknowledged", "rejected"],
        )
        rejected = events[-1]
        self.assertEqual(rejected.from_status, "pending")
        self.assertEqual(rejected.to_status, "rejected")
        self.assertEqual(rejected.reason, order.reject_reason)
        self.assertEqual(order.fills.count(), 0)

    def test_pending_limit_expires_and_records_event(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertEqual(process_pending_orders(account=self.account), 0)
        self.assertEqual(order.events.count(), 4)

        PaperOrder.objects.filter(pk=order.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.EXPIRED)
        last = order.events.order_by("-sequence").first()
        self.assertEqual(last.event_type, "expired")
        self.assertEqual(last.from_status, "pending")
        self.assertEqual(last.to_status, "expired")
        self.assertEqual(last.reason, "expires_at")
        self.assertEqual(order.fills.count(), 0)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="paper_order.expired"
            ).exists()
        )

        self.assertEqual(process_pending_orders(account=self.account), 0)
        with self.assertRaises(ValidationError):
            cancel_order(account=self.account, order=order)
        self.assertEqual(order.events.count(), 5)

    def test_partially_filled_order_expires_remaining_quantity(self):
        self.account.volume_limit_pct = Decimal("100")
        self.account.save(update_fields=["volume_limit_pct"])
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("105"),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(order.status, PaperOrder.Status.PARTIALLY_FILLED)
        self.assertEqual(order.fills.count(), 1)

        PaperOrder.objects.filter(pk=order.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(process_pending_orders(account=self.account), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.EXPIRED)
        last = order.events.order_by("-sequence").first()
        self.assertEqual(last.event_type, "expired")
        self.assertEqual(last.from_status, "partially_filled")
        self.assertEqual(last.to_status, "expired")
        self.assertEqual(order.fills.count(), 1)

    def test_expiry_must_be_a_future_aware_datetime(self):
        with self.assertRaises(ValidationError) as caught:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                expires_at=datetime(2027, 1, 1),
            )
        self.assertIn("expires_at", caught.exception.message_dict)

        with self.assertRaises(ValidationError) as caught:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="buy",
                quantity=Decimal("1"),
                expires_at=timezone.now() - timedelta(seconds=1),
            )
        self.assertIn("expires_at", caught.exception.message_dict)
        self.assertEqual(PaperOrder.objects.count(), 0)
        self.assertEqual(PaperOrderEvent.objects.count(), 0)

    def test_idempotent_replay_does_not_duplicate_events_or_fills(self):
        first = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            client_order_id="orders-1",
        )
        self.account.refresh_from_db()
        cash_after_first = self.account.cash

        second = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            client_order_id="orders-1",
        )

        self.assertEqual(first.pk, second.pk)
        self.assertTrue(second.idempotent_replay)
        second.refresh_from_db()
        self.assertEqual(second.events.count(), 5)
        self.assertEqual(second.fills.count(), 1)
        self.account.refresh_from_db()
        self.assertEqual(self.account.cash, cash_after_first)


class PaperOrderEventApiTests(TestCase):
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

    def orders_url(self):
        return reverse(
            "paper_trading:order-list-create",
            kwargs={"workspace_id": self.workspace.id, "account_id": self.account.id},
        )

    def order_url(self, order):
        return reverse(
            "paper_trading:order-detail",
            kwargs={
                "workspace_id": self.workspace.id,
                "account_id": self.account.id,
                "order_id": order.id,
            },
        )

    def payload(self, **overrides):
        data = {
            "instrument_id": str(self.instrument.id),
            "side": "buy",
            "order_type": "market",
            "quantity": "1",
        }
        data.update(overrides)
        return data

    def test_create_list_and_detail_include_lifecycle_events(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.post(self.orders_url(), self.payload(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            [event["event_type"] for event in response.data["events"]],
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        order = PaperOrder.objects.get(pk=response.data["id"])

        detail = self.client.get(self.order_url(order))
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["id"], str(order.id))
        self.assertEqual(len(detail.data["events"]), 5)
        self.assertEqual(
            [event["sequence"] for event in detail.data["events"]], [1, 2, 3, 4, 5]
        )
        self.assertEqual(detail.data["events"][-1]["fill_quantity"], "1.000000000000")
        self.assertEqual(detail.data["events"][-1]["price"], "100.0000000000")

        listing = self.client.get(self.orders_url())
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(len(listing.data[0]["events"]), 5)

    def test_future_expiry_is_accepted_and_past_expiry_is_rejected(self):
        self.client.force_authenticate(user=self.member)
        future = (timezone.now() + timedelta(hours=1)).isoformat()
        created = self.client.post(
            self.orders_url(),
            self.payload(order_type="limit", limit_price="90", expires_at=future),
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["status"], "pending")
        self.assertIsNotNone(created.data["expires_at"])

        past = (timezone.now() - timedelta(minutes=1)).isoformat()
        rejected = self.client.post(
            self.orders_url(),
            self.payload(order_type="limit", limit_price="90", expires_at=past),
            format="json",
        )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expires_at", rejected.data)
        self.assertEqual(PaperOrder.objects.count(), 1)

    def test_cancel_response_includes_cancelled_event(self):
        self.client.force_authenticate(user=self.owner)
        created = self.client.post(
            self.orders_url(),
            self.payload(order_type="limit", limit_price="90"),
            format="json",
        )
        order = PaperOrder.objects.get(pk=created.data["id"])
        response = self.client.post(
            reverse(
                "paper_trading:order-cancel",
                kwargs={
                    "workspace_id": self.workspace.id,
                    "account_id": self.account.id,
                    "order_id": order.id,
                },
            )
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(response.data["events"][-1]["event_type"], "cancelled")

    def test_order_detail_is_workspace_scoped_and_readable_by_viewers(self):
        self.client.force_authenticate(user=self.member)
        created = self.client.post(self.orders_url(), self.payload(), format="json")
        order = PaperOrder.objects.get(pk=created.data["id"])

        self.client.force_authenticate(user=self.viewer)
        viewer_response = self.client.get(self.order_url(order))
        self.assertEqual(viewer_response.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.outsider)
        outsider_response = self.client.get(self.order_url(order))
        self.assertEqual(outsider_response.status_code, status.HTTP_404_NOT_FOUND)
