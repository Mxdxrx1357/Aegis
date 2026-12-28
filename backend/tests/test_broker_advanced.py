"""Tests for broker routing, order checks, live approval, streaming and ops."""

import io
import json
import urllib.error
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.brokers.adapters import (
    BinanceBrokerAdapter,
    BrokerError,
    InteractiveBrokersAdapter,
    MT5BridgeAdapter,
    get_adapter,
)
from apps.brokers.broker_ops import (
    acknowledge_incident,
    monitor_broker_connections,
    reconcile_broker_connection,
    resolve_incident,
    sync_broker_orders,
)
from apps.brokers.crypto import decrypt_credentials, encrypt_credentials, rotate_token
from apps.brokers.models import (
    BrokerConnection,
    BrokerIncident,
    BrokerOrder,
    BrokerReconciliationReport,
)
from apps.brokers.services import (
    create_broker_connection,
    create_broker_strategy_link,
    place_broker_order,
)
from apps.brokers.stream import broker_stream_events
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperAccount, PaperStrategyLink
from apps.paper_trading.services import create_strategy_link, process_new_candles
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Alert
from apps.workspaces.services import create_workspace

PASSWORD = "Vault-9-River-2026!"


def utc(hour=12, day=10):
    return datetime(2025, 3, day, hour, tzinfo=dt_timezone.utc)


def make_instrument(symbol="BTCUSDT", market=Instrument.Market.CRYPTO, **extra):
    defaults = {
        "symbol": symbol,
        "name": symbol,
        "market": market,
        "exchange": "BINANCE" if market == Instrument.Market.CRYPTO else "NASDAQ",
        "base_currency": symbol[:3],
        "quote_currency": "USD",
        **extra,
    }
    return Instrument.objects.create(**defaults)


def add_candle(instrument, close="100", hour=12):
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=utc(hour=hour),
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


class BrokerBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password=PASSWORD)
        self.second = User.objects.create_user(email="second@example.com", password=PASSWORD)
        self.workspace = create_workspace(name="Desk", owner=self.user)
        from apps.workspaces.models import Membership

        Membership.objects.create(workspace=self.workspace, user=self.second, role="admin")
        self.client = APIClient()
        self.client.force_login(self.user)

    def url(self, suffix=""):
        return f"/api/v1/workspaces/{self.workspace.id}/brokers/{suffix}"

    def sim(self, mode="paper", **extra):
        return create_broker_connection(
            workspace=self.workspace,
            name=f"Sim {mode}",
            provider="simulated",
            mode=mode,
            credentials={"starting_cash": "1000"},
            actor=self.user,
            **extra,
        )


class OrderCheckTests(BrokerBase):
    def test_symbol_mapping_is_used_for_broker_order(self):
        connection = self.sim()
        connection.symbol_map = {"AAPL": "AAPL.US"}
        connection.save()
        instrument = make_instrument("AAPL", Instrument.Market.EQUITY)
        add_candle(instrument, close="100")
        with override_settings(BROKER_ENFORCE_TRADING_HOURS=False):
            order = place_broker_order(
                connection=connection,
                instrument=instrument,
                symbol="AAPL",
                side="buy",
                order_type="market",
                quantity="1",
                actor=self.user,
            )
        self.assertEqual(order.broker_symbol, "AAPL.US")
        self.assertEqual(order.symbol, "AAPL")

    def test_buying_power_is_checked(self):
        connection = self.sim()
        instrument = make_instrument()
        add_candle(instrument, close="100")
        with self.assertRaises(ValidationError) as ctx:
            place_broker_order(
                connection=connection,
                instrument=instrument,
                symbol="BTCUSDT",
                side="buy",
                order_type="market",
                quantity="20",  # 2000 > 1000 cash
                actor=self.user,
            )
        self.assertIn("buying power", str(ctx.exception).lower())
        self.assertEqual(BrokerOrder.objects.count(), 0)

    def test_minimum_notional_is_checked(self):
        connection = self.sim()
        instrument = make_instrument()
        add_candle(instrument, close="1")
        with override_settings(
            BROKER_MIN_ORDER_NOTIONAL={"simulated": 50.0},
            BROKER_MIN_ORDER_QUANTITY={"simulated": 0.0},
        ):
            with self.assertRaises(ValidationError) as ctx:
                place_broker_order(
                    connection=connection,
                    instrument=instrument,
                    symbol="BTCUSDT",
                    side="buy",
                    order_type="market",
                    quantity="1",
                    actor=self.user,
                )
        self.assertIn("below the simulated minimum", str(ctx.exception))

    def test_trading_hours_block_closed_equity_market(self):
        connection = self.sim()
        instrument = make_instrument(
            "AAPL",
            Instrument.Market.EQUITY,
            timezone="America/New_York",
            metadata={"session_open": "09:30", "session_close": "16:00"},
        )
        add_candle(instrument, close="100")
        # 2025-03-10 is a Monday. 12:00 UTC is 08:00 in New York: closed.
        with self.assertRaises(ValidationError) as ctx:
            place_broker_order(
                connection=connection,
                instrument=instrument,
                symbol="AAPL",
                side="buy",
                order_type="market",
                quantity="1",
                actor=self.user,
                now=utc(12),
            )
        self.assertIn("market is closed", str(ctx.exception))

    def test_lot_size_is_checked(self):
        connection = self.sim()
        instrument = make_instrument(lot_size=Decimal("0.5"))
        add_candle(instrument, close="100")
        with self.assertRaises(ValidationError) as ctx:
            place_broker_order(
                connection=connection,
                instrument=instrument,
                symbol="BTCUSDT",
                side="buy",
                order_type="market",
                quantity="1.25",
                actor=self.user,
            )
        self.assertIn("lot size", str(ctx.exception))


class CredentialSecurityTests(BrokerBase):
    def test_withdrawal_permission_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            create_broker_connection(
                workspace=self.workspace,
                name="Bad",
                provider="alpaca",
                credentials={
                    "api_key": "k",
                    "api_secret": "s",
                    "withdraw": True,
                },
                actor=self.user,
            )
        self.assertIn("trade-only", str(ctx.exception))

    @override_settings(BROKER_ENCRYPTION_KEYS="new-key,old-key")
    def test_key_rotation_decrypts_old_and_rotates_to_new(self):
        with override_settings(BROKER_ENCRYPTION_KEYS="old-key"):
            old_token = encrypt_credentials({"api_key": "a", "api_secret": "b"})
        self.assertEqual(
            decrypt_credentials(old_token), {"api_key": "a", "api_secret": "b"}
        )
        rotated, changed = rotate_token(old_token)
        self.assertTrue(changed)
        self.assertNotEqual(rotated, old_token)
        self.assertEqual(
            decrypt_credentials(rotated), {"api_key": "a", "api_secret": "b"}
        )
        with override_settings(BROKER_ENCRYPTION_KEYS="new-key"):
            self.assertEqual(
                decrypt_credentials(rotated), {"api_key": "a", "api_secret": "b"}
            )
            self.assertEqual(decrypt_credentials(old_token), {})

    @override_settings(ALLOW_LIVE_TRADING=True, BROKER_REQUIRE_LIVE_APPROVAL=True)
    def test_live_mode_needs_two_person_approval(self):
        connection = create_broker_connection(
            workspace=self.workspace,
            name="Live",
            provider="simulated",
            mode="live",
            credentials={"starting_cash": "1000"},
            actor=self.user,
        )
        self.assertEqual(connection.live_approval_status, "pending")
        instrument = make_instrument()
        add_candle(instrument, close="100")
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
        # The requester cannot approve their own live mode.
        response = self.client.post(
            self.url(f"{connection.id}/live-approval/approve/"),
            {"accept_risk": True},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        second_client = APIClient()
        second_client.force_login(self.second)
        response = second_client.post(
            self.url(f"{connection.id}/live-approval/approve/"),
            {"accept_risk": True},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["live_approval_status"], "approved")
        connection.refresh_from_db()
        order = place_broker_order(
            connection=connection,
            instrument=instrument,
            symbol="BTCUSDT",
            side="buy",
            order_type="market",
            quantity="1",
            actor=self.second,
            confirm=True,
        )
        self.assertEqual(order.status, "filled")


class NewProviderAdapterTests(BrokerBase):
    def make(self, provider, credentials=None, base_url=""):
        return create_broker_connection(
            workspace=self.workspace,
            name=provider,
            provider=provider,
            mode="paper",
            base_url=base_url,
            credentials=credentials or {},
            actor=self.user,
        )

    def test_binance_adapter_signs_requests_and_maps_account(self):
        connection = self.make(
            "binance", {"api_key": "key", "api_secret": "secret"}
        )
        adapter = get_adapter(connection)
        self.assertIsInstance(adapter, BinanceBrokerAdapter)
        account = {
            "accountType": "SPOT",
            "balances": [
                {"asset": "USDT", "free": "500", "locked": "0"},
                {"asset": "BTC", "free": "0.1", "locked": "0"},
            ],
        }
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            return_value=FakeResponse(account),
        ) as mocked:
            self.assertIn("Binance", adapter.verify()["message"])
            snapshot = adapter.get_account()
        request = mocked.call_args.args[0]
        self.assertIn("signature=", request.full_url)
        self.assertIn("timestamp=", request.full_url)
        self.assertEqual(snapshot["cash"], "500.00")

    def test_binance_adapter_explains_http_451_region_block(self):
        connection = self.make(
            "binance", {"api_key": "key", "api_secret": "secret"}
        )
        adapter = get_adapter(connection)
        error = urllib.error.HTTPError(
            "https://api.binance.com/api/v3/account",
            451,
            "Unavailable For Legal Reasons",
            None,
            io.BytesIO(b""),
        )
        with patch("apps.brokers.adapters.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(BrokerError) as raised:
                adapter.verify()
        message = str(raised.exception)
        self.assertIn("451", message)
        self.assertIn("not available from this server's location", message)

    def test_interactive_brokers_adapter_maps_ledger_and_positions(self):
        connection = self.make(
            "interactive_brokers",
            {"account_id": "U123", "token": "tok"},
            base_url="https://ibkr.local/v1/api",
        )
        adapter = get_adapter(connection)
        self.assertIsInstance(adapter, InteractiveBrokersAdapter)
        responses = [
            FakeResponse({"authenticated": True}),
            FakeResponse(
                {
                    "BASE": {
                        "cashbalance": 1000,
                        "netliquidatingvalue": 1200,
                        "buyingpower": 2000,
                        "currency": "USD",
                    }
                }
            ),
            FakeResponse([{"contractDesc": "AAPL", "position": 2, "avgPrice": 10}]),
        ]
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen", side_effect=responses
        ):
            self.assertIn("Interactive Brokers", adapter.verify()["message"])
            self.assertEqual(adapter.get_account()["buying_power"], "2000.00")
            positions = adapter.list_positions()
        self.assertEqual(positions[0]["symbol"], "AAPL")
        self.assertEqual(positions[0]["qty"], "2")

    def test_alpaca_binance_ibkr_and_mt5_get_order_map_status(self):
        alpaca = get_adapter(
            self.make("alpaca", {"api_key": "k", "api_secret": "s"})
        )
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            return_value=FakeResponse(
                {
                    "id": "o1",
                    "status": "filled",
                    "filled_qty": "2",
                    "filled_avg_price": "12.5",
                }
            ),
        ):
            result = alpaca.get_order("o1")
        self.assertEqual(result["status"], "filled")
        self.assertEqual(result["filled_quantity"], Decimal("2"))
        self.assertEqual(result["filled_price"], Decimal("12.5"))

        binance = get_adapter(
            self.make("binance", {"api_key": "k", "api_secret": "s"})
        )
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            return_value=FakeResponse(
                {
                    "orderId": 9,
                    "status": "FILLED",
                    "executedQty": "2",
                    "cummulativeQuoteQty": "25",
                }
            ),
        ):
            result = binance.get_order("9", symbol="BTCUSDT")
        self.assertEqual(result["status"], "filled")
        self.assertEqual(result["filled_price"], Decimal("12.5"))

        ibkr = get_adapter(
            self.make(
                "interactive_brokers",
                {"account_id": "U1"},
                base_url="https://ibkr.local/v1/api",
            )
        )
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            return_value=FakeResponse(
                {
                    "order_status": "Filled",
                    "filledQuantity": "3",
                    "averagePrice": "11",
                }
            ),
        ):
            result = ibkr.get_order("55")
        self.assertEqual(result["status"], "filled")
        self.assertEqual(result["filled_quantity"], Decimal("3"))

        mt5 = get_adapter(
            self.make("mt5_bridge", {"token": "t"}, base_url="https://mt5.local")
        )
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen",
            return_value=FakeResponse(
                {
                    "id": "m1",
                    "status": "canceled",
                    "filled_quantity": "0",
                }
            ),
        ):
            result = mt5.get_order("m1", symbol="BTCUSDT")
        self.assertEqual(result["status"], "canceled")

    def test_mt5_bridge_adapter_requires_url_and_maps_order(self):
        with self.assertRaises(ValidationError):
            self.make("mt5_bridge", {"token": "t"})
        connection = self.make(
            "mt5_bridge", {"token": "t"}, base_url="https://mt5.local"
        )
        adapter = get_adapter(connection)
        self.assertIsInstance(adapter, MT5BridgeAdapter)
        add_candle(make_instrument(), close="100")
        responses = [
            FakeResponse({"id": "1", "cash": "500", "equity": "500", "buying_power": "500"}),
            FakeResponse({"id": "bridge-1", "status": "filled", "filled_quantity": "1", "filled_price": "100"}),
        ]
        with patch(
            "apps.brokers.adapters.urllib.request.urlopen", side_effect=responses
        ):
            order = place_broker_order(
                connection=connection,
                instrument=Instrument.objects.get(symbol="BTCUSDT"),
                symbol="BTCUSDT",
                side="buy",
                order_type="market",
                quantity="1",
                actor=self.user,
            )
        self.assertEqual(order.broker_order_id, "bridge-1")
        self.assertEqual(order.status, "filled")


class RoutedPaperLinkTests(BrokerBase):
    def test_paper_link_routes_orders_to_broker_connection(self):
        connection = self.sim()
        instrument = make_instrument()
        for hour, price in ((0, "100"), (1, "101")):
            add_candle(instrument, close=price, hour=hour)
        account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Paper",
            initial_cash=Decimal("10000"),
            cash=Decimal("10000"),
        )
        strategy = create_strategy(
            workspace=self.workspace, name="Long", created_by=self.user
        )
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.user,
        )
        response = self.client.post(
            f"/api/v1/workspaces/{self.workspace.id}/paper/accounts/{account.id}/strategies/",
            {
                "version_id": str(version.id),
                "instrument_id": str(instrument.id),
                "timeframe": "1h",
                "quantity": "2",
                "route": "broker",
                "broker_connection_id": str(connection.id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["route"], "broker")
        link = PaperStrategyLink.objects.get()
        self.assertEqual(link.broker_connection_id, connection.id)
        add_candle(instrument, close="102", hour=2)
        processed = process_new_candles(
            instrument=instrument,
            timeframe="1h",
            timestamps=[utc(hour=2)],
            runner=FakeStrategyRunner(signals=[1] * 3),
        )
        self.assertEqual(processed, 1)
        order = BrokerOrder.objects.get(connection=connection)
        self.assertEqual(order.side, "buy")
        self.assertEqual(order.filled_quantity, Decimal("2"))
        # The paper account itself is not touched by the broker route.
        self.assertEqual(account.orders.count(), 0)

    def test_broker_route_requires_connection_in_same_workspace(self):
        instrument = make_instrument()
        account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Paper",
            initial_cash=Decimal("1000"),
            cash=Decimal("1000"),
        )
        strategy = create_strategy(
            workspace=self.workspace, name="Long", created_by=self.user
        )
        version = add_strategy_version(
            strategy=strategy,
            code="def generate_signals(prices, parameters):\n    return [1]\n",
            parameters={},
            created_by=self.user,
        )
        with self.assertRaises(ValidationError) as ctx:
            create_strategy_link(
                account=account,
                strategy_version=version,
                instrument=instrument,
                timeframe="1h",
                quantity="1",
                route="broker",
                created_by=self.user,
            )
        self.assertIn("broker_connection_id", str(ctx.exception))


class BrokerOperationsTests(BrokerBase):
    class SyncAdapter:
        def __init__(self, result):
            self.result = result

        def get_order(self, broker_order_id, symbol=None):
            return self.result

    def open_order(self, connection):
        from django.utils import timezone

        return BrokerOrder.objects.create(
            connection=connection,
            symbol="BTCUSDT",
            broker_symbol="BTCUSDT",
            side="buy",
            order_type="limit",
            quantity=Decimal("1"),
            limit_price=Decimal("90"),
            status=BrokerOrder.STATUS_SUBMITTED,
            broker_order_id="broker-open-1",
            submitted_at=timezone.now(),
        )

    def test_order_sync_stores_broker_fill_and_audit(self):
        connection = self.sim()
        order = self.open_order(connection)
        adapter = self.SyncAdapter(
            {
                "broker_order_id": "broker-open-1",
                "status": "filled",
                "filled_quantity": Decimal("1"),
                "filled_price": Decimal("100"),
            }
        )
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            stats = sync_broker_orders(connection, actor=self.user)
        self.assertEqual(stats, {"checked": 1, "updated": 1, "errors": 0})
        order.refresh_from_db()
        self.assertEqual(order.status, BrokerOrder.STATUS_FILLED)
        self.assertEqual(order.filled_quantity, Decimal("1"))
        self.assertEqual(order.filled_price, Decimal("100"))
        self.assertIsNotNone(order.filled_at)

    def test_order_sync_endpoint_updates_orders(self):
        connection = self.sim()
        order = self.open_order(connection)
        adapter = self.SyncAdapter(
            {
                "broker_order_id": "broker-open-1",
                "status": "filled",
                "filled_quantity": Decimal("1"),
                "filled_price": Decimal("101"),
            }
        )
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            response = self.client.post(
                self.url(f"{connection.id}/orders/sync/")
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["updated"], 1)
        order.refresh_from_db()
        self.assertEqual(order.status, "filled")
        self.assertEqual(order.filled_price, Decimal("101"))

    def test_reconciliation_syncs_open_orders_before_compare(self):
        connection = self.sim()
        order = self.open_order(connection)

        class ReconcileAdapter(self.SyncAdapter):
            def get_account(self):
                return {"cash": "900", "equity": "1000", "buying_power": "900"}

            def list_positions(self):
                return [{"symbol": "BTCUSDT", "qty": "1"}]

        adapter = ReconcileAdapter(
            {
                "broker_order_id": "broker-open-1",
                "status": "filled",
                "filled_quantity": Decimal("1"),
                "filled_price": Decimal("100"),
            }
        )
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            report = reconcile_broker_connection(connection, actor=self.user)
        order.refresh_from_db()
        self.assertEqual(order.status, "filled")
        self.assertEqual(report.status, BrokerReconciliationReport.STATUS_OK)
        self.assertEqual(report.summary["orders_synced"]["updated"], 1)

    def test_reconciliation_matches_and_detects_mismatch(self):
        connection = self.sim()
        instrument = make_instrument()
        add_candle(instrument, close="100")
        place_broker_order(
            connection=connection,
            instrument=instrument,
            symbol="BTCUSDT",
            side="buy",
            order_type="market",
            quantity="1",
            actor=self.user,
        )
        report = reconcile_broker_connection(connection, actor=self.user)
        self.assertEqual(report.status, BrokerReconciliationReport.STATUS_OK)
        self.assertEqual(report.mismatch_count, 0)

        # Simulate a broker position that local orders do not know about.
        adapter = type(
            "Adapter",
            (),
            {
                "get_account": lambda self: {"cash": "0", "equity": "0", "buying_power": "0"},
                "list_positions": lambda self: [
                    {"symbol": "ETHUSDT", "qty": "5"}
                ],
            },
        )()
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            report = reconcile_broker_connection(connection, actor=self.user)
        self.assertEqual(report.status, BrokerReconciliationReport.STATUS_MISMATCH)
        self.assertEqual(report.mismatch_count, 2)
        self.assertTrue(
            BrokerIncident.objects.filter(
                connection=connection, kind="reconciliation_mismatch"
            ).exists()
        )
        self.assertTrue(
            Alert.objects.filter(kind="broker_reconciliation", is_resolved=False).exists()
        )

    def test_reconciliation_auto_fix_cancels_stale_and_missing_id_orders(self):
        from datetime import timedelta

        from django.utils import timezone

        connection = self.sim()
        stale = self.open_order(connection)
        stale.submitted_at = timezone.now() - timedelta(minutes=10)
        stale.save(update_fields=["submitted_at"])
        missing = BrokerOrder.objects.create(
            connection=connection,
            symbol="BTCUSDT",
            broker_symbol="BTCUSDT",
            side="buy",
            order_type="market",
            quantity=Decimal("1"),
            status=BrokerOrder.STATUS_SUBMITTED,
            broker_order_id="",
            submitted_at=timezone.now(),
        )

        class AutoFixAdapter(self.SyncAdapter):
            def __init__(self):
                super().__init__({"status": "submitted"})
                self.canceled = []

            def cancel_order(self, broker_order_id, symbol=None):
                self.canceled.append(broker_order_id)
                return {"status": "canceled"}

            def get_account(self):
                return {"cash": "0", "equity": "0", "buying_power": "0"}

            def list_positions(self):
                return []

        adapter = AutoFixAdapter()
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            report = reconcile_broker_connection(
                connection, actor=self.user, auto_fix=True
            )
        stale.refresh_from_db()
        missing.refresh_from_db()
        self.assertEqual(stale.status, BrokerOrder.STATUS_CANCELED)
        self.assertEqual(missing.status, BrokerOrder.STATUS_CANCELED)
        self.assertEqual(report.summary["auto_fixed"], 2)
        self.assertEqual(adapter.canceled, ["broker-open-1"])

    def test_reconciliation_dry_run_does_not_cancel(self):
        from datetime import timedelta

        from django.utils import timezone

        connection = self.sim()
        stale = self.open_order(connection)
        stale.submitted_at = timezone.now() - timedelta(minutes=10)
        stale.save(update_fields=["submitted_at"])

        class DryRunAdapter(self.SyncAdapter):
            def __init__(self):
                super().__init__({"status": "submitted"})
                self.canceled = []

            def cancel_order(self, broker_order_id, symbol=None):
                self.canceled.append(broker_order_id)
                return {"status": "canceled"}

            def get_account(self):
                return {"cash": "0", "equity": "0", "buying_power": "0"}

            def list_positions(self):
                return []

        adapter = DryRunAdapter()
        with patch("apps.brokers.broker_ops.get_adapter", return_value=adapter):
            report = reconcile_broker_connection(
                connection, actor=self.user, auto_fix=True, dry_run=True
            )
        stale.refresh_from_db()
        self.assertEqual(stale.status, BrokerOrder.STATUS_SUBMITTED)
        self.assertEqual(adapter.canceled, [])
        self.assertEqual(report.summary.get("auto_fixed"), 0)

    def test_monitor_opens_incident_and_alert_on_failure(self):
        connection = self.sim()
        with patch("apps.brokers.services.get_adapter") as mocked:
            mocked.return_value.verify.side_effect = BrokerError("down")
            results = monitor_broker_connections()
        self.assertEqual(results["failed"], 1)
        connection.refresh_from_db()
        self.assertEqual(connection.status, "error")
        incident = BrokerIncident.objects.get(connection=connection)
        self.assertEqual(incident.kind, "connection_error")
        self.assertTrue(Alert.objects.filter(kind="broker_health").exists())

        acknowledge_incident(incident, actor=self.second)
        incident.refresh_from_db()
        self.assertEqual(incident.status, "acknowledged")
        resolve_incident(incident, actor=self.second)
        incident.refresh_from_db()
        self.assertEqual(incident.status, "resolved")

    def test_stream_emits_snapshot_event(self):
        connection = self.sim()
        chunks = list(
            broker_stream_events(
                connection,
                max_events=1,
                poll_interval=0,
                heartbeat_every=1000,
                sleep=lambda _: None,
            )
        )
        self.assertEqual(len(chunks), 1)
        self.assertIn("event: snapshot", chunks[0])
        payload = json.loads(chunks[0].split("data: ", 1)[1])
        self.assertIn("snapshot", payload)
        self.assertIn("orders", payload)

        response = self.client.get(
            self.url(f"{connection.id}/stream/?max_events=1")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/event-stream"))
        body = b"".join(response.streaming_content)
        self.assertIn(b"event: snapshot", body)
