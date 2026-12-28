"""Deterministic replay test for the Binance kline stream path.

This replaces the network-dependent live stream test with a controlled
replay of a recorded Binance kline message. It verifies that a closed candle
is ingested, the paper strategy link runs, and a paper order is filled.
"""

import asyncio
import json
from decimal import Decimal
from unittest.mock import patch

from django.test import TransactionTestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.realtime import handle_paper_kline_message
from apps.paper_trading.services import create_account, create_strategy_link
from apps.paper_trading.tasks import run_paper_strategy_links
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace
from tests.async_db import CloseAsyncWorkerConnectionsMixin


class RealtimeReplayTests(CloseAsyncWorkerConnectionsMixin, TransactionTestCase):
    def test_replayed_closed_kline_triggers_paper_strategy_link(self):
        user = User.objects.create_user(email="replay@example.com")
        workspace = create_workspace(name="Replay Desk", owner=user)
        instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        account = create_account(
            workspace=workspace,
            name="Replay Account",
            initial_cash=Decimal("10000"),
            created_by=user,
        )
        strategy = create_strategy(workspace=workspace, name="Replay Momentum")
        version = add_strategy_version(strategy=strategy, code="x = 1\n")
        link = create_strategy_link(
            account=account,
            strategy_version=version,
            instrument=instrument,
            timeframe="1m",
            quantity=Decimal("0.001"),
            created_by=user,
        )
        runner = FakeStrategyRunner(signals=[1])

        # A recorded closed 1-minute BTCUSDT kline (Binance format).
        raw = json.dumps(
            {
                "e": "kline",
                "E": 1700000040000,
                "s": "BTCUSDT",
                "k": {
                    "t": 1700000040000,
                    "T": 1700000100000,
                    "s": "BTCUSDT",
                    "i": "1m",
                    "f": 1,
                    "L": 1,
                    "o": "42000.00",
                    "c": "42100.00",
                    "h": "42200.00",
                    "l": "41900.00",
                    "v": "1.5",
                    "n": 1,
                    "x": True,
                    "q": "0",
                    "V": "0",
                    "Q": "0",
                    "B": "0",
                },
            }
        )

        def run_link_now(instrument_id, timeframe, timestamps):
            return run_paper_strategy_links(instrument_id, timeframe, timestamps)

        with (
            patch("apps.paper_trading.services.get_runner", return_value=runner),
            patch(
                "apps.paper_trading.tasks.run_paper_strategy_links.delay",
                side_effect=run_link_now,
            ),
        ):
            asyncio.run(handle_paper_kline_message(raw))

        link.refresh_from_db()
        candle = Candle.objects.get(instrument=instrument, timeframe="1m")
        self.assertEqual(link.last_candle_at, candle.timestamp)
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        self.assertEqual(len(runner.calls), 1)
        order = PaperOrder.objects.get(account=account, instrument=instrument)
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.quantity, Decimal("0.001"))