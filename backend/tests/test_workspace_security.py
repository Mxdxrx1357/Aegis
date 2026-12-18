"""Negative security matrix for workspace-scoped endpoints.

A user who is not a member of a workspace gets 404 on every workspace
endpoint. Viewers can read, and get 403 on every write action. Shared market
data stays readable by any signed-in user.
"""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.backtesting.services import create_backtest_run
from apps.markets.models import Candle, Instrument
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    place_order,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import Membership
from apps.workspaces.services import add_member, create_workspace

MOMENTUM_CODE = (
    "def generate_signals(prices, parameters):\n"
    "    return [0] * len(prices)\n"
)


class WorkspaceSecurityMatrixTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", password="x")
        self.viewer = User.objects.create_user(email="viewer@example.com", password="x")
        self.outsider = User.objects.create_user(email="outsider@example.com", password="x")
        self.workspace = create_workspace(name="Secure Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)

        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = timezone.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=5)
        for index in range(4):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=start + timedelta(hours=index),
                open=Decimal("100"),
                high=Decimal("102"),
                low=Decimal("99"),
                close=Decimal("101"),
                volume=Decimal("1"),
            )

        self.strategy = create_strategy(
            workspace=self.workspace, name="Secure Strategy", created_by=self.owner
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code=MOMENTUM_CODE,
            created_by=self.owner,
        )
        self.account = create_account(
            workspace=self.workspace, name="Secured Account", created_by=self.owner
        )
        self.order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("0.1"),
            created_by=self.owner,
        )
        self.pending_order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("0.1"),
            order_type="limit",
            limit_price=Decimal("1"),
            created_by=self.owner,
        )
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("0.01"),
            created_by=self.owner,
        )
        self.run = create_backtest_run(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=start,
            end=start + timedelta(hours=3),
            created_by=self.owner,
        )

    @property
    def base(self):
        return f"/api/v1/workspaces/{self.workspace.id}"

    def _write_requests(self):
        base = self.base
        return [
            ("post", f"{base}/strategies/", {"name": "Hacked"}),
            (
                "post",
                f"{base}/strategies/{self.strategy.id}/versions/",
                {"code": MOMENTUM_CODE},
            ),
            (
                "post",
                f"{base}/strategies/{self.strategy.id}/versions/{self.version.id}/run/",
                {"prices": [1, 2]},
            ),
            (
                "post",
                f"{base}/backtests/",
                {
                    "strategy_id": str(self.strategy.id),
                    "version_id": str(self.version.id),
                    "instrument_id": str(self.instrument.id),
                    "timeframe": "1h",
                    "start": "2025-01-01T00:00:00Z",
                    "end": "2025-01-02T00:00:00Z",
                },
            ),
            ("post", f"{base}/paper/accounts/", {"name": "Hacked"}),
            ("patch", f"{base}/paper/accounts/{self.account.id}/", {"max_order_value": "1"}),
            ("post", f"{base}/paper/control/", {"auto_trading_paused": True}),
            (
                "post",
                f"{base}/paper/accounts/{self.account.id}/orders/",
                {
                    "instrument_id": str(self.instrument.id),
                    "side": "buy",
                    "quantity": "0.01",
                },
            ),
            (
                "post",
                f"{base}/paper/accounts/{self.account.id}/orders/{self.pending_order.id}/cancel/",
                {},
            ),
            (
                "post",
                f"{base}/paper/accounts/{self.account.id}/strategies/",
                {
                    "version_id": str(self.version.id),
                    "instrument_id": str(self.instrument.id),
                    "timeframe": "1d",
                    "quantity": "0.01",
                },
            ),
            (
                "patch",
                f"{base}/paper/accounts/{self.account.id}/strategies/{self.link.id}/",
                {"is_active": False},
            ),
            (
                "delete",
                f"{base}/paper/accounts/{self.account.id}/strategies/{self.link.id}/",
                None,
            ),
        ]

    def _read_requests(self):
        base = self.base
        return [
            f"{base}/strategies/",
            f"{base}/strategies/{self.strategy.id}/",
            f"{base}/strategies/{self.strategy.id}/versions/",
            f"{base}/strategies/{self.strategy.id}/versions/{self.version.id}/",
            f"{base}/backtests/",
            f"{base}/backtests/{self.run.id}/",
            f"{base}/paper/accounts/",
            f"{base}/paper/accounts/{self.account.id}/",
            f"{base}/paper/control/",
            f"{base}/paper/accounts/{self.account.id}/orders/",
            f"{base}/paper/accounts/{self.account.id}/strategies/",
            f"{base}/paper/accounts/{self.account.id}/strategies/{self.link.id}/",
        ]

    def test_outsider_gets_404_on_every_workspace_read(self):
        self.client.force_login(self.outsider)
        for path in self._read_requests():
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_outsider_gets_404_on_every_workspace_write(self):
        self.client.force_login(self.outsider)
        for method, path, data in self._write_requests():
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(
                    path, data=data, content_type="application/json"
                )
                self.assertEqual(response.status_code, 404)

    def test_viewer_can_read_every_workspace_resource(self):
        self.client.force_login(self.viewer)
        for path in self._read_requests():
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_viewer_gets_403_on_every_workspace_write(self):
        self.client.force_login(self.viewer)
        for method, path, data in self._write_requests():
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(
                    path, data=data, content_type="application/json"
                )
                self.assertEqual(response.status_code, 403)

    def test_anonymous_user_gets_403_on_workspace_endpoints(self):
        for path in self._read_requests():
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (401, 403))

    def test_shared_market_data_is_readable_by_any_signed_in_user(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get("/api/v1/instruments/").status_code, 200)
        self.assertEqual(
            self.client.get(
                f"/api/v1/instruments/{self.instrument.id}/candles/?timeframe=1h"
            ).status_code,
            200,
        )
