"""Short position tests for paper trading services, risk limits and links."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import (
    account_snapshot,
    create_account,
    create_strategy_link,
    held_quantity,
    place_order,
    process_new_candles,
    update_account_risk_limits,
)
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import StrategyRunResult
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


def add_candle(instrument, price, hour=0):
    value = Decimal(str(price))
    return Candle.objects.create(
        instrument=instrument,
        timeframe="1h",
        timestamp=START + timedelta(hours=hour),
        open=value,
        high=value,
        low=value,
        close=value,
        volume=Decimal("1"),
    )


class SequenceRunner:
    def __init__(self, signals):
        self.signals = list(signals)

    def run(self, request):
        return StrategyRunResult(signals=[self.signals.pop(0)])


class PaperShortPositionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Shorts Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        add_candle(self.instrument, 100, hour=0)
        add_candle(self.instrument, 100, hour=1)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
        )

    def test_sell_opens_short_and_buy_covers_it(self):
        account = self.account
        short = place_order(
            account=account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("5"),
            created_by=self.user,
        )
        self.assertEqual(short.status, PaperOrder.Status.FILLED)
        account.refresh_from_db()
        self.assertEqual(account.cash, Decimal("10499.5"))
        self.assertEqual(held_quantity(account, self.instrument), Decimal("-5"))
        snapshot = account_snapshot(account)
        position = snapshot["positions"][0]
        self.assertEqual(position["quantity"], Decimal("-5"))
        self.assertEqual(position["average_cost"], Decimal("100"))
        self.assertEqual(position["market_value"], Decimal("-500"))
        self.assertEqual(position["unrealized_pnl"], Decimal("0"))
        self.assertEqual(snapshot["equity"], Decimal("9999.5"))

        add_candle(self.instrument, 90, hour=2)
        snapshot = account_snapshot(account)
        position = snapshot["positions"][0]
        self.assertEqual(position["market_value"], Decimal("-450"))
        self.assertEqual(position["unrealized_pnl"], Decimal("50"))
        self.assertEqual(snapshot["equity"], Decimal("10049.5"))

        cover = place_order(
            account=account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("2"),
            created_by=self.user,
        )
        self.assertEqual(cover.status, PaperOrder.Status.FILLED)
        account.refresh_from_db()
        self.assertEqual(account.cash, Decimal("10319.32"))
        self.assertEqual(held_quantity(account, self.instrument), Decimal("-3"))
        snapshot = account_snapshot(account)
        self.assertEqual(snapshot["positions"][0]["average_cost"], Decimal("100"))

    def test_sell_grows_short_and_buy_can_flip_it_long(self):
        place_order(account=self.account, instrument=self.instrument, side="sell", quantity=5)
        place_order(account=self.account, instrument=self.instrument, side="sell", quantity=3)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-8"))

        add_candle(self.instrument, 90, hour=2)
        order = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("10"),
            created_by=self.user,
        )
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("2"))
        snapshot = account_snapshot(self.account)
        position = snapshot["positions"][0]
        self.assertEqual(position["quantity"], Decimal("2"))
        self.assertEqual(position["average_cost"], Decimal("90"))
        self.account.refresh_from_db()
        # 10000 + 800 - 0.8 - 900 - 0.9 = 9898.3
        self.assertEqual(self.account.cash, Decimal("9898.3"))

    def test_sell_can_flip_long_to_short_and_resets_average_cost(self):
        place_order(account=self.account, instrument=self.instrument, side="buy", quantity=5)
        add_candle(self.instrument, 110, hour=2)
        place_order(account=self.account, instrument=self.instrument, side="sell", quantity=8)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-3"))
        snapshot = account_snapshot(self.account)
        self.assertEqual(snapshot["positions"][0]["average_cost"], Decimal("110"))

    def test_position_value_limit_blocks_new_short_but_allows_cover(self):
        update_account_risk_limits(
            account=self.account, limits={"max_position_value": Decimal("500")}
        )
        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="sell",
                quantity=Decimal("6"),
            )
        self.assertIn("position", ctx.exception.message_dict)

        place_order(
            account=self.account,
            instrument=self.instrument,
            side="sell",
            quantity=Decimal("4"),
        )
        with self.assertRaises(ValidationError):
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="sell",
                quantity=Decimal("2"),
            )
        cover = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(cover.status, PaperOrder.Status.FILLED)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-3"))

    def test_daily_loss_limit_blocks_new_short_and_allows_cover(self):
        update_account_risk_limits(
            account=self.account, limits={"daily_loss_limit": Decimal("40")}
        )
        place_order(account=self.account, instrument=self.instrument, side="sell", quantity=5)
        add_candle(self.instrument, 110, hour=2)

        with self.assertRaises(ValidationError) as ctx:
            place_order(
                account=self.account,
                instrument=self.instrument,
                side="sell",
                quantity=Decimal("1"),
            )
        self.assertIn("daily_loss", ctx.exception.message_dict)
        cover = place_order(
            account=self.account,
            instrument=self.instrument,
            side="buy",
            quantity=Decimal("1"),
        )
        self.assertEqual(cover.status, PaperOrder.Status.FILLED)
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-4"))

    def test_automatic_link_follows_short_flat_and_long_targets(self):
        strategy = create_strategy(workspace=self.workspace, name="Targets")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        create_strategy_link(
            account=self.account,
            strategy_version=version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal("5"),
            created_by=self.user,
        )

        add_candle(self.instrument, 101, hour=2)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=2)],
            runner=SequenceRunner([-1]),
        )
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("-5"))

        add_candle(self.instrument, 102, hour=3)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=SequenceRunner([1]),
        )
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("5"))
        flip = PaperOrder.objects.order_by("created_at").last()
        self.assertEqual(flip.side, PaperOrder.Side.BUY)
        self.assertEqual(flip.quantity, Decimal("10"))

        add_candle(self.instrument, 103, hour=4)
        process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=SequenceRunner([0]),
        )
        self.assertEqual(held_quantity(self.account, self.instrument), Decimal("0"))
        self.assertEqual(
            account_snapshot(self.account)["positions"],
            [],
        )
