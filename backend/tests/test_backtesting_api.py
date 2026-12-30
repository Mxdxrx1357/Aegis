"""API and model tests for backtests."""

from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.backtesting.models import BacktestRun
from apps.backtesting.services import (
    QUEUE_FAILURE_MESSAGE,
    execute_backtest_run,
)
from apps.markets.models import Candle, Instrument
from apps.strategies.models import StrategyVersion
from apps.strategies.runner import (
    FakeStrategyRunner,
    StrategyInputError,
    StrategySandboxError,
)
from apps.strategies.services import add_strategy_version, create_strategy
from apps.workspaces.models import AuditLog, Membership
from apps.workspaces.models import WorkspaceUsage
from apps.workspaces.services import add_member, create_workspace


def make_candles(instrument, count=4, timeframe="1h", start=None, prices=None):
    start = start or datetime(2025, 1, 1, tzinfo=dt_timezone.utc)
    prices = prices or [100, 101, 102, 103][:count]
    rows = []
    for index, price in enumerate(prices):
        value = Decimal(str(price))
        rows.append(
            Candle(
                instrument=instrument,
                timeframe=timeframe,
                timestamp=start + timedelta(hours=index),
                open=value,
                high=value,
                low=value,
                close=value,
                volume=Decimal("1"),
            )
        )
    Candle.objects.bulk_create(rows)
    return rows


class BacktestingTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com")
        self.member = User.objects.create_user(email="member@example.com")
        self.viewer = User.objects.create_user(email="viewer@example.com")
        self.outsider = User.objects.create_user(email="outsider@example.com")
        self.workspace = create_workspace(name="Trading Desk", owner=self.owner)
        add_member(workspace=self.workspace, user=self.member, role=Membership.Role.MEMBER)
        add_member(workspace=self.workspace, user=self.viewer, role=Membership.Role.VIEWER)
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
        make_candles(self.instrument)
        self.client = APIClient()

    def list_url(self, workspace=None):
        return reverse(
            "backtesting:list-create",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def detail_url(self, run, workspace=None):
        return reverse(
            "backtesting:detail",
            kwargs={
                "workspace_id": (workspace or self.workspace).id,
                "run_id": run.id,
            },
        )

    def payload(self, **overrides):
        data = {
            "strategy_id": str(self.strategy.id),
            "version_id": str(self.version.id),
            "instrument_id": str(self.instrument.id),
            "timeframe": "1h",
            "start": "2025-01-01T00:00:00Z",
            "end": "2025-01-01T23:00:00Z",
            "initial_capital": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
        }
        data.update(overrides)
        return data

    def submit(self, fake, payload=None, user=None):
        self.client.force_authenticate(user=user or self.member)
        with patch("apps.backtesting.views.enqueue_backtest") as enqueue:
            enqueue.side_effect = lambda run: execute_backtest_run(run.id, runner=fake)
            return self.client.post(
                self.list_url(),
                payload if payload is not None else self.payload(),
                format="json",
            )


class BacktestCreateApiTests(BacktestingTestCase):
    def test_requires_authentication(self):
        with patch("apps.backtesting.views.enqueue_backtest"):
            response = self.client.post(self.list_url(), self.payload(), format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_non_member_gets_404(self):
        response = self.submit(FakeStrategyRunner(), user=self.outsider)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_viewer_cannot_submit(self):
        fake = FakeStrategyRunner()

        response = self.submit(fake, user=self.viewer)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(fake.calls, [])
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_quota_exceeded_returns_400(self):
        WorkspaceUsage.objects.create(workspace=self.workspace, backtests_limit=0)
        fake = FakeStrategyRunner()

        response = self.submit(fake)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("quota", response.data)
        self.assertEqual(BacktestRun.objects.count(), 0)
        self.assertEqual(fake.calls, [])

    def test_member_submits_backtest_and_gets_completed_result(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])

        response = self.submit(fake, user=self.member)

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["status"], "completed")
        self.assertEqual(response.data["strategy_name"], "Momentum")
        self.assertEqual(response.data["version"], 1)
        self.assertEqual(response.data["instrument_symbol"], "BTCUSDT")
        self.assertEqual(len(response.data["equity_curve"]), 4)
        self.assertEqual(len(response.data["trades"]), 2)
        self.assertEqual(response.data["metrics"]["number_of_trades"], 2)
        self.assertEqual(BacktestRun.objects.count(), 1)
        run = BacktestRun.objects.get()
        self.assertEqual(run.workspace, self.workspace)
        self.assertEqual(run.created_by, self.member)
        # The runner got the close prices and merged parameters.
        self.assertEqual(fake.calls[0].prices, [100.0, 101.0, 102.0, 103.0])
        self.assertEqual(fake.calls[0].parameters, {"window": 5})

    def test_completed_backtest_records_audit_event(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])

        response = self.submit(fake, user=self.member)

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        entry = AuditLog.objects.get(workspace=self.workspace, action="backtest.completed")
        self.assertEqual(entry.actor, self.member)
        self.assertEqual(entry.target_id, response.data["id"])
        self.assertEqual(entry.metadata, {"status": "completed"})

    def test_parameters_override_version_defaults(self):
        fake = FakeStrategyRunner(signals=[0, 0, 0, 0])

        response = self.submit(fake, payload=self.payload(parameters={"window": 10}))

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(fake.calls[0].parameters, {"window": 10})
        self.assertEqual(response.data["parameters"], {"window": 10})

    def test_realism_fields_are_stored_and_used(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])

        response = self.submit(
            fake,
            payload=self.payload(
                max_participation_rate="0.5",
                market_impact_bps="100",
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        run = BacktestRun.objects.get()
        self.assertEqual(run.max_participation_rate, Decimal("0.5"))
        self.assertEqual(run.market_impact_bps, Decimal("100"))
        self.assertEqual(response.data["max_participation_rate"], "0.50000000")
        self.assertEqual(response.data["market_impact_bps"], "100.0000")

    def test_flat_signal_stores_metrics_and_empty_trades(self):
        fake = FakeStrategyRunner(signals=[0, 0, 0, 0])

        response = self.submit(fake)

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["trades"], [])
        self.assertEqual(response.data["metrics"]["total_return"], 0.0)

    def test_submission_returns_pending_run_before_worker(self):
        fake = FakeStrategyRunner(signals=[1, 1, 1, 1])
        self.client.force_authenticate(user=self.member)

        with patch("apps.backtesting.views.enqueue_backtest") as enqueue:
            response = self.client.post(
                self.list_url(), self.payload(), format="json"
            )

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["status"], "pending")
        run = BacktestRun.objects.get()
        enqueue.assert_called_once_with(run)
        self.assertEqual(fake.calls, [])

        finished = execute_backtest_run(run.id, runner=fake)

        self.assertEqual(finished.status, BacktestRun.Status.COMPLETED)
        self.assertEqual(len(fake.calls), 1)

    def test_queue_failure_returns_503_and_stores_failed_run(self):
        self.client.force_authenticate(user=self.member)

        with patch(
            "apps.backtesting.tasks.run_backtest_task.delay",
            side_effect=RuntimeError("broker down"),
        ):
            response = self.client.post(
                self.list_url(), self.payload(), format="json"
            )

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.data["detail"], QUEUE_FAILURE_MESSAGE)
        run = BacktestRun.objects.get()
        self.assertEqual(run.status, BacktestRun.Status.FAILED)
        self.assertEqual(run.error_message, QUEUE_FAILURE_MESSAGE)
        self.assertTrue(
            AuditLog.objects.filter(workspace=self.workspace, action="backtest.failed").exists()
        )

    def test_sandbox_error_stores_generic_failed_run(self):
        fake = FakeStrategyRunner(error=StrategySandboxError("secret internals"))

        response = self.submit(fake)

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["status"], "failed")
        self.assertEqual(response.data["error_message"], "The strategy sandbox failed.")
        run = BacktestRun.objects.get()
        self.assertEqual(run.status, BacktestRun.Status.FAILED)
        self.assertEqual(run.error_message, "The strategy sandbox failed.")
        self.assertNotIn("secret", str(response.data))

    def test_runner_input_error_stores_failed_run(self):
        fake = FakeStrategyRunner(error=StrategyInputError("bad parameters"))

        response = self.submit(fake)

        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["status"], "failed")
        self.assertIn("bad parameters", response.data["error_message"])
        run = BacktestRun.objects.get()
        self.assertEqual(run.status, BacktestRun.Status.FAILED)

    def test_bad_payloads_return_400(self):
        fake = FakeStrategyRunner()
        cases = [
            self.payload(end="2024-12-31T00:00:00Z"),
            self.payload(timeframe="2h"),
            self.payload(initial_capital="0"),
            self.payload(fee_rate="1"),
            self.payload(slippage_bps="-1"),
            self.payload(start="2025-01-01T00:00:00"),
        ]
        for payload in cases:
            response = self.submit(fake, payload=payload)
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(BacktestRun.objects.count(), 0)
        self.assertEqual(fake.calls, [])

    def test_missing_candles_returns_400(self):
        fake = FakeStrategyRunner()

        response = self.submit(
            fake,
            payload=self.payload(
                start="2024-01-01T00:00:00Z", end="2024-01-02T00:00:00Z"
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("candles", response.data)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_unknown_instrument_returns_400(self):
        response = self.submit(
            FakeStrategyRunner(),
            payload=self.payload(instrument_id="00000000-0000-0000-0000-000000000000"),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("instrument_id", response.data)

    def test_version_from_other_strategy_or_workspace_returns_404(self):
        other_strategy = create_strategy(workspace=self.workspace, name="Carry")
        other_version = add_strategy_version(strategy=other_strategy, code="return []")
        response = self.submit(
            FakeStrategyRunner(), payload=self.payload(version_id=str(other_version.id))
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(BacktestRun.objects.count(), 0)

        other_workspace = create_workspace(name="Other Desk", owner=self.outsider)
        other_ws_strategy = create_strategy(workspace=other_workspace, name="Carry")
        foreign_version = add_strategy_version(strategy=other_ws_strategy, code="return []")
        self.client.force_authenticate(user=self.member)
        response = self.client.post(
            self.list_url(),
            self.payload(
                strategy_id=str(other_ws_strategy.id), version_id=str(foreign_version.id)
            ),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class BacktestReadApiTests(BacktestingTestCase):
    def setUp(self):
        super().setUp()
        self.run = BacktestRun.objects.create(
            workspace=self.workspace,
            strategy_version=self.version,
            instrument=self.instrument,
            timeframe="1h",
            start=datetime(2025, 1, 1, tzinfo=dt_timezone.utc),
            end=datetime(2025, 1, 1, 23, tzinfo=dt_timezone.utc),
            status=BacktestRun.Status.COMPLETED,
            metrics={"total_return": 0.1},
        )

    def test_member_can_list_and_get_detail(self):
        for user in (self.owner, self.member, self.viewer):
            self.client.force_authenticate(user=user)
            listing = self.client.get(self.list_url())
            self.assertEqual(listing.status_code, status.HTTP_200_OK)
            self.assertEqual(len(listing.data), 1)
            self.assertNotIn("equity_curve", listing.data[0])
            detail = self.client.get(self.detail_url(self.run))
            self.assertEqual(detail.status_code, status.HTTP_200_OK)
            self.assertIn("equity_curve", detail.data)
            self.assertEqual(detail.data["metrics"]["total_return"], 0.1)

    def test_non_member_gets_404(self):
        self.client.force_authenticate(user=self.outsider)

        self.assertEqual(self.client.get(self.list_url()).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.get(self.detail_url(self.run)).status_code, status.HTTP_404_NOT_FOUND
        )

    def test_other_workspace_does_not_see_run(self):
        other = create_workspace(name="Other Desk", owner=self.outsider)
        self.client.force_authenticate(user=self.outsider)

        response = self.client.get(self.detail_url(self.run, workspace=other))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_requires_authentication(self):
        self.assertEqual(self.client.get(self.list_url()).status_code, status.HTTP_403_FORBIDDEN)


class BacktestRunModelTests(TestCase):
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

    def make_run(self, **overrides):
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
        return BacktestRun.objects.create(**data)

    def test_valid_run_defaults_to_pending(self):
        run = self.make_run()

        self.assertEqual(run.status, BacktestRun.Status.PENDING)
        self.assertEqual(run.metrics, {})

    def test_database_rejects_bad_values(self):
        bad_cases = [
            {"initial_capital": Decimal("0")},
            {"fee_rate": Decimal("1")},
            {"fee_rate": Decimal("-0.01")},
            {"slippage_bps": Decimal("-1")},
            {"end": datetime(2025, 1, 1, tzinfo=dt_timezone.utc)},
            {"status": "unknown"},
        ]
        for overrides in bad_cases:
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.make_run(**overrides)
        self.assertEqual(BacktestRun.objects.count(), 0)

    def test_deleting_workspace_cascades_runs(self):
        self.make_run()

        self.workspace.delete()

        self.assertEqual(BacktestRun.objects.count(), 0)


class BacktestCacheTests(BacktestingTestCase):
    def test_repeated_identical_run_returns_cached_result(self):
        fake = FakeStrategyRunner()
        first = self.submit(fake)
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(first.data["cached"])
        calls_after_first = len(fake.calls)
        second = self.submit(fake)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertTrue(second.data["cached"])
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(len(fake.calls), calls_after_first)
        self.assertEqual(BacktestRun.objects.count(), 1)
        self.assertEqual(
            WorkspaceUsage.objects.get(workspace=self.workspace).backtests_used, 1
        )

    def test_different_inputs_are_not_cached(self):
        fake = FakeStrategyRunner()
        first = self.submit(fake)
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        changed = self.submit(fake, payload=self.payload(fee_rate="0.002"))
        self.assertEqual(changed.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(changed.data["cached"])
        self.assertNotEqual(changed.data["id"], first.data["id"])
        self.assertEqual(BacktestRun.objects.count(), 2)

    def test_failed_run_is_not_reused(self):
        fake = FakeStrategyRunner()
        failed = self.submit(fake, payload=self.payload(slippage_bps="-1"))
        self.assertEqual(failed.status_code, status.HTTP_400_BAD_REQUEST)
        ok = self.submit(fake)
        self.assertEqual(ok.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(ok.data["cached"])


class BacktestCacheInvalidationTests(BacktestingTestCase):
    def test_changed_candle_busts_the_cache(self):
        fake = FakeStrategyRunner()
        first = self.submit(fake)
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        cached = self.submit(fake)
        self.assertEqual(cached.status_code, status.HTTP_200_OK)
        self.assertTrue(cached.data["cached"])
        candle = (
            Candle.objects.filter(instrument=self.instrument, timeframe="1h")
            .order_by("timestamp")
            .first()
        )
        candle.high = Decimal("105")
        candle.close = Decimal("105")
        candle.save(update_fields=["high", "close"])
        changed = self.submit(fake)
        self.assertEqual(changed.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(changed.data["cached"])
        self.assertNotEqual(changed.data["id"], first.data["id"])
        self.assertEqual(BacktestRun.objects.count(), 2)

    def test_new_candle_in_range_busts_the_cache(self):
        fake = FakeStrategyRunner()
        first = self.submit(fake)
        self.assertEqual(first.status_code, status.HTTP_202_ACCEPTED)
        make_candles(
            self.instrument,
            count=1,
            start=datetime(2025, 1, 1, 5, tzinfo=dt_timezone.utc),
            prices=[104],
        )
        changed = self.submit(fake)
        self.assertEqual(changed.status_code, status.HTTP_202_ACCEPTED)
        self.assertFalse(changed.data["cached"])
        self.assertNotEqual(changed.data["id"], first.data["id"])


class BacktestCandleRangeTests(BacktestingTestCase):
    def range_url(self, workspace=None):
        return reverse(
            "backtesting:candle-range",
            kwargs={"workspace_id": (workspace or self.workspace).id},
        )

    def test_reports_first_and_last_stored_candle(self):
        self.client.force_authenticate(user=self.member)
        response = self.client.get(
            self.range_url(),
            {"instrument_id": str(self.instrument.id), "timeframe": "1h"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["candle_count"], 4)
        self.assertEqual(response.data["first_timestamp"], "2025-01-01T00:00:00+00:00")
        self.assertEqual(response.data["last_timestamp"], "2025-01-01T03:00:00+00:00")

    def test_reports_empty_timeframe_without_candles(self):
        self.client.force_authenticate(user=self.viewer)
        response = self.client.get(
            self.range_url(),
            {"instrument_id": str(self.instrument.id), "timeframe": "1d"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["candle_count"], 0)
        self.assertIsNone(response.data["first_timestamp"])
        self.assertIsNone(response.data["last_timestamp"])

    def test_rejects_bad_input(self):
        self.client.force_authenticate(user=self.member)
        missing = self.client.get(self.range_url())
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        unknown = self.client.get(
            self.range_url(),
            {"instrument_id": str(self.instrument.id), "timeframe": "2h"},
        )
        self.assertEqual(unknown.status_code, status.HTTP_400_BAD_REQUEST)
        bad_instrument = self.client.get(
            self.range_url(),
            {
                "instrument_id": "00000000-0000-0000-0000-000000000000",
                "timeframe": "1h",
            },
        )
        self.assertEqual(bad_instrument.status_code, status.HTTP_400_BAD_REQUEST)

    def test_outsider_cannot_read_range(self):
        self.client.force_authenticate(user=self.outsider)
        response = self.client.get(
            self.range_url(),
            {"instrument_id": str(self.instrument.id), "timeframe": "1h"},
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
