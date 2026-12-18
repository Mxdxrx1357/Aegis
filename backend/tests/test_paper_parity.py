"""Paper trading parity with backtests: slippage, fees and equity history."""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperEquitySnapshot
from apps.paper_trading.services import (
    account_snapshot,
    create_account,
    place_order,
    record_all_equity_snapshots,
    record_equity_snapshot,
)
from apps.paper_trading.tasks import record_paper_equity_snapshots
from apps.workspaces.services import create_workspace


class PaperSlippageAndEquityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com", password="x")
        self.workspace = create_workspace(name="Slippage Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        now = timezone.now().replace(minute=0, second=0, microsecond=0)
        self.now = now
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=now - timedelta(hours=1),
            open=Decimal("100"),
            high=Decimal("102"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Slippage Account",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            slippage_bps=Decimal("100"),
            created_by=self.user,
        )

    def test_market_buy_applies_slippage_and_fee(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        fill = order.fills.get()
        # 100 bps on a buy raises the price from 100 to 101.
        self.assertEqual(fill.price, Decimal("101"))
        self.assertEqual(fill.fee, Decimal("0.1010000000"))
        self.assertEqual(
            self.account.__class__.objects.get(pk=self.account.pk).cash,
            Decimal("9898.8990000000"),
        )

    def test_market_sell_applies_slippage_against_direction(self):
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        account = self.account.__class__.objects.get(pk=self.account.pk)
        order = place_order(
            account=account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        fill = order.fills.get()
        # 100 bps on a sell lowers the price from 100 to 99.
        self.assertEqual(fill.price, Decimal("99"))

    def test_limit_order_fills_at_limit_price_without_slippage(self):
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            order_type="limit",
            limit_price=Decimal("100"),
            created_by=self.user,
        )
        self.assertEqual(order.status, "filled")
        self.assertEqual(order.fills.get().price, Decimal("100"))

    def test_create_account_rejects_bad_slippage(self):
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            create_account(
                workspace=self.workspace,
                name="Bad Slippage",
                slippage_bps=Decimal("-1"),
            )
        with self.assertRaises(ValidationError):
            create_account(
                workspace=self.workspace,
                name="Bad Slippage",
                slippage_bps=Decimal("10000"),
            )

    def test_equity_snapshot_upserts_for_same_utc_day(self):
        at = self.now
        first = record_equity_snapshot(self.account, at=at)
        self.assertEqual(first.equity, Decimal("10000"))
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        second = record_equity_snapshot(self.account, at=at + timedelta(minutes=5))
        self.assertEqual(second.pk, first.pk)
        self.assertEqual(PaperEquitySnapshot.objects.filter(account=self.account).count(), 1)
        snapshot = account_snapshot(self.account.__class__.objects.get(pk=self.account.pk))
        self.assertEqual(second.equity, snapshot["equity"])

    def test_equity_snapshot_task_and_history_endpoint(self):
        record_equity_snapshot(self.account, at=self.now - timedelta(days=1))
        count = record_paper_equity_snapshots()
        self.assertEqual(count, 1)
        self.assertEqual(
            PaperEquitySnapshot.objects.filter(account=self.account).count(), 2
        )
        self.client.force_login(self.user)
        url = (
            f"/api/v1/workspaces/{self.workspace.id}/paper/accounts/"
            f"{self.account.id}/equity-history/"
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        self.assertLess(data[0]["recorded_for"], data[1]["recorded_for"])
        self.assertEqual(data[0]["equity"], "10000.0000000000")

    def test_record_all_skips_inactive_accounts(self):
        self.account.is_active = False
        self.account.save(update_fields=["is_active"])
        self.assertEqual(record_all_equity_snapshots(), 0)
