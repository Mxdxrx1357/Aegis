"""Opt-in live Binance stream integration test.

Run from ``backend/`` with:

    AEGIS_TEST_REALTIME=1 python manage.py test tests.test_realtime_integration

The test connects to the real Binance websocket, waits for the next closed
1-minute BTCUSDT candle, stores it and confirms that the active paper strategy
link processed it and placed a paper order. It uses ``FakeStrategyRunner`` so
no Docker sandbox is needed, and it never makes real-money trades.
"""

import asyncio
import contextlib
import os
import unittest
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.test import TransactionTestCase

from apps.accounts.models import User
from apps.markets.models import Candle, Instrument
from apps.markets.realtime import (
    default_connect,
    is_region_blocked_error,
    parse_kline_message,
    run_stream_supervisor,
)
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.realtime import handle_paper_kline_message
from apps.paper_trading.services import create_account, create_strategy_link
from apps.paper_trading.tasks import run_paper_strategy_links
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace
from tests.async_db import CloseAsyncWorkerConnectionsMixin


@unittest.skipUnless(
    os.environ.get("AEGIS_TEST_REALTIME") == "1",
    "Set AEGIS_TEST_REALTIME=1 to run the live Binance stream test.",
)
class RealtimeBinanceIntegrationTests(
    CloseAsyncWorkerConnectionsMixin, TransactionTestCase
):
    def test_closed_live_candle_triggers_paper_strategy_link(self):
        user = User.objects.create_user(email="realtime@example.com")
        workspace = create_workspace(name="Realtime Desk", owner=user)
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
            name="Realtime Account",
            initial_cash=Decimal("10000"),
            created_by=user,
        )
        strategy = create_strategy(workspace=workspace, name="Realtime Momentum")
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
        done = asyncio.Event()
        refused = asyncio.Event()

        async def on_message(raw):
            event = parse_kline_message(raw)
            if event is None or not event.closed:
                return
            await handle_paper_kline_message(raw)
            done.set()

        @contextlib.asynccontextmanager
        async def connect(url, **kwargs):
            try:
                async with default_connect(url, **kwargs) as websocket:
                    yield websocket
            except Exception as exc:
                # Binance answers HTTP 451 in regions it does not serve. Report
                # that instead of waiting for the 90-second timeout.
                if is_region_blocked_error(exc):
                    refused.set()
                    done.set()
                raise

        async def scenario():
            task = asyncio.create_task(
                run_stream_supervisor(
                    discover_streams=lambda: [("BTCUSDT", "1m")],
                    on_message=on_message,
                    base_url=settings.BINANCE_KLINE_STREAM_URL,
                    refresh_seconds=120.0,
                    discovery_seconds=1.0,
                    reconnect_seconds=1.0,
                    connect=connect,
                )
            )
            try:
                await asyncio.wait_for(done.wait(), timeout=90.0)
            finally:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

        def run_link_now(instrument_id, timeframe, timestamps):
            return run_paper_strategy_links(instrument_id, timeframe, timestamps)

        with (
            patch("apps.paper_trading.services.get_runner", return_value=runner),
            patch(
                "apps.paper_trading.tasks.run_paper_strategy_links.delay",
                side_effect=run_link_now,
            ),
        ):
            asyncio.run(scenario())

        if refused.is_set():
            self.skipTest(
                "Binance refused the live stream with HTTP 451 from this "
                "location. Set BINANCE_KLINE_STREAM_URL to a permitted "
                "endpoint, such as wss://data-stream.binance.vision."
            )

        link.refresh_from_db()
        candle = Candle.objects.get(instrument=instrument, timeframe="1m")
        self.assertEqual(link.last_candle_at, candle.timestamp)
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        self.assertEqual(len(runner.calls), 1)
        order = PaperOrder.objects.get(account=account, instrument=instrument)
        self.assertEqual(order.status, PaperOrder.Status.FILLED)
        self.assertEqual(order.quantity, Decimal("0.001"))
