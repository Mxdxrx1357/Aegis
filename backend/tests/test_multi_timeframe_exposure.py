"""Multi-timeframe link coordination: exposure must not be double counted."""

from datetime import datetime, timezone
from decimal import Decimal

from django.test import TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.services import (
    create_account,
    create_strategy_link,
    place_order,
    portfolio_snapshot,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace


class MultiTimeframeExposureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="mtf@example.com")
        self.workspace = create_workspace(name="MTF Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        value = Decimal("100")
        Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=datetime(2025, 1, 1, tzinfo=timezone.utc),
            open=value,
            high=value,
            low=value,
            close=value,
            volume=Decimal("1"),
        )
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("100000"),
            fee_rate=Decimal("0"),
            created_by=self.user,
        )
        strategy = create_strategy(workspace=self.workspace, name="Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        self.link_fast = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1m",
            quantity=Decimal("1"),
            created_by=self.user,
        )
        self.link_slow = create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("1"),
            created_by=self.user,
        )

    def test_gross_exposure_not_doubled_across_timeframes(self):
        # Each link places an order on the same account+instrument.
        # Opposing directions: net account position is 1 unit short.
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
            source_link=self.link_fast,
            source_candle_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        )
        place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("3"),
            source_link=self.link_slow,
            source_candle_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        )
        snap = portfolio_snapshot(self.workspace)
        exposure = snap["exposure"]
        # Account-level exposure is the net position: 1 unit * 100 = 100.
        self.assertEqual(exposure["gross"], "100.0000000000")
        self.assertEqual(exposure["accounts"][0]["exposure"], "100.0000000000")
        # Account/instrument/gross aggregates are single-counted even though two
        # links trade the same instrument: net position is 1 unit * 100 = 100.
        self.assertEqual(exposure["instruments"][0]["exposure"], "100.0000000000")