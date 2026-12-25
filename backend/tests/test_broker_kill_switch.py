"""Tests for the workspace live broker kill switch."""

from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.brokers.adapters import BrokerError, SimulatedBrokerAdapter
from apps.brokers.models import BrokerConnection, BrokerOrder
from apps.brokers.services import create_broker_connection, place_broker_order
from apps.markets.models import Candle, Instrument
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.services import create_workspace


def make_instrument(symbol="BTCUSDT"):
    return Instrument.objects.create(
        symbol=symbol,
        name="Bitcoin",
        market=Instrument.Market.CRYPTO,
        exchange="BINANCE",
        base_currency="BTC",
        quote_currency="USDT",
    )


def add_candle(instrument, close="100"):
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=datetime(2025, 3, 10, 12, tzinfo=dt_timezone.utc),
        open=Decimal(close),
        high=Decimal(close),
        low=Decimal(close),
        close=Decimal(close),
        volume=Decimal("5"),
    )


@override_settings(
    ALLOW_LIVE_TRADING=True,
    BROKER_REQUIRE_LIVE_APPROVAL=False,
)
class BrokerKillSwitchTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        Membership.objects.create(
            workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER
        )
        self.client = APIClient()
        self.client.force_login(self.owner)
        self.instrument = make_instrument()
        add_candle(self.instrument)
        self.live = create_broker_connection(
            workspace=self.workspace,
            name="Live sim",
            provider="simulated",
            mode=BrokerConnection.MODE_LIVE,
            credentials={"starting_cash": "50000"},
            actor=self.owner,
        )

    def url(self, suffix=""):
        return f"/api/v1/workspaces/{self.workspace.id}/brokers/kill-switch/{suffix}"

    def place_open_order(self, connection=None):
        return place_broker_order(
            connection=connection or self.live,
            instrument=self.instrument,
            symbol="BTCUSDT",
            side=BrokerOrder.SIDE_BUY,
            order_type=BrokerOrder.TYPE_LIMIT,
            quantity="1",
            limit_price="50",
            actor=self.owner,
            confirm=True,
        )

    def test_pause_cancels_open_orders_and_blocks_new_live_orders(self):
        open_order = self.place_open_order()
        self.assertEqual(open_order.status, BrokerOrder.STATUS_SUBMITTED)

        response = self.client.post(
            self.url(),
            {"action": "pause", "reason": "Risk event"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["paused"])
        self.assertEqual(payload["reason"], "Risk event")
        self.assertEqual(payload["paused_by_email"], "owner@example.com")
        self.assertEqual(payload["canceled_order_ids"], [str(open_order.id)])
        self.assertEqual(payload["failed_cancellations"], [])
        self.assertEqual(payload["open_order_count"], 0)

        open_order.refresh_from_db()
        self.assertEqual(open_order.status, BrokerOrder.STATUS_CANCELED)
        self.assertIsNotNone(open_order.canceled_at)
        self.workspace.refresh_from_db()
        self.assertTrue(self.workspace.live_trading_paused)
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="broker.kill_switch_paused"
            ).exists()
        )

        with self.assertRaises(ValidationError) as raised:
            place_broker_order(
                connection=self.live,
                instrument=self.instrument,
                symbol="BTCUSDT",
                side=BrokerOrder.SIDE_BUY,
                order_type=BrokerOrder.TYPE_MARKET,
                quantity="1",
                actor=self.owner,
            )
        self.assertIn("paused", str(raised.exception).lower())

        response = self.client.post(
            f"/api/v1/workspaces/{self.workspace.id}/brokers/{self.live.id}/orders/",
            {
                "instrument_id": str(self.instrument.id),
                "side": "buy",
                "order_type": "market",
                "quantity": "1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("paused", str(response.json()).lower())

    def test_paper_orders_still_work_while_live_is_paused(self):
        paper = create_broker_connection(
            workspace=self.workspace,
            name="Paper sim",
            provider="simulated",
            mode=BrokerConnection.MODE_PAPER,
            credentials={"starting_cash": "50000"},
            actor=self.owner,
        )
        self.client.post(self.url(), {"action": "pause"}, format="json")
        order = place_broker_order(
            connection=paper,
            instrument=self.instrument,
            symbol="BTCUSDT",
            side=BrokerOrder.SIDE_BUY,
            order_type=BrokerOrder.TYPE_MARKET,
            quantity="1",
            actor=self.owner,
        )
        self.assertEqual(order.status, BrokerOrder.STATUS_FILLED)

    def test_resume_clears_pause_and_allows_new_live_order(self):
        self.client.post(self.url(), {"action": "pause"}, format="json")
        response = self.client.post(self.url(), {"action": "resume"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["paused"])
        self.assertEqual(response.json()["reason"], "")
        self.assertIsNone(response.json()["paused_at"])
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="broker.kill_switch_resumed"
            ).exists()
        )
        order = place_broker_order(
            connection=self.live,
            instrument=self.instrument,
            symbol="BTCUSDT",
            side=BrokerOrder.SIDE_BUY,
            order_type=BrokerOrder.TYPE_MARKET,
            quantity="1",
            actor=self.owner,
            confirm=True,
        )
        self.assertEqual(order.status, BrokerOrder.STATUS_FILLED)

    def test_pause_reports_orders_that_could_not_be_canceled(self):
        open_order = self.place_open_order()
        with patch.object(
            SimulatedBrokerAdapter,
            "cancel_order",
            side_effect=BrokerError("broker unavailable"),
        ):
            response = self.client.post(
                self.url(), {"action": "pause"}, format="json"
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["paused"])
        self.assertEqual(payload["canceled_order_ids"], [])
        self.assertEqual(len(payload["failed_cancellations"]), 1)
        self.assertEqual(
            payload["failed_cancellations"][0]["order_id"], str(open_order.id)
        )
        self.assertEqual(payload["open_order_count"], 1)
        open_order.refresh_from_db()
        self.assertEqual(open_order.status, BrokerOrder.STATUS_SUBMITTED)

    def test_status_get_and_viewer_cannot_pause(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["paused"])
        self.assertEqual(response.json()["open_order_count"], 0)

        self.client.force_login(self.viewer)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        response = self.client.post(self.url(), {"action": "pause"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.workspace.refresh_from_db()
        self.assertFalse(self.workspace.live_trading_paused)

    def test_invalid_action_returns_400(self):
        response = self.client.post(
            self.url(), {"action": "stop"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
