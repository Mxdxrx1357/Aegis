"""OMS state ownership and client-order idempotency tests (P0-D).

PaperOrder rows are owned by the OMS: once a row exists, only
``transition_order()`` may persist a change, and only the OMS state columns
(status, reject_reason, filled_at, updated_at). PaperFill rows are
append-only. A ``client_order_id`` is an idempotency key: an identical retry
returns the original order marked ``idempotent_replay``, while reusing the
key with different order terms is rejected instead of silently returning an
unrelated order.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading import services as paper_services
from apps.paper_trading.models import PaperFill, PaperOrder
from apps.paper_trading.oms import transition_order
from apps.paper_trading.services import create_account, place_order
from apps.workspaces.services import create_workspace


def make_instrument(symbol="BTCUSDT"):
    return Instrument.objects.create(
        symbol=symbol,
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
        timestamp=datetime(2025, 1, 1, tzinfo=dt_timezone.utc) + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("10"),
    )


class PaperOmsOwnershipBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="ownership@example.com")
        self.workspace = create_workspace(name="Ownership Desk", owner=self.user)
        self.instrument = make_instrument()
        add_candle(self.instrument, 100)
        self.other_instrument = make_instrument(symbol="ETHUSDT")
        add_candle(self.other_instrument, 50)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def pending_limit_order(self, **overrides):
        params = dict(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            order_type=PaperOrder.OrderType.LIMIT,
            quantity=Decimal("2"),
            limit_price=Decimal("90"),
        )
        params.update(overrides)
        return place_order(**params)


class OrderStateOwnershipTests(PaperOmsOwnershipBase):
    def test_existing_order_cannot_be_saved_outside_transition_order(self):
        order = self.pending_limit_order()
        order.status = PaperOrder.Status.FILLED
        order.filled_at = timezone.now()
        order.reject_reason = "tampered"
        with self.assertRaises(ValueError):
            order.save()
        with self.assertRaises(ValueError):
            order.save(update_fields=["status", "filled_at"])
        # Even an untouched, freshly loaded instance cannot be re-saved.
        fresh = PaperOrder.objects.get(pk=order.pk)
        with self.assertRaises(ValueError):
            fresh.save()
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.PENDING)
        self.assertIsNone(order.filled_at)
        self.assertEqual(order.reject_reason, "")

    def test_changing_order_economics_directly_is_refused(self):
        order = self.pending_limit_order()
        order.quantity = Decimal("200")
        order.limit_price = Decimal("0.01")
        order.client_order_id = "rewritten"
        with self.assertRaises(ValueError):
            order.save()
        order.refresh_from_db()
        self.assertEqual(order.quantity, Decimal("2"))
        self.assertEqual(order.limit_price, Decimal("90"))
        self.assertEqual(order.client_order_id, "")

    def test_manager_create_still_works_for_initial_rows(self):
        order = PaperOrder.objects.create(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
            status=PaperOrder.Status.PENDING,
        )
        self.assertTrue(PaperOrder.objects.filter(pk=order.pk).exists())

    def test_transition_order_persists_oms_state(self):
        order = self.pending_limit_order()
        fill_time = timezone.now()
        order.filled_at = fill_time
        transition_order(
            order,
            PaperOrder.Status.FILLED,
            extra_update_fields=("filled_at",),
        )
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.filled_at, fill_time)

        # The transition context is scoped to the single OMS save.
        with self.assertRaises(ValueError):
            order.save()

    def test_transition_order_rejects_fields_outside_oms_state(self):
        order = self.pending_limit_order()
        for field in (
            "quantity",
            "account",
            "instrument",
            "side",
            "order_type",
            "limit_price",
            "stop_price",
            "client_order_id",
            "correlation_id",
            "created_at",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    transition_order(
                        order,
                        PaperOrder.Status.CANCELLED,
                        extra_update_fields=(field,),
                    )
                order.refresh_from_db()
                self.assertEqual(order.status, PaperOrder.Status.PENDING)
                self.assertEqual(order.events.count(), 4)

    def test_cancel_transition_still_works(self):
        order = self.pending_limit_order()
        transition_order(order, PaperOrder.Status.CANCELLED, reason="operator")
        order.refresh_from_db()
        self.assertEqual(order.status, PaperOrder.Status.CANCELLED)
        self.assertEqual(order.events.order_by("sequence").last().event_type, "cancelled")


class FillAppendOnlyTests(PaperOmsOwnershipBase):
    def test_existing_fill_cannot_be_resaved(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side=PaperOrder.Side.BUY,
            quantity=Decimal("1"),
        )
        fill = order.fills.get()
        original_price = fill.price
        original_quantity = fill.quantity
        fill.price = Decimal("999")
        fill.quantity = Decimal("50")
        with self.assertRaises(ValueError):
            fill.save()
        with self.assertRaises(ValueError):
            fill.save(update_fields=["price"])
        fill.refresh_from_db()
        self.assertEqual(fill.price, original_price)
        self.assertEqual(fill.quantity, original_quantity)

    def test_new_fill_rows_can_still_be_appended(self):
        order = self.pending_limit_order()
        fill = PaperFill.objects.create(
            order=order,
            quantity=Decimal("1"),
            price=Decimal("90"),
            filled_at=timezone.now(),
        )
        self.assertTrue(PaperFill.objects.filter(pk=fill.pk).exists())


class ClientOrderIdIdempotencyTests(PaperOmsOwnershipBase):
    def place(self, **overrides):
        params = dict(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("90"),
            client_order_id="retry-1",
        )
        params.update(overrides)
        return place_order(**params)

    def test_identical_retry_returns_original_order(self):
        first = self.place()
        replay = self.place(
            quantity="2.000000000000",
            limit_price="90.0000000000",
        )
        self.assertEqual(replay.pk, first.pk)
        self.assertTrue(getattr(replay, "idempotent_replay", False))
        self.assertEqual(self.account.orders.count(), 1)
        self.assertEqual(first.events.count(), 4)
        self.assertFalse(getattr(self.place(client_order_id="retry-2"), "idempotent_replay", False))

    def test_reusing_client_order_id_with_different_terms_conflicts(self):
        first = self.place()
        variants = {
            "instrument": {"instrument": self.other_instrument},
            "side": {"side": "sell"},
            "order_type": {"order_type": "market", "limit_price": None},
            "quantity": {"quantity": Decimal("3")},
            "limit_price": {"limit_price": Decimal("91")},
            "stop_price": {"stop_price": Decimal("95")},
        }
        for label, overrides in variants.items():
            with self.subTest(term=label):
                with self.assertRaises(ValidationError) as caught:
                    self.place(**overrides)
                self.assertIn("client_order_id", caught.exception.message_dict)
        self.assertEqual(self.account.orders.count(), 1)
        first.refresh_from_db()
        self.assertEqual(first.status, PaperOrder.Status.PENDING)
        self.assertEqual(first.quantity, Decimal("2"))

    def test_expiry_mismatch_conflicts_and_same_instant_replays(self):
        expiry = (timezone.now() + timedelta(hours=2)).replace(microsecond=0)
        first = self.place(expires_at=expiry)
        other_offset = expiry.astimezone(dt_timezone(timedelta(hours=3)))
        replay = self.place(expires_at=other_offset)
        self.assertEqual(replay.pk, first.pk)
        self.assertTrue(replay.idempotent_replay)
        with self.assertRaises(ValidationError):
            self.place(expires_at=expiry + timedelta(hours=1))
        with self.assertRaises(ValidationError):
            self.place(expires_at=None)
        self.assertEqual(self.account.orders.count(), 1)

    def _seed_rival(self, **overrides):
        params = dict(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            order_type="limit",
            quantity=Decimal("2"),
            limit_price=Decimal("90"),
            client_order_id="race-1",
        )
        params.update(overrides)
        return PaperOrder.objects.create(**params)

    def _place_with_concurrent_rival(self, rival_overrides=None, **request_overrides):
        """Simulate a rival order committing between the two idempotency checks.

        The early client_order_id lookup runs before ``_enforce_order_risk``;
        the replacement creates the rival there, so only the locked re-check
        inside the placement transaction can see it.
        """
        def fake_enforce_order_risk(**kwargs):
            return self._seed_rival(**(rival_overrides or {}))

        with patch.object(
            paper_services, "_enforce_order_risk", side_effect=fake_enforce_order_risk
        ):
            return self.place(client_order_id="race-1", **request_overrides)

    def test_locked_recheck_replays_identical_concurrent_order(self):
        replay = self._place_with_concurrent_rival()
        rival = PaperOrder.objects.get(account=self.account, client_order_id="race-1")
        self.assertEqual(replay.pk, rival.pk)
        self.assertTrue(replay.idempotent_replay)
        self.assertEqual(
            PaperOrder.objects.filter(client_order_id="race-1").count(), 1
        )
        self.assertEqual(replay.events.count(), 0)

    def test_locked_recheck_rejects_conflicting_concurrent_order(self):
        with self.assertRaises(ValidationError) as caught:
            self._place_with_concurrent_rival({"quantity": Decimal("5")})
        self.assertIn("client_order_id", caught.exception.message_dict)
        rival = PaperOrder.objects.get(account=self.account, client_order_id="race-1")
        self.assertEqual(rival.quantity, Decimal("5"))
        self.assertEqual(rival.status, PaperOrder.Status.PENDING)
        self.assertEqual(
            PaperOrder.objects.filter(client_order_id="race-1").count(), 1
        )


class ClientOrderIdApiTests(PaperOmsOwnershipBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = reverse(
            "paper_trading:order-list-create",
            kwargs={"workspace_id": self.workspace.id, "account_id": self.account.id},
        )

    def payload(self, **overrides):
        data = {
            "instrument_id": str(self.instrument.id),
            "side": "buy",
            "order_type": "limit",
            "quantity": "2",
            "limit_price": "90",
            "client_order_id": "api-key-1",
        }
        data.update(overrides)
        return data

    def test_api_replay_is_200_and_conflict_is_400_without_a_new_order(self):
        created = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertFalse(created.data["idempotent_replay"])

        replay = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(replay.status_code, status.HTTP_200_OK)
        self.assertEqual(replay.data["id"], created.data["id"])
        self.assertTrue(replay.data["idempotent_replay"])

        conflict = self.client.post(
            self.url, self.payload(quantity="3"), format="json"
        )
        self.assertEqual(conflict.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("client_order_id", str(conflict.data))
        self.assertEqual(self.account.orders.count(), 1)

    def test_position_side_and_instrument_conflicts_via_api(self):
        created = self.client.post(self.url, self.payload(), format="json")
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        for overrides in (
            {"side": "sell"},
            {"instrument_id": str(self.other_instrument.id)},
            {"order_type": "market", "limit_price": None},
        ):
            with self.subTest(overrides=overrides):
                response = self.client.post(
                    self.url, self.payload(**overrides), format="json"
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.account.orders.count(), 1)