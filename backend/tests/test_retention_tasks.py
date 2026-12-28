"""Focused tests for data retention tasks."""

from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.markets.models import Candle, Instrument
from apps.markets.tasks import prune_old_candles
from apps.paper_trading.models import PaperAccount, PaperEquitySnapshot
from apps.paper_trading.tasks import prune_old_equity_snapshots
from apps.workspaces.services import create_workspace
from apps.accounts.models import User
from decimal import Decimal


class RetentionTaskTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="retention@example.com")
        self.workspace = create_workspace(name="Retention Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("1000"),
            cash=Decimal("1000"),
        )

    @override_settings(CANDLE_RETENTION_DAYS=1)
    def test_prune_old_candles(self):
        old = timezone.now() - timedelta(days=10)
        recent = timezone.now()
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=old,
            open=Decimal("1"),
            high=Decimal("1"),
            low=Decimal("1"),
            close=Decimal("1"),
            volume=Decimal("1"),
        )
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=recent,
            open=Decimal("1"),
            high=Decimal("1"),
            low=Decimal("1"),
            close=Decimal("1"),
            volume=Decimal("1"),
        )
        deleted = prune_old_candles()
        self.assertEqual(deleted, 1)
        self.assertEqual(Candle.objects.count(), 1)

    @override_settings(PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS=1)
    def test_prune_old_equity_snapshots(self):
        old = timezone.now() - timedelta(days=10)
        recent = timezone.now()
        old_snap = PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=old.date(),
            equity=Decimal("1000"),
            cash=Decimal("1000"),
            positions_value=Decimal("0"),
        )
        PaperEquitySnapshot.objects.filter(pk=old_snap.pk).update(created_at=old)
        PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=recent.date(),
            equity=Decimal("1000"),
            cash=Decimal("1000"),
            positions_value=Decimal("0"),
            created_at=recent,
        )
        deleted = prune_old_equity_snapshots()
        self.assertEqual(deleted, 1)
        self.assertEqual(PaperEquitySnapshot.objects.count(), 1)

class RetentionTaskHardeningTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="retention2@example.com")
        self.workspace = create_workspace(name="Retention Desk 2", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="ETHUSDT",
            name="Ethereum",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="ETH",
            quote_currency="USDT",
        )
        self.account = PaperAccount.objects.create(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("1000"),
            cash=Decimal("1000"),
        )

    @override_settings(CANDLE_RETENTION_DAYS="not-a-number")
    def test_invalid_candle_setting_uses_default(self):
        old = timezone.now() - timedelta(days=10)
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=old,
            open=Decimal("1"),
            high=Decimal("1"),
            low=Decimal("1"),
            close=Decimal("1"),
            volume=Decimal("1"),
        )
        deleted = prune_old_candles()
        self.assertEqual(deleted, 0)
        self.assertEqual(Candle.objects.count(), 1)

    @override_settings(PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS="bad")
    def test_invalid_snapshot_setting_uses_default(self):
        old = timezone.now() - timedelta(days=10)
        snap = PaperEquitySnapshot.objects.create(
            account=self.account,
            recorded_for=old.date(),
            equity=Decimal("1000"),
            cash=Decimal("1000"),
            positions_value=Decimal("0"),
        )
        PaperEquitySnapshot.objects.filter(pk=snap.pk).update(created_at=old)
        deleted = prune_old_equity_snapshots()
        self.assertEqual(deleted, 0)
        self.assertEqual(PaperEquitySnapshot.objects.count(), 1)

    def test_missing_settings_use_default(self):
        from django.conf import settings

        # Remove attributes if present.
        had_candle = hasattr(settings, "CANDLE_RETENTION_DAYS")
        had_snap = hasattr(settings, "PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS")
        if had_candle:
            delattr(settings, "CANDLE_RETENTION_DAYS")
        if had_snap:
            delattr(settings, "PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS")
        try:
            old = timezone.now() - timedelta(days=10)
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=old,
                open=Decimal("1"),
                high=Decimal("1"),
                low=Decimal("1"),
                close=Decimal("1"),
                volume=Decimal("1"),
            )
            snap = PaperEquitySnapshot.objects.create(
                account=self.account,
                recorded_for=old.date(),
                equity=Decimal("1000"),
                cash=Decimal("1000"),
                positions_value=Decimal("0"),
            )
            PaperEquitySnapshot.objects.filter(pk=snap.pk).update(created_at=old)
            # Defaults to 365 days, so nothing pruned.
            self.assertEqual(prune_old_candles(), 0)
            self.assertEqual(prune_old_equity_snapshots(), 0)
        finally:
            if had_candle:
                settings.CANDLE_RETENTION_DAYS = 365
            if had_snap:
                settings.PAPER_EQUITY_SNAPSHOT_RETENTION_DAYS = 365
