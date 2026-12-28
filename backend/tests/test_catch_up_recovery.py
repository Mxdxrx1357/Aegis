"""Regression tests for catch-up recovery: limits, leases and isolation.

These cover the recovery paths that run when workers were down or a bar failed:
the per-run catch-up limit resuming on the next run, a failed link not blocking
other links, earlier missed bars being caught up up to the newest timestamp,
and the broker strategy link catch-up path with its processing claim.
"""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.brokers.models import BrokerConnection, BrokerOrder
from apps.brokers.services import (
    MAX_CATCH_UP_CANDLES as BROKER_MAX_CATCH_UP_CANDLES,
    PROCESSING_STALE_AFTER as BROKER_PROCESSING_STALE_AFTER,
    catch_up_broker_strategy_links,
    create_broker_connection,
    create_broker_strategy_link,
    process_broker_strategy_links,
)
from apps.markets.models import Candle, Instrument
from apps.paper_trading.models import PaperOrder
from apps.paper_trading.services import (
    MAX_CATCH_UP_CANDLES,
    PROCESSING_STALE_AFTER,
    catch_up_strategy_links,
    create_account,
    create_strategy_link,
    process_new_candles,
)
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyRunResult,
    StrategySandboxError,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.services import create_workspace

START = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)


class ScriptedRunner:
    """Return one scripted signal or raise one scripted error per call."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def run(self, request):
        self.calls.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return StrategyRunResult(signals=[result])


class FailingLinkRunner:
    """Fail only strategies whose link parameters set ``fail``."""

    def __init__(self):
        self.calls = []

    def run(self, request):
        self.calls.append(request)
        if request.parameters.get("fail"):
            raise StrategySandboxError("boom")
        return StrategyRunResult(signals=[1] * len(request.prices))


class CatchUpTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="trader@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        for hour, price in ((0, 100), (1, 101), (2, 102)):
            self.add_candle(hour, price)
        self.account = create_account(
            workspace=self.workspace,
            name="Main",
            initial_cash=Decimal("10000"),
            fee_rate=Decimal("0.001"),
            created_by=self.user,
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
        self.connection = create_broker_connection(
            workspace=self.workspace,
            name="Sim broker",
            provider=BrokerConnection.PROVIDER_SIMULATED,
            mode=BrokerConnection.MODE_PAPER,
            base_url="",
            credentials={"starting_cash": "50000"},
            actor=self.user,
        )

    def add_candle(self, hour, price):
        value = Decimal(str(price))
        return Candle.objects.create(
            instrument=self.instrument,
            timeframe="1h",
            timestamp=START + timedelta(hours=hour),
            open=value,
            high=value,
            low=value,
            close=value,
            volume=Decimal("1"),
        )

    def make_link(self, **overrides):
        options = {
            "account": self.account,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1h",
            "quantity": Decimal("5"),
            "created_by": self.user,
        }
        options.update(overrides)
        return create_strategy_link(**options)

    def make_broker_link(self, quantity="2"):
        return create_broker_strategy_link(
            connection=self.connection,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            quantity=Decimal(quantity),
            actor=self.user,
        )


class PaperCatchUpRecoveryTests(CatchUpTestCase):
    def test_catch_up_limit_processes_oldest_bars_then_resumes(self):
        link = self.make_link()
        total = MAX_CATCH_UP_CANDLES + 5
        for hour in range(3, 3 + total):
            self.add_candle(hour, 100 + hour)
        runner = FakeStrategyRunner()

        first = catch_up_strategy_links(runner=runner)
        self.assertEqual(first, MAX_CATCH_UP_CANDLES)
        link.refresh_from_db()
        expected_after_first = START + timedelta(hours=2 + MAX_CATCH_UP_CANDLES)
        self.assertEqual(link.last_candle_at, expected_after_first)

        second = catch_up_strategy_links(runner=runner)
        self.assertEqual(second, total - MAX_CATCH_UP_CANDLES)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2 + total))

        third = catch_up_strategy_links(runner=runner)
        self.assertEqual(third, 0)
        self.assertEqual(len(runner.calls), total)

    def test_failing_link_does_not_block_other_links(self):
        failing = self.make_link(parameters={"fail": True})
        other_version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={},
            created_by=self.user,
        )
        healthy = self.make_link(strategy_version=other_version)
        self.add_candle(3, 105)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3)],
            runner=FailingLinkRunner(),
        )
        self.assertEqual(processed, 2)
        failing.refresh_from_db()
        healthy.refresh_from_db()
        self.assertEqual(failing.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(failing.retry_count, 1)
        self.assertEqual(failing.last_error, "The strategy sandbox failed.")
        self.assertEqual(healthy.last_candle_at, START + timedelta(hours=3))
        self.assertEqual(healthy.last_signal, 1)
        self.assertEqual(PaperOrder.objects.count(), 1)

        self.add_candle(4, 110)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=FailingLinkRunner(),
        )
        self.assertEqual(processed, 2)
        failing.refresh_from_db()
        healthy.refresh_from_db()
        self.assertEqual(failing.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(failing.retry_count, 2)
        self.assertEqual(healthy.last_candle_at, START + timedelta(hours=4))
        self.assertEqual(PaperOrder.objects.count(), 1)

        # The third sandbox failure auto-pauses only the failing link.
        self.add_candle(5, 115)
        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=5)],
            runner=FailingLinkRunner(),
        )
        # The failing link claims hour 3 once more and pauses; the healthy
        # link still processes hour 5 in the same run.
        self.assertEqual(processed, 2)
        failing.refresh_from_db()
        healthy.refresh_from_db()
        self.assertTrue(failing.auto_paused)
        self.assertEqual(failing.last_candle_at, START + timedelta(hours=3))
        self.assertEqual(failing.retry_count, 0)
        self.assertFalse(healthy.auto_paused)
        self.assertEqual(healthy.last_candle_at, START + timedelta(hours=5))

    def test_process_new_candles_catches_up_earlier_bars_up_to_newest(self):
        link = self.make_link()
        for hour, price in ((3, 105), (4, 110), (5, 115), (6, 120)):
            self.add_candle(hour, price)

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=5)],
            runner=ScriptedRunner([1, 0, 1]),
        )

        self.assertEqual(processed, 3)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=5))
        self.assertEqual(link.last_signal, 1)
        orders = list(PaperOrder.objects.order_by("source_candle_at", "id"))
        self.assertEqual([order.side for order in orders], ["buy", "sell", "buy"])
        self.assertEqual(
            [order.source_candle_at for order in orders],
            [
                START + timedelta(hours=3),
                START + timedelta(hours=4),
                START + timedelta(hours=5),
            ],
        )

        # The hour-6 bar was stored before the call but is newer than up_to.
        processed = catch_up_strategy_links(runner=ScriptedRunner([0]))
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=6))
        self.assertEqual(link.last_signal, 0)

    def test_process_new_candles_stops_at_first_pending_bar(self):
        link = self.make_link()
        self.add_candle(3, 105)
        self.add_candle(4, 110)
        runner = ScriptedRunner([StrategySandboxError("boom"), 1, 0])

        processed = process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=3), START + timedelta(hours=4)],
            runner=runner,
        )

        self.assertEqual(processed, 1)
        self.assertEqual(len(runner.calls), 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2))
        self.assertEqual(link.retry_count, 1)
        self.assertEqual(link.last_error, "The strategy sandbox failed.")
        self.assertEqual(PaperOrder.objects.count(), 0)

        # The next catch-up retries the pending bar and then catches hour 4.
        processed = catch_up_strategy_links(runner=runner)
        self.assertEqual(processed, 2)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=4))
        self.assertEqual(link.last_signal, 0)
        self.assertEqual(link.last_error, "")
        orders = list(PaperOrder.objects.order_by("source_candle_at", "id"))
        self.assertEqual([order.side for order in orders], ["buy", "sell"])

    def test_active_claim_still_blocks_after_link_reloaded(self):
        link = self.make_link()
        self.add_candle(3, 105)
        timestamp = START + timedelta(hours=3)
        link.processing_candle_at = timestamp
        link.processing_started_at = timezone.now()
        link.save(update_fields=["processing_candle_at", "processing_started_at"])

        self.assertEqual(process_new_candles(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[timestamp],
            runner=ScriptedRunner([1]),
        ), 0)
        self.assertEqual(catch_up_strategy_links(runner=ScriptedRunner([1])), 0)
        self.assertEqual(PaperOrder.objects.count(), 0)

        link.processing_started_at = (
            timezone.now() - PROCESSING_STALE_AFTER - timedelta(seconds=1)
        )
        link.save(update_fields=["processing_started_at"])

        self.assertEqual(catch_up_strategy_links(runner=ScriptedRunner([1])), 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertIsNone(link.processing_candle_at)
        self.assertIsNone(link.processing_started_at)
        self.assertEqual(PaperOrder.objects.count(), 1)


class BrokerCatchUpRecoveryTests(CatchUpTestCase):
    def test_broker_catch_up_earlier_bars_then_resumes(self):
        link = self.make_broker_link()
        self.add_candle(3, 103)
        self.add_candle(4, 104)

        processed = process_broker_strategy_links(
            instrument=self.instrument,
            timeframe="1h",
            timestamps=[START + timedelta(hours=4)],
            runner=ScriptedRunner([1, 1]),
        )
        self.assertEqual(processed, 2)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=4))
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(link.last_error, "")
        orders = list(BrokerOrder.objects.filter(connection=self.connection))
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].side, "buy")
        self.assertEqual(orders[0].filled_quantity, Decimal("2"))
        self.assertEqual(
            orders[0].client_order_id,
            f"link:{link.id}:{(START + timedelta(hours=3)).isoformat()}:buy",
        )

        self.add_candle(5, 105)
        processed = catch_up_broker_strategy_links(runner=ScriptedRunner([0]))
        self.assertEqual(processed, 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=5))
        self.assertEqual(link.last_signal, 0)
        orders = list(
            BrokerOrder.objects.filter(connection=self.connection).order_by("created_at")
        )
        self.assertEqual([order.side for order in orders], ["buy", "sell"])
        self.assertEqual(orders[1].filled_quantity, Decimal("2"))

    def test_broker_catch_up_limit_processes_oldest_bars_then_resumes(self):
        link = self.make_broker_link()
        total = BROKER_MAX_CATCH_UP_CANDLES + 5
        for hour in range(3, 3 + total):
            self.add_candle(hour, 100 + hour)
        runner = FakeStrategyRunner()

        first = catch_up_broker_strategy_links(runner=runner)
        self.assertEqual(first, BROKER_MAX_CATCH_UP_CANDLES)
        link.refresh_from_db()
        self.assertEqual(
            link.last_candle_at,
            START + timedelta(hours=2 + BROKER_MAX_CATCH_UP_CANDLES),
        )

        second = catch_up_broker_strategy_links(runner=runner)
        self.assertEqual(second, total - BROKER_MAX_CATCH_UP_CANDLES)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, START + timedelta(hours=2 + total))

        self.assertEqual(catch_up_broker_strategy_links(runner=runner), 0)
        self.assertEqual(len(runner.calls), total)
        self.assertEqual(BrokerOrder.objects.count(), 0)

    def test_broker_claim_blocks_while_fresh_and_recovers_when_stale(self):
        link = self.make_broker_link()
        self.add_candle(3, 103)
        timestamp = START + timedelta(hours=3)
        link.processing_candle_at = timestamp
        link.processing_started_at = timezone.now()
        link.save(update_fields=["processing_candle_at", "processing_started_at"])

        self.assertEqual(
            catch_up_broker_strategy_links(runner=ScriptedRunner([1])), 0
        )
        self.assertEqual(BrokerOrder.objects.count(), 0)

        link.processing_started_at = (
            timezone.now() - BROKER_PROCESSING_STALE_AFTER - timedelta(seconds=1)
        )
        link.save(update_fields=["processing_started_at"])

        self.assertEqual(
            catch_up_broker_strategy_links(runner=ScriptedRunner([1])), 1
        )
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertIsNone(link.processing_candle_at)
        self.assertIsNone(link.processing_started_at)
        self.assertEqual(BrokerOrder.objects.count(), 1)

    def test_broker_rerun_after_order_placed_does_not_duplicate(self):
        link = self.make_broker_link()
        self.add_candle(3, 103)
        timestamp = START + timedelta(hours=3)

        self.assertEqual(
            catch_up_broker_strategy_links(runner=ScriptedRunner([1])), 1
        )
        self.assertEqual(BrokerOrder.objects.count(), 1)

        # Simulate a worker that placed the order but stopped before saving
        # the link's progress: the next run sees the same bar again.
        type(link).objects.filter(pk=link.pk).update(
            last_candle_at=START + timedelta(hours=2),
            last_signal=None,
            processing_candle_at=None,
            processing_started_at=None,
        )
        runner = ScriptedRunner([1])
        self.assertEqual(catch_up_broker_strategy_links(runner=runner), 1)
        self.assertEqual(len(runner.calls), 1)
        link.refresh_from_db()
        self.assertEqual(link.last_candle_at, timestamp)
        self.assertEqual(link.last_signal, 1)
        self.assertEqual(BrokerOrder.objects.count(), 1)
