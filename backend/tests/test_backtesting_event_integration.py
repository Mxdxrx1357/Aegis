"""API, service and persistence tests for event-engine backtest runs."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.batches import create_parameter_sweep
from apps.backtesting.engine import ENGINE_VERSION
from apps.backtesting.event_engine import ENGINE_VERSION as EVENT_ENGINE_VERSION
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import execute_backtest_run, verify_backtest_run
from apps.markets.models import Candle, Instrument
from apps.strategies.runner import FakeStrategyRunner
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog
from apps.workspaces.services import create_workspace


class EventBacktestIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.owner)
        from apps.workspaces.models import Membership
        from apps.workspaces.services import add_member

        add_member(
            workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER
        )
        self.strategy = create_strategy(
            workspace=self.workspace, name="Momentum", created_by=self.owner
        )
        self.version = add_strategy_version(
            strategy=self.strategy,
            code="def generate_signals(prices, parameters):\n    return [1] * len(prices)\n",
            parameters={"window": 5},
            created_by=self.owner,
        )
        self.instrument = Instrument.objects.create(
            symbol="BTCUSDT",
            name="Bitcoin / Tether",
            market=Instrument.Market.CRYPTO,
            exchange="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
        )
        start = datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
        self.start = start
        self.end = start + timedelta(hours=3)
        rows = []
        for index, price in enumerate([100, 101, 102, 103]):
            value = Decimal(str(price))
            rows.append(
                Candle(
                    instrument=self.instrument,
                    timeframe="1h",
                    timestamp=start + timedelta(hours=index),
                    open=value,
                    high=value,
                    low=value,
                    close=value,
                    volume=Decimal("1"),
                )
            )
        Candle.objects.bulk_create(rows)
        self.client = APIClient()

    def list_url(self):
        return f"/api/v1/workspaces/{self.workspace.id}/backtests/"

    def payload(self, **overrides):
        data = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "start": "2025-01-01T00:00:00Z",
            "end": "2025-01-01T03:00:00Z",
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }
        data.update(overrides)
        return data

    def submit(self, fake, payload=None):
        self.client.force_authenticate(user=self.member)
        with patch("apps.backtesting.views.enqueue_backtest") as enqueue:
            enqueue.side_effect = lambda run: execute_backtest_run(run.id, runner=fake)
            return self.client.post(
                self.list_url(),
                payload if payload is not None else self.payload(),
                format="json",
            )

    def test_event_run_is_completed_and_persists_lifecycle(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])

        response = self.submit(fake, self.payload(engine="event"))

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        data = response.data
        self.assertEqual(data["engine"], "event")
        self.assertEqual(data["engine_version"], EVENT_ENGINE_VERSION)
        self.assertIsNone(data["order_time_to_live_bars"])
        run = BacktestRun.objects.get()
        self.assertEqual(run.engine, BacktestRun.Engine.EVENT)
        self.assertEqual(run.engine_version, EVENT_ENGINE_VERSION)
        self.assertEqual(len(run.trades), 2)
        self.assertEqual(run.trades[0]["order_id"], "O000001")
        self.assertEqual(run.trades[0]["side"], "buy")
        self.assertEqual(run.trades[0]["price"], "101.0000000000")
        self.assertEqual(run.trades[1]["side"], "sell")
        self.assertEqual(run.trades[1]["price"], "103.0000000000")
        self.assertEqual(
            [event["status"] for event in run.order_events if event["order_id"] == "O000001"],
            ["created", "validated", "submitted", "acknowledged", "filled"],
        )
        self.assertEqual(run.order_events[-1]["reason"], "final_liquidation")
        self.assertEqual(len(run.portfolio), 4)
        self.assertEqual(run.portfolio[0]["position"], "0.000000000000")
        self.assertEqual(run.portfolio[-1]["position"], "0.000000000000")
        self.assertEqual(run.portfolio[-1]["cash"], run.metrics["final_equity"])
        self.assertEqual(data["order_events"], run.order_events)
        self.assertEqual(data["portfolio"], run.portfolio)
        self.assertEqual(run.metrics["number_of_trades"], 2)
        self.assertAlmostEqual(
            float(run.metrics["final_equity"]), 1000.0 * 103.0 / 101.0, places=6
        )
        self.assertEqual(run.metrics["final_equity"], run.metrics["final_equity"].strip())

    def test_bar_runs_keep_bar_engine_and_empty_event_fields(self):
        response = self.submit(FakeStrategyRunner(signals=[1, 1, 1, 1]))

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        run = BacktestRun.objects.get()
        self.assertEqual(run.engine, BacktestRun.Engine.BAR)
        self.assertEqual(run.engine_version, ENGINE_VERSION)
        self.assertEqual(run.order_events, [])
        self.assertEqual(run.portfolio, [])
        self.assertNotIn("order_id", run.trades[0])
        self.assertEqual(response.data["engine"], "bar")
        self.assertEqual(response.data["order_events"], [])
        self.assertEqual(response.data["portfolio"], [])

    def test_invalid_engine_options_are_rejected(self):
        cases = [
            ({"order_time_to_live_bars": 2}, "order_time_to_live_bars"),
            ({"engine": "unknown"}, "engine"),
            ({"engine": "event", "order_time_to_live_bars": 0}, "order_time_to_live_bars"),
            ({"engine": "event", "max_participation_rate": "0"}, "max_participation_rate"),
            ({"engine": "event", "limit_offset_bps": "10000"}, "limit_offset_bps"),
        ]
        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                response = self.submit(
                    FakeStrategyRunner(signals=[1, 1, 1, 1]),
                    self.payload(**overrides),
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_bad_engine_options_are_rejected_by_the_service(self):
        from apps.backtesting.services import create_backtest_run

        common = dict(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
        )
        cases = [
            ({"order_time_to_live_bars": 2}, "order_time_to_live_bars"),
            ({"engine": "unknown"}, "engine"),
            ({"engine": "event", "order_time_to_live_bars": 0}, "order_time_to_live_bars"),
            ({"engine": "event", "max_participation_rate": Decimal("0")}, "max_participation_rate"),
            ({"engine": "event", "limit_offset_bps": Decimal("10000")}, "limit_offset_bps"),
        ]
        for overrides, field in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(DjangoValidationError) as caught:
                    create_backtest_run(**common, **overrides)
                self.assertIn(field, caught.exception.message_dict)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_cache_key_separates_engines_and_reuses_event_runs(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])

        bar_response = self.submit(fake, self.payload())
        event_response = self.submit(fake, self.payload(engine="event"))
        cached_response = self.submit(fake, self.payload(engine="event"))

        self.assertEqual(bar_response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(event_response.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotEqual(bar_response.data["id"], event_response.data["id"])
        self.assertEqual(event_response.data["engine"], "event")
        self.assertEqual(cached_response.status_code, status.HTTP_200_OK)
        self.assertEqual(cached_response.data["id"], event_response.data["id"])
        self.assertTrue(cached_response.data["cached"])
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(BacktestRun.objects.count(), 2)

        ttl_response = self.submit(
            fake, self.payload(engine="event", order_time_to_live_bars=2)
        )
        self.assertEqual(ttl_response.status_code, status.HTTP_202_ACCEPTED)
        self.assertNotEqual(ttl_response.data["id"], event_response.data["id"])
        self.assertEqual(ttl_response.data["order_time_to_live_bars"], 2)

    def test_verify_event_run_matches_then_detects_a_tampered_log(self):
        run = BacktestRun.objects.get(
            pk=self.submit(
                FakeStrategyRunner(signals=[1, 1, 1, 1]),
                self.payload(engine="event"),
            ).data["id"]
        )

        report = verify_backtest_run(
            run, runner=FakeStrategyRunner(signals=[1, 1, 1, 1])
        )
        self.assertTrue(report["matched"])
        self.assertEqual(report["changed_fields"], [])
        self.assertFalse(report["engine_changed"])
        self.assertEqual(report["stored_engine_version"], EVENT_ENGINE_VERSION)
        self.assertEqual(report["current_engine_version"], EVENT_ENGINE_VERSION)

        run.order_events = run.order_events[:-1]
        run.save(update_fields=["order_events"])
        tampered = verify_backtest_run(
            run, runner=FakeStrategyRunner(signals=[1, 1, 1, 1])
        )
        self.assertFalse(tampered["matched"])
        self.assertEqual(tampered["changed_fields"], ["order_events"])
        self.assertTrue(
            AuditLog.objects.filter(
                workspace=self.workspace, action="backtest.verified"
            ).exists()
        )

    def test_partial_fills_and_ttl_expiry_are_persisted(self):
        response = self.submit(
            FakeStrategyRunner(signals=[1, 1, 1, 1]),
            self.payload(
                engine="event",
                max_participation_rate="0.5",
                order_time_to_live_bars=1,
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        run = BacktestRun.objects.get()
        self.assertEqual(run.order_time_to_live_bars, 1)
        first_order = [
            event["status"]
            for event in run.order_events
            if event["order_id"] == "O000001"
        ]
        self.assertEqual(
            first_order,
            [
                "created",
                "validated",
                "submitted",
                "acknowledged",
                "partially_filled",
                "expired",
            ],
        )
        expiry = [
            event
            for event in run.order_events
            if event["status"] == "expired"
        ]
        self.assertEqual(expiry[0]["reason"], "time_to_live")
        self.assertEqual(run.trades[0]["order_id"], "O000001")
        self.assertEqual(run.trades[0]["quantity"], "0.500000000000")
        self.assertEqual(run.trades[1]["order_id"], "O000002")
        self.assertEqual(run.trades[1]["quantity"], "0.500000000000")
        self.assertEqual(run.portfolio[-1]["position"], "0.000000000000")

    def test_sweeps_thread_engine_and_ttl_to_runs(self):
        batch = create_parameter_sweep(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=self.start,
            end=self.end,
            parameter_grid={"window": [5, 10]},
            initial_capital=Decimal("1000"),
            fee_rate=Decimal("0"),
            slippage_bps=Decimal("0"),
            engine="event",
            order_time_to_live_bars=2,
            created_by=self.owner,
        )

        runs = list(BacktestRun.objects.filter(batch_id=batch.id))
        self.assertEqual(len(runs), 2)
        self.assertEqual(batch.total_runs, 2)
        for run in runs:
            self.assertEqual(run.engine, BacktestRun.Engine.EVENT)
            self.assertEqual(run.order_time_to_live_bars, 2)
            self.assertEqual(run.engine_version, EVENT_ENGINE_VERSION)


class EventRunModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com")
        self.workspace = create_workspace(name="Desk", owner=self.user)
        self.strategy = create_strategy(workspace=self.workspace, name="Momentum")
        self.version = add_strategy_version(strategy=self.strategy, code="return []")
        self.instrument = Instrument.objects.create(
            symbol="AAPL",
            name="Apple",
            market=Instrument.Market.EQUITY,
            exchange="NASDAQ",
            quote_currency="USD",
        )

    def build_run(self, **overrides):
        data = {
            "workspace": self.workspace,
            "strategy_version": self.version,
            "instrument": self.instrument,
            "timeframe": "1d",
            "start": datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            "end": datetime(2025, 1, 5, tzinfo=dt_timezone.utc),
            "initial_capital": Decimal("1000"),
            "fee_rate": Decimal("0.001"),
            "slippage_bps": Decimal("0"),
        }
        data.update(overrides)
        return BacktestRun(**data)

    def make_run(self, **overrides):
        run = self.build_run(**overrides)
        run.save()
        return run

    def test_defaults_and_event_fields(self):
        default = self.make_run()
        self.assertEqual(default.engine, BacktestRun.Engine.BAR)
        self.assertIsNone(default.order_time_to_live_bars)
        self.assertEqual(default.order_events, [])
        self.assertEqual(default.portfolio, [])

        event = self.make_run(engine=BacktestRun.Engine.EVENT, order_time_to_live_bars=3)
        self.assertEqual(event.engine, BacktestRun.Engine.EVENT)
        self.assertEqual(event.order_time_to_live_bars, 3)

    def test_database_rejects_invalid_engine_values(self):
        bad_cases = [
            {"engine": "unknown"},
            {"order_time_to_live_bars": 2},
            {"engine": BacktestRun.Engine.EVENT, "order_time_to_live_bars": 0},
        ]
        for overrides in bad_cases:
            with self.subTest(overrides=overrides):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.make_run(**overrides)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_clean_validates_engine_and_ttl(self):
        run = self.build_run(engine=BacktestRun.Engine.BAR, order_time_to_live_bars=2)
        with self.assertRaises(DjangoValidationError) as caught:
            run.clean()
        self.assertIn("order_time_to_live_bars", caught.exception.message_dict)

        run = self.build_run(engine="unknown")
        with self.assertRaises(DjangoValidationError) as caught:
            run.clean()
        self.assertIn("engine", caught.exception.message_dict)

        run = self.build_run(engine=BacktestRun.Engine.EVENT, order_time_to_live_bars=0)
        with self.assertRaises(DjangoValidationError) as caught:
            run.clean()
        self.assertIn("order_time_to_live_bars", caught.exception.message_dict)

        valid = self.build_run(engine=BacktestRun.Engine.EVENT, order_time_to_live_bars=2)
        valid.clean()
