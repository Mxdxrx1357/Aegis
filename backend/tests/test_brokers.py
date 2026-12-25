"""Tests for broker connections and live order execution."""

import json
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.brokers.adapters import AlpacaBrokerAdapter, BrokerError, get_adapter
from apps.brokers.crypto import decrypt_credentials
from apps.brokers.models import BrokerConnection, BrokerOrder
from apps.brokers.services import (
    broker_account_snapshot,
    create_broker_connection,
    place_broker_order,
)
from apps.markets.models import Candle, Instrument
from apps.workspaces.services import create_workspace

PASSWORD = "Vault-9-River-2026!"


def utc(year=2025, month=3, day=10, hour=12):
    return datetime(year, month, day, hour, tzinfo=dt_timezone.utc)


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
        timestamp=utc(),
        open=Decimal(close),
        high=Decimal(close),
        low=Decimal(close),
        close=Decimal(close),
        volume=Decimal("5"),
    )


class FakeResponse:
    def __init__(self, data):
        self.data = json.dumps(data).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.data


class BrokerTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password=PASSWORD)
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.client = APIClient()
        self.client.force_login(self.user)

    def broker_url(self, suffix=""):
        return f"/api/v1/workspaces/{self.workspace.id}/brokers/{suffix}"


class SimulatedBrokerTests(BrokerTestCase):
    def test_connection_verify_market_order_and_account_snapshot(self):
        response = self.client.post(
            self.broker_url(),
            {
                "name": "Sim broker",
                "provider": "simulated",
                "mode": "paper",
                "credentials": {"starting_cash": "50000"},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("credentials", response.json())
        connection_id = response.json()["id"]
        response = self.client.post(self.broker_url(f"{connection_id}/verify/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "connected")

        instrument = make_instrument()
        add_candle(instrument, close="100")
        response = self.client.post(
            self.broker_url(f"{connection_id}/orders/"),
            {
                "instrument_id": str(instrument.id),
                "side": "buy",
                "order_type": "market",
                "quantity": "2",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "filled")
        self.assertEqual(Decimal(response.json()["filled_price"]), Decimal("100"))
        order_id = response.json()["id"]

        response = self.client.get(self.broker_url(f"{connection_id}/account/"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["mode"], "paper")
        self.assertEqual(data["account"]["cash"], "49800.00")
        self.assertEqual(data["account"]["equity"], "50000.00")
        self.assertEqual(len(data["positions"]), 1)
        self.assertEqual(data["positions"][0]["symbol"], "BTCUSDT")

        response = self.client.post(
            self.broker_url(f"{connection_id}/orders/{order_id}/cancel/")
        )
        self.assertEqual(response.status_code, 400)

    def test_limit_order_stays_open_and_can_be_canceled(self):
        connection = create_broker_connection(
            workspace=self.workspace,
            name="Sim",
            provider="simulated",
            actor=self.user,
        )
        instrument = make_instrument()
        add_candle(instrument, close="100")
        response = self.client.post(
            self.broker_url(f"{connection.id}/orders/"),
            {
                "instrument_id": str(instrument.id),
                "side": "buy",
                "order_type": "limit",
                "quantity": "1",
                "limit_price": "90",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "submitted")
        order_id = response.json()["id"]
        response = self.client.post(
            self.broker_url(f"{connection.id}/orders/{order_id}/cancel/")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "canceled")

    def test_cross_workspace_and_missing_connection_return_404(self):
        other = create_workspace(name="Other", owner=self.user)
        connection = create_broker_connection(
            workspace=other, name="Other sim", provider="simulated", actor=self.user
        )
        response = self.client.get(
            f"/api/v1/workspaces/{other.id}/brokers/{connection.id}/account/"
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.broker_url(f"{connection.id}/account/"))
        self.assertEqual(response.status_code, 404)


class LiveTradingGuardTests(BrokerTestCase):
    @override_settings(ALLOW_LIVE_TRADING=False)
    def test_live_connection_is_blocked_by_default(self):
        response = self.client.post(
            self.broker_url(),
            {"name": "Live", "provider": "simulated", "mode": "live"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(BrokerConnection.objects.exists())

    @override_settings(ALLOW_LIVE_TRADING=True)
    def test_live_order_is_blocked_when_guard_is_off(self):
        connection = create_broker_connection(
            workspace=self.workspace,
            name="Live",
            provider="simulated",
            mode="live",
            actor=self.user,
        )
        instrument = make_instrument()
        add_candle(instrument, close="100")
        with override_settings(ALLOW_LIVE_TRADING=False):
            with self.assertRaises(ValidationError):
                place_broker_order(
                    connection=connection,
                    instrument=instrument,
                    symbol="BTCUSDT",
                    side="buy",
                    order_type="market",
                    quantity="1",
                    actor=self.user,
                )

    def test_credentials_are_encrypted_and_not_returned(self):
        connection = create_broker_connection(
            workspace=self.workspace,
            name="Alpaca",
            provider="alpaca",
            credentials={"api_key": "key-123", "api_secret": "secret-456"},
            actor=self.user,
        )
        self.assertNotIn("secret-456", connection.encrypted_credentials)
        self.assertEqual(
            decrypt_credentials(connection.encrypted_credentials),
            {"api_key": "key-123", "api_secret": "secret-456"},
        )
        response = self.client.get(self.broker_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("secret-456", response.content.decode())
        self.assertNotIn("api_secret", response.content.decode())


class AlpacaAdapterTests(BrokerTestCase):
    def make_connection(self, mode="paper"):
        return create_broker_connection(
            workspace=self.workspace,
            name=f"Alpaca {mode}",
            provider="alpaca",
            mode=mode,
            credentials={"api_key": "key-123", "api_secret": "secret-456"},
            actor=self.user,
        )

    @override_settings(ALLOW_LIVE_TRADING=True)
    def test_paper_and_live_use_different_default_base_urls(self):
        paper = get_adapter(self.make_connection("paper"))
        live = get_adapter(self.make_connection("live"))
        self.assertEqual(paper.base_url, "https://paper-api.alpaca.markets")
        self.assertEqual(live.base_url, "https://api.alpaca.markets")

    @patch("apps.brokers.services.get_adapter")
    def test_timeout_recovery_updates_order_instead_of_rejecting(self, mock_get_adapter):
        connection = self.make_connection()
        mock_adapter = mock_get_adapter.return_value
        mock_adapter.submit_order.side_effect = BrokerError("timeout")
        mock_adapter.list_positions.return_value = []
        mock_adapter.get_latest_price.return_value = None
        mock_adapter.get_order_by_client_order_id.return_value = {
            "broker_order_id": "broker-1",
            "status": "filled",
            "filled_quantity": Decimal("1"),
            "filled_price": Decimal("100"),
        }
        # Pre-trade check: buying power sufficient.
        mock_adapter.get_account.return_value = {
            "buying_power": "2000",
            "cash": "1000",
            "equity": "1000",
            "currency": "USD",
            "status": "ACTIVE",
        }
        order = place_broker_order(
            connection=connection,
            symbol="AAPL",
            side="buy",
            order_type="market",
            quantity="1",
            client_order_id="cid-1",
            actor=self.user,
        )
        self.assertEqual(order.status, "filled")
        self.assertEqual(order.broker_order_id, "broker-1")
        self.assertEqual(order.filled_quantity, Decimal("1"))

    def test_account_and_order_mapping(self):
        connection = self.make_connection()
        responses = [
            FakeResponse({"id": "acct", "status": "ACTIVE"}),
            FakeResponse(
                {
                    "id": "acct",
                    "cash": "1000",
                    "equity": "1000",
                    "buying_power": "2000",
                    "currency": "USD",
                    "status": "ACTIVE",
                }
            ),
            FakeResponse([]),
            # Pre-trade check reads buying power before the order is sent.
            FakeResponse(
                {
                    "id": "acct",
                    "cash": "1000",
                    "equity": "1000",
                    "buying_power": "2000",
                    "currency": "USD",
                    "status": "ACTIVE",
                }
            ),
            # Market data lookup for the estimated price (empty -> fall back).
            FakeResponse({}),
            FakeResponse(
                {
                    "id": "order-1",
                    "status": "filled",
                    "filled_qty": "1",
                    "filled_avg_price": "123.45",
                }
            ),
        ]
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            side_effect=responses,
        ):
            adapter = get_adapter(connection)
            self.assertIn("ACTIVE", adapter.verify()["message"])
            snapshot = broker_account_snapshot(connection)
            self.assertEqual(snapshot["account"]["buying_power"], "2000")
            order = place_broker_order(
                connection=connection,
                symbol="AAPL",
                side="buy",
                order_type="market",
                quantity="1",
                actor=self.user,
            )
        self.assertEqual(order.status, "filled")
        self.assertEqual(order.broker_order_id, "order-1")
        self.assertEqual(order.filled_price, Decimal("123.45"))

    def test_broker_error_marks_order_rejected(self):
        connection = self.make_connection()
        with patch.object(
            AlpacaBrokerAdapter,
            "submit_order",
            side_effect=BrokerError("Alpaca returned 422."),
        ):
            with self.assertRaises(ValidationError):
                place_broker_order(
                    connection=connection,
                    symbol="AAPL",
                    side="buy",
                    order_type="market",
                    quantity="1",
                    actor=self.user,
                )
        order = BrokerOrder.objects.get()
        self.assertEqual(order.status, "rejected")
        self.assertIn("422", order.error)


class BrokerStrategyLinkTests(BrokerTestCase):
    def setUp(self):
        super().setUp()
        from apps.strategies.services import add_strategy_version, create_strategy

        self.connection = create_broker_connection(
            workspace=self.workspace,
            name="Sim broker",
            provider=BrokerConnection.PROVIDER_SIMULATED,
            mode=BrokerConnection.MODE_PAPER,
            base_url="",
            credentials={"starting_cash": "50000"},
            actor=self.user,
        )
        self.instrument = make_instrument()
        for hour, price in ((0, "100"), (1, "101"), (2, "102")):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=utc(hour=hour),
                open=Decimal(price),
                high=Decimal(price),
                low=Decimal(price),
                close=Decimal(price),
                volume=Decimal("1"),
            )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.user
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.user,
        )

    def add_hour(self, hour, price):
        value = Decimal(str(price))
        return Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=utc(hour=hour),
            open=value,
            high=value,
            low=value,
            close=value,
            volume=Decimal("1"),
        )

    def link_url(self, suffix=""):
        return self.broker_url(f"{self.connection.id}/strategies/{suffix}")

    def test_api_create_list_toggle_and_delete(self):
        payload = {
            "strategy_version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "quantity": "2",
        }
        response = self.client.post(self.link_url(), payload, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["symbol"], "BTCUSDT")
        self.assertEqual(data["strategy_name"], "Momentum")
        self.assertEqual(data["last_candle_at"], "2025-03-10T02:00:00Z")
        self.assertTrue(data["is_active"])
        self.assertNotIn("processing_candle_at", data)

        duplicate = self.client.post(self.link_url(), payload, format="json")
        self.assertEqual(duplicate.status_code, 400)

        listing = self.client.get(self.link_url())
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()), 1)

        link_id = data["id"]
        patch = self.client.patch(
            self.link_url(f"{link_id}/"), {"is_active": False}, format="json"
        )
        self.assertEqual(patch.status_code, 200)
        self.assertFalse(patch.json()["is_active"])
        delete = self.client.delete(self.link_url(f"{link_id}/"))
        self.assertEqual(delete.status_code, 204)
        self.assertEqual(self.client.get(self.link_url()).json(), [])

    def test_new_candle_buys_then_flattens_position(self):
        from apps.brokers.services import create_broker_strategy_link, process_broker_strategy_links
        from apps.strategies.runner import FakeStrategyRunner

        link = create_broker_strategy_link(
            connection=self.connection,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("2"),
            actor=self.user,
        )
        self.add_hour(3, "103")
        processed = process_broker_strategy_links(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[utc(hour=3)],
            runner=FakeStrategyRunner(signals=[1] * 4),
        )
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        self.assertEqual(link.last_candle_at, utc(hour=3))
        order = BrokerOrder.objects.get(connection=self.connection)
        self.assertEqual(order.side, "buy")
        self.assertEqual(order.status, "filled")
        self.assertEqual(order.filled_quantity, Decimal("2"))
        self.assertEqual(order.filled_price, Decimal("103"))

        self.add_hour(4, "104")
        processed = process_broker_strategy_links(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[utc(hour=4)],
            runner=FakeStrategyRunner(signals=[0] * 5),
        )
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_signal, 0)
        self.assertEqual(BrokerOrder.objects.filter(connection=self.connection).count(), 2)
        last_order = BrokerOrder.objects.filter(connection=self.connection).order_by("-created_at").first()
        self.assertEqual(last_order.side, "sell")
        snapshot = broker_account_snapshot(self.connection)
        self.assertEqual(snapshot["positions"], [])

    def test_live_guard_and_sandbox_failure_record_errors(self):
        from apps.brokers.services import create_broker_strategy_link, process_broker_strategy_links
        from apps.strategies.runner import FakeStrategyRunner, StrategySandboxError

        link = create_broker_strategy_link(
            connection=self.connection,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            actor=self.user,
        )
        self.add_hour(3, "103")
        processed = process_broker_strategy_links(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[utc(hour=3)],
            runner=FakeStrategyRunner(error=StrategySandboxError("boom")),
        )
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_error, "The strategy sandbox failed.")
        self.assertEqual(link.last_candle_at, utc(hour=3))
        self.assertEqual(BrokerOrder.objects.count(), 0)

        self.add_hour(4, "104")
        BrokerConnection.objects.filter(pk=self.connection.pk).update(mode="live")
        self.connection.refresh_from_db()
        process_broker_strategy_links(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[utc(hour=4)],
            runner=FakeStrategyRunner(signals=[1] * 5),
        )
        link.refresh_from_db()
        self.assertIn("Live trading is disabled", link.last_error)
        self.assertEqual(BrokerOrder.objects.count(), 0)


class BrokerOrderIdempotencyTests(BrokerTestCase):
    def setUp(self):
        super().setUp()
        self.instrument = make_instrument()
        add_candle(self.instrument, close="100")
        response = self.client.post(
            self.broker_url(),
            {
                "name": "Sim broker",
                "provider": "simulated",
                "mode": "paper",
                "credentials": {"starting_cash": "50000"},
            },
            format="json",
        )
        self.connection_id = response.json()["id"]
        self.orders_url = self.broker_url(f"{self.connection_id}/orders/")

    def order_payload(self, **overrides):
        payload = {
            "instrument_id": str(self.instrument.id),
            "side": "buy",
            "order_type": "market",
            "quantity": "2",
            "client_order_id": "desk-order-1",
        }
        payload.update(overrides)
        return payload

    def test_repeated_client_order_id_returns_original_order(self):
        first = self.client.post(
            self.orders_url, self.order_payload(), format="json"
        )
        self.assertEqual(first.status_code, 201)
        self.assertFalse(first.json()["replayed"])
        self.assertEqual(first.json()["client_order_id"], "desk-order-1")
        second = self.client.post(
            self.orders_url, self.order_payload(), format="json"
        )
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["replayed"])
        self.assertEqual(second.json()["id"], first.json()["id"])
        self.assertEqual(BrokerOrder.objects.count(), 1)
        account = self.client.get(self.broker_url(f"{self.connection_id}/account/"))
        self.assertEqual(account.json()["account"]["cash"], "49800.00")

    def test_no_client_order_id_and_other_keys_create_new_orders(self):
        first = self.client.post(
            self.orders_url, self.order_payload(client_order_id="key-a"), format="json"
        )
        other = self.client.post(
            self.orders_url, self.order_payload(client_order_id="key-b"), format="json"
        )
        unkeyed = self.client.post(
            self.orders_url,
            self.order_payload(client_order_id=""),
            format="json",
        )
        unkeyed_again = self.client.post(
            self.orders_url,
            self.order_payload(client_order_id=""),
            format="json",
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(other.status_code, 201)
        self.assertEqual(unkeyed.status_code, 201)
        self.assertEqual(unkeyed_again.status_code, 201)
        self.assertEqual(BrokerOrder.objects.count(), 4)
        too_long = self.client.post(
            self.orders_url,
            self.order_payload(client_order_id="x" * 121),
            format="json",
        )
        self.assertEqual(too_long.status_code, 400)

    def test_same_key_on_another_connection_is_separate(self):
        first = self.client.post(
            self.orders_url, self.order_payload(), format="json"
        )
        response = self.client.post(
            self.broker_url(),
            {
                "name": "Second broker",
                "provider": "simulated",
                "mode": "paper",
                "credentials": {"starting_cash": "50000"},
            },
            format="json",
        )
        other_connection = response.json()["id"]
        other = self.client.post(
            self.broker_url(f"{other_connection}/orders/"),
            self.order_payload(),
            format="json",
        )
        self.assertEqual(other.status_code, 201)
        self.assertNotEqual(other.json()["id"], first.json()["id"])
        self.assertEqual(BrokerOrder.objects.count(), 2)
