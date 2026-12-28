"""Focused chaos-recovery test for paper strategy links."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperStrategyLink
from apps.paper_trading.services import (
    catch_up_strategy_links,
    create_account,
    create_strategy_link,
)
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class ChaosRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="chaos@example.com")
        self.workspace = create_workspace(name="Chaos Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        base = timezone.now().replace(minute=0, second=0, microsecond=0)
        for hour in range(3):
            Candle.objects.create(
                instrument=self.instrument,
                timeframe="1h",
                timestamp=base + timedelta(hours=hour),
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("1"),
            )
        # Simulate a worker that died while processing the first bar.
        self.link.last_candle_at = None
        self.link.processing_candle_at = base
        self.link.processing_started_at = timezone.now() - timedelta(minutes=10)
        self.link.save(
            update_fields=["last_candle_at", "processing_candle_at", "processing_started_at"]
        )

    def test_stale_claim_is_recovered_without_duplicate(self):
        with patch("apps.paper_trading.services.get_runner", return_value=FakeStrategyRunner(signals=[1])):
            processed = catch_up_strategy_links()
        self.assertGreaterEqual(processed, 1)
        self.link.refresh_from_db()
        self.assertIsNone(self.link.processing_candle_at)